"""One evaluation outcome per listed symbol (docs/dev/evaluation-coverage-contract.md).

Shared by the ``discover`` and ``screen-full-snapshot`` stages. ``None`` means the
symbol reached a decision on measured evidence; otherwise the value is the reason
it did not.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from typing import Any

from build_provider_prefilter_pool import _fcf_effective_pct
from evaluation_coverage import build_evaluation_coverage
from fmp_client import FMPClient
from pipeline_common import _first_number, _symbol, _text
from pipeline_enrichment import _BLOCKED_SECTOR_PROFILES, _SECTOR_METRIC_FIELDS, lane_memberships
from screen_universe import requires_unit_reconciliation
from screening_semantics import normalize_liquidity

_LANE_MAX_PE_KEYS = (
    "preferred_forward_pe",
    "high_growth_exception_max_forward_pe",
    "near_miss_max_forward_pe",
)


def _failure_reason(client: FMPClient, endpoint: str, symbol: str) -> str:
    """Classify the last recorded failure of an endpoint, stable before v3.

    A disabled endpoint records nothing for later symbols, so its earlier failure
    still explains them.
    """
    failures = getattr(client, "failures", [])
    for url in (f"{FMPClient.STABLE_URL}/{endpoint}", f"{FMPClient.V3_URL}/{endpoint}/{symbol}"):
        failure = next((item for item in reversed(failures) if item["endpoint"] == url), None)
        if failure is None:
            continue
        if failure.get("status_code") in FMPClient.CAPABILITY_DISABLING_STATUS_CODES:
            return "plan_gated"
        if failure.get("status_code") == 429:
            return "rate_limited"
        if failure["reason"] in {"schema_validation_failed", "invalid_json"}:
            return "invalid_data"
        return "provider_error"
    return "provider_error"


def fetch_annual_estimates(
    client: FMPClient, symbol: str, fetch_failures: dict[str, str]
) -> list[dict[str, Any]]:
    """Fetch one symbol's annual estimates; record why when the request failed."""
    result = client.get_analyst_estimates_detailed(symbol, period="annual", limit=6)
    if result["status"] == "failed":
        fetch_failures[symbol] = _failure_reason(client, "analyst-estimates", symbol)
    return result["rows"]


def _placeholder(eps: Any, analyst_count: Any) -> bool:
    """A blank or zero EPS without analysts is an empty provider row, not a consensus."""
    return eps is None or (eps == 0 and analyst_count is None)


def _growth_gap(row: Mapping[str, Any], config: Mapping[str, Any]) -> str | None:
    """Why a valid FY1 estimate still cannot be placed in, or kept out of, a lane."""
    if _first_number(row, "eps_growth_pct", "per_share_growth_pct") is not None:
        return None
    pe = _first_number(row, "forward_pe", "fy1_pe")
    if pe is not None and pe > max(float(config[key]) for key in _LANE_MAX_PE_KEYS):
        return None
    periods = row.get("estimate_periods") or []
    if len(periods) < 2:
        return "insufficient_history"
    end = periods[min(len(periods), 3) - 1]
    end_eps = _first_number(end, "eps_avg")
    if _placeholder(end_eps, end.get("eps_analyst_count")) or end_eps > 0:
        return "missing_data"
    return None


def _normalization_gap(row: Mapping[str, Any]) -> str | None:
    """Split an invalid normalization into a measured rejection and missing evidence."""
    reasons = set(row.get("estimate_normalization_reasons") or [])
    raw = row.get("raw_forward_candidate") or {}
    if "pre_operating_company" in reasons:
        return None
    if "invalid_fy1_horizon" in reasons:
        return "invalid_data"
    if "fy1_estimate_unavailable" in reasons:
        return "insufficient_history" if row.get("fy0_period_end") else "missing_data"
    if _placeholder(raw.get("eps"), raw.get("analyst_count")):
        return "missing_data"
    measured = reasons & {
        "fy1_eps_range_crosses_zero",
        "fy1_estimate_dispersion_excessive",
        "non_positive_fy1_eps",
    }
    if (
        "estimate_breadth_below_discovery_minimum" in reasons
        and raw.get("analyst_count") is not None
    ):
        measured.add("estimate_breadth_below_discovery_minimum")
    if measured:
        return None
    invalid = {"annual_estimate_series_not_contiguous", "forward_pe_reconciliation_failed"}
    if "price_unavailable_or_non_positive" in reasons and _first_number(row, "price") is not None:
        invalid.add("price_unavailable_or_non_positive")
    if reasons & invalid:
        return "invalid_data"
    return "missing_data"


def _evidence_gap(row: Mapping[str, Any], config: Mapping[str, Any]) -> str | None:
    if requires_unit_reconciliation(row):
        return "unit_reconciliation_required"
    if row.get("snapshot_classification") == "unit_mismatch":
        return "invalid_data"
    if (_text(row.get("sector_profile_type")) or "general") in _BLOCKED_SECTOR_PROFILES and all(
        _first_number(row, field) is None for field in _SECTOR_METRIC_FIELDS
    ):
        return "sector_metrics_unavailable"
    if row.get("estimate_normalization_status") != "valid":
        return _normalization_gap(row)
    return _growth_gap(row, config)


def _pool_outcome(
    row: Mapping[str, Any], decision: Mapping[str, Any], gap: str | None
) -> str | None:
    status = decision.get("status")
    if status == "excluded":
        return None
    if status == "screened_out":
        only_units = decision.get("screen_fail_reasons") == ["unit_mismatch_suspected"]
        return "invalid_data" if only_units else None
    if status not in {"selected", "deferred_by_budget"}:
        return gap or "missing_data"
    if _fcf_effective_pct(row) is not None:
        return None
    return "missing_data" if row.get("quality_probe_attempted") else "not_requested"


def _outside_pool_outcome(
    row: Mapping[str, Any],
    gap: str | None,
    config: Mapping[str, Any],
    liquidity_targets: Collection[str],
) -> str | None:
    if gap:
        return gap
    lanes = lane_memberships(row, config)
    if not lanes:
        return None
    minimum_days = int(config["minimum_average_volume_period_days"])
    if not normalize_liquidity(row, minimum_period_days=minimum_days)["valid_for_screen"]:
        return "missing_data" if _symbol(row) in liquidity_targets else "not_requested"
    fcf = _fcf_effective_pct(row)
    below_floor = row.get("quality_probe_resolved") and fcf is not None and fcf < 1.0
    if below_floor and "high_growth_exception" not in lanes:
        return None
    return "candidate_limit"


def screening_coverage(
    universe_decisions: Sequence[Mapping[str, Any]],
    candidate_decisions: Sequence[Mapping[str, Any]],
    rows: Sequence[Mapping[str, Any]],
    config: Mapping[str, Any],
    *,
    acquisition_mode: str,
    liquidity_targets: Collection[str],
    fetch_failures: Mapping[str, str],
    incomplete_listings: Collection[str] = (),
    failed_listing_requests: int = 0,
) -> dict[str, Any]:
    """Build the coverage block for every named symbol in the listing universe.

    ``incomplete_listings`` are common stocks the provider returned without a
    price or market cap, which enumeration drops from the universe. Each failed
    listing request counts as one unevaluated member, because the number of stocks
    behind it is unknown.
    """
    row_by_symbol = {_symbol(row): row for row in rows}
    pool = {_symbol(row): row["decision"] for row in candidate_decisions}
    absent = (
        "not_requested" if acquisition_mode == "bounded_per_symbol_fallback" else "missing_data"
    )
    outcomes: dict[str, str | None] = dict.fromkeys(incomplete_listings, "missing_data")
    for listing in universe_decisions:
        symbol = _symbol(listing)
        if symbol == "UNKNOWN":
            continue
        listing_status = listing["listing_decision"]["status"]
        row = row_by_symbol.get(symbol)
        if listing_status in {"excluded", "out_of_scope"}:
            outcomes[symbol] = None
        elif listing_status == "listing_data_incomplete":
            outcomes[symbol] = "missing_data"
        elif symbol in fetch_failures:
            outcomes[symbol] = fetch_failures[symbol]
        elif row is None:
            outcomes[symbol] = absent
        elif symbol in pool:
            outcomes[symbol] = _pool_outcome(row, pool[symbol], _evidence_gap(row, config))
        else:
            outcomes[symbol] = _outside_pool_outcome(
                row, _evidence_gap(row, config), config, liquidity_targets
            )
    for index in range(failed_listing_requests):
        outcomes[f"failed listing request {index}"] = "universe_fetch_failed"
    return build_evaluation_coverage(outcomes)
