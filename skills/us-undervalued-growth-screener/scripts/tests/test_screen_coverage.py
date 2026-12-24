"""evaluation_coverage accounting across the discovery stages (#923). Offline only."""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(SCRIPTS), str(SCRIPTS / "tests")]

import evaluation_report  # noqa: E402
import screen_coverage  # noqa: E402
from coverage_semantics import derive_ranking_scope_from_audit  # noqa: E402
from evaluation_coverage import validate_evaluation_coverage  # noqa: E402
from fmp_client import FMPClient  # noqa: E402
from normalize_estimates import normalize_symbol  # noqa: E402
from test_claude_code_pipeline import PIPELINE, FakePipelineClient  # noqa: E402
from test_snapshot_screening import (  # noqa: E402
    BudgetOnPacketClient,
    FakeScreenClient,
    _build_snapshot,
)

AS_OF = datetime(2026, 8, 29, 17, tzinfo=timezone.utc)
CONFIG = {**PIPELINE.SCREEN_DEFAULTS, **PIPELINE.load_config(None)}


def estimate(year, eps, **changes):
    row = {
        "date": f"{year}-12-31",
        "epsAvg": eps,
        "epsLow": eps and eps * 0.9,
        "epsHigh": eps and eps * 1.1,
        "revenueAvg": 1e9 * 1.1 ** (year - 2026),
        "numAnalystsEps": 5,
    }
    row.update(changes)
    return row


GROWING = [estimate(2026, 2.0), estimate(2027, 2.4), estimate(2028, 2.9)]


def normalized(rows=GROWING, **listing):
    base = {
        "symbol": "AAA",
        "price": 30.0,
        "country": "US",
        "currency": "USD",
        "sector_profile_type": "general",
    }
    base.update(listing)
    return normalize_symbol(
        "AAA",
        rows,
        base,
        analysis_as_of=AS_OF,
        estimate_as_of=AS_OF,
        source_ids=["fixture"],
        minimum_analysts=2,
        max_dispersion_pct=100.0,
        max_fy1_horizon_days=430,
        forward_pe_tolerance_pct=5.0,
    )


LIQUID = {
    "average_volume": 500_000,
    "average_volume_period_days": 20,
    "average_daily_dollar_volume": 15_000_000,
    "average_daily_dollar_volume_method": "price_x_20d_average_volume",
    "liquidity_source_ids": ["fixture"],
}


def outcome(row, *, listing="in_scope", decision=None, targets=(), failures=None, mode="bulk"):
    block = screen_coverage.screening_coverage(
        [{"symbol": "AAA", "listing_decision": {"status": listing}}],
        [{"symbol": "AAA", "decision": decision}] if decision else [],
        [row] if row else [],
        CONFIG,
        acquisition_mode=mode,
        liquidity_targets=set(targets),
        fetch_failures=failures or {},
    )
    assert validate_evaluation_coverage(block) == []
    return next(iter(block["not_evaluated_reasons"]), None)


@pytest.mark.parametrize(
    ("rows", "listing", "expected"),
    [
        # Measured rejections.
        ([estimate(2026, -1.0), estimate(2027, 1.0)], {}, None),
        ([estimate(2026, 2.0, epsLow=-0.1), estimate(2027, 2.4)], {}, None),
        ([estimate(2026, 2.0, epsLow=0.1, epsHigh=9.0), estimate(2027, 2.4)], {}, None),
        ([estimate(2026, 2.0, numAnalystsEps=1), estimate(2027, 2.4)], {}, None),
        (GROWING, {"is_pre_operating": True}, None),
        # Missing or unusable evidence is not a rejection.
        ([estimate(2026, 0.0, numAnalystsEps=0), estimate(2027, 0.0)], {}, "missing_data"),
        ([estimate(2026, None, numAnalystsEps=1)], {}, "missing_data"),
        ([estimate(2026, None, epsLow=-1.0, epsHigh=1.0)], {}, "missing_data"),
        ([], {}, "missing_data"),
        ([estimate(2025, 1.8)], {}, "insufficient_history"),
        ([estimate(2026, None), estimate(2027, 2.4)], {}, "missing_data"),
        ([estimate(2026, 2.0, numAnalystsEps=None), estimate(2027, 2.4)], {}, "missing_data"),
        ([estimate(2028, 2.0), estimate(2029, 2.4)], {}, "invalid_data"),
        ([estimate(2026, 2.0), estimate(2028, 2.4)], {}, "invalid_data"),
        (GROWING, {"price": None}, "missing_data"),
        (GROWING, {"price": 0.0}, "invalid_data"),
        # Normalization is valid, but growth cannot be measured.
        ([estimate(2026, 2.0)], {}, "insufficient_history"),
        ([estimate(2026, 2.0), estimate(2027, 2.2), estimate(2028, None)], {}, "missing_data"),
        ([*GROWING[:2], estimate(2028, 0.0, numAnalystsEps=0)], {}, "missing_data"),
        # Growth is unmeasured, but another measured value already decides.
        ([estimate(2026, 2.0)], {"price": 200.0}, None),
        ([estimate(2026, 2.0), estimate(2027, 1.0), estimate(2028, -1.0)], {}, None),
        # Ratios the repo treats as unusable.
        (GROWING, {"country": "CN", "price": 100.0}, "unit_reconciliation_required"),
        (GROWING, {"sector_profile_type": "reit"}, "sector_metrics_unavailable"),
        # Measured growth and P/E outside every lane.
        (GROWING, {"price": 200.0}, None),
    ],
)
def test_symbols_outside_the_pool(rows, listing, expected):
    assert outcome(normalized(rows, **listing)) == expected


def test_lane_members_left_out_of_the_pool():
    row = normalized()
    assert outcome(row) == "not_requested"
    assert outcome(row, targets=["AAA"]) == "missing_data"
    assert outcome({**row, **LIQUID}, targets=["AAA"]) == "candidate_limit"
    # The FCF floor is a decision only once the probe measured it ...
    weak = {**row, **LIQUID, "fcf_yield_pct": 0.2}
    assert outcome(weak) == "candidate_limit"
    core_only = {**weak, "eps_growth_pct": 15.0, "quality_probe_resolved": True}
    assert outcome(core_only) is None
    # ... and high-growth names are exempt from it.
    assert outcome({**core_only, "eps_growth_pct": 25.0}) == "candidate_limit"


@pytest.mark.parametrize("status", ["selected", "deferred_by_budget"])
def test_pool_members_need_a_measured_fcf_yield(status):
    row = {**normalized(), **LIQUID}
    decision = {"status": status}
    assert outcome(row, decision=decision) == "not_requested"
    assert outcome({**row, "quality_probe_attempted": True}, decision=decision) == "missing_data"
    assert outcome({**row, "fcf_yield_pct": 6.0}, decision=decision) is None


def test_other_pool_decisions():
    row = {**normalized(), **LIQUID}
    failed = {"status": "screened_out", "screen_fail_reasons": ["roic_below_minimum"]}
    units = {"status": "screened_out", "screen_fail_reasons": ["unit_mismatch_suspected"]}
    assert outcome(row, decision=failed) is None
    assert outcome(row, decision={"status": "excluded"}) is None
    assert outcome(row, decision=units) == "invalid_data"
    assert outcome(row, decision={"status": "needs_enrichment"}) == "missing_data"
    foreign = {**normalized(country="CN"), **LIQUID}
    assert (
        outcome(foreign, decision={"status": "unavailable_after_enrichment"})
        == "unit_reconciliation_required"
    )


def test_listing_stage_and_acquisition_outcomes():
    assert outcome(None, listing="out_of_scope") is None
    assert outcome(None, listing="excluded") is None
    assert outcome(None, listing="listing_data_incomplete") == "missing_data"
    assert outcome(None, mode="bounded_per_symbol_fallback") == "not_requested"
    assert outcome(None, mode="analyst_estimates_bulk") == "missing_data"
    assert outcome(normalized([]), failures={"AAA": "plan_gated"}) == "plan_gated"


@pytest.mark.parametrize(
    ("statuses", "body", "expected"),
    [
        ([402, 500], {}, "plan_gated"),
        ([429], {}, "rate_limited"),
        ([500], {}, "provider_error"),
        ([200], [{"date": "not-a-date"}], "invalid_data"),
    ],
)
def test_failed_estimate_requests_keep_their_reason(
    tmp_path, monkeypatch, capsys, statuses, body, expected
):
    monkeypatch.setattr("fmp_client.time.sleep", lambda _seconds: None)
    client = FMPClient(api_key="fictional-key", cache_path=tmp_path / "c.sqlite3")
    replies = iter(statuses)
    last = statuses[-1]

    def get(*_args, **_kwargs):
        response = Mock(status_code=next(replies, last))
        response.json.return_value = body
        return response

    monkeypatch.setattr(client.session, "get", get)
    failures: dict[str, str] = {}
    with client:
        # Three failures disable an endpoint, which then records nothing new.
        for symbol in ("AAA", "BBB", "CCC", "DDD", "EEE"):
            assert screen_coverage.fetch_annual_estimates(client, symbol, failures) == []
    assert failures["AAA"] == expected
    assert set(failures) == {"AAA", "BBB", "CCC", "DDD", "EEE"}
    if len(statuses) == 1:
        assert set(failures.values()) == {expected}
    assert "fictional-key" not in capsys.readouterr().err


class BoundedClient(FakePipelineClient):
    """No bulk estimates: each seeded symbol is requested on its own."""

    failures = [
        {
            "endpoint": f"{FMPClient.STABLE_URL}/analyst-estimates",
            "reason": "http_402",
            "status_code": 402,
        }
    ]

    def __init__(self, *, fail):
        super().__init__()
        self.fail = fail
        template = list(self.symbol_rows.values())
        self.symbol_rows = {
            f"B{i:02}": dict(template[i % 12], symbol=f"B{i:02}") for i in range(36)
        }

    def get_analyst_estimates_detailed(self, symbol, **_kwargs):
        if self.fail:
            return {"rows": [], "status": "failed"}
        rows = [
            row
            for year in range(2026, 2029)
            for row in self.get_bulk_dataset("analyst-estimates-bulk", year=year)
            if row["symbol"] == symbol
        ]
        return {"rows": rows, "status": "ok"}


def discover(client, output, **changes):
    config = PIPELINE.load_config(None)
    config["bulk_endpoints"]["analyst_estimates"] = None
    config.update(pre_enrichment_limit=20, provider_prefilter_minimum_pool=3, **changes)
    return PIPELINE.execute_pipeline(
        client, config, analysis_as_of=AS_OF, output_dir=output, include_packets=False
    )


def test_discover_with_every_estimate_request_failing_is_not_evaluable(tmp_path):
    result = discover(BoundedClient(fail=True), tmp_path / "run")

    assert result.exit_code == 2
    block = result.summary["evaluation_coverage"]
    assert block["verdict"] == "not_evaluable"
    assert block["not_evaluated_reasons"] == {"not_requested": 16, "plan_gated": 20}
    for name in ("run-summary.json", "audit/broad-screen-audit.json"):
        saved = json.loads((tmp_path / "run" / name).read_text(encoding="utf-8"))
        assert saved["evaluation_coverage"] == block


def test_discover_counts_unseeded_symbols_as_not_requested(tmp_path):
    result = discover(BoundedClient(fail=False), tmp_path / "run")

    block = result.summary["evaluation_coverage"]
    assert block["universe_size"] == result.summary["listing_universe_count"] == 36
    assert block["not_evaluated_reasons"]["not_requested"] == 16
    assert block["verdict"] == "partial"


def test_listing_returned_without_a_market_cap_is_missing_data(tmp_path):
    client = BoundedClient(fail=False)
    listed = client.get_company_screener

    def screener(**kwargs):
        rows = [dict(row) for row in listed(**kwargs)]
        for row in rows:
            if row["symbol"] in {"B00", "B01"}:
                row.pop("marketCap", None)
        return rows

    client.get_company_screener = screener
    summary = discover(client, tmp_path / "run").summary
    assert summary["listing_universe_count"] == 34
    assert summary["evaluation_coverage"]["universe_size"] == 36
    assert summary["evaluation_coverage"]["not_evaluated_reasons"]["missing_data"] >= 2


def answer_exchange(client, exchange, answer):
    """Replace one exchange's screener answer; ``None`` is a failed request."""
    listed = client.get_company_screener
    client.get_company_screener = lambda **kwargs: (
        answer if kwargs["exchange"] == exchange else listed(**kwargs)
    )
    return client


def test_discover_with_one_failed_exchange_is_unverified_and_never_complete(tmp_path):
    client = answer_exchange(BoundedClient(fail=False), "AMEX", None)
    summary = discover(client, tmp_path / "run").summary

    assert summary["listing_universe_count"] == 24
    assert summary["listing_enumeration_verified"] is False
    assert summary["listing_enumeration_complete"] is False
    block = summary["evaluation_coverage"]
    assert validate_evaluation_coverage(block) == []
    assert block["universe_size"] == 25
    assert block["not_evaluated_reasons"]["universe_fetch_failed"] == 1
    assert block["verdict"] == "partial"
    audit = json.loads((tmp_path / "run/audit/listing-enumeration-audit.json").read_text())
    assert audit["pagination_exhausted"] is False
    assert audit["failed_leaf_count"] == 1
    assert audit["retrieved_exchanges"] == ["NASDAQ", "NYSE"]
    failed = [band for band in audit["bands"] if band.get("request_failed")]
    assert [(band["exchange"], band["provider_exhausted"]) for band in failed] == [("AMEX", False)]


def test_discover_with_a_really_empty_exchange_stays_verified(tmp_path):
    client = answer_exchange(BoundedClient(fail=False), "AMEX", [])
    summary = discover(client, tmp_path / "run").summary

    assert summary["listing_enumeration_verified"] is True
    assert summary["evaluation_coverage"]["universe_size"] == 24
    assert "universe_fetch_failed" not in summary["evaluation_coverage"]["not_evaluated_reasons"]


def test_failed_exchange_is_never_a_marketwide_ranking(tmp_path):
    def run(client, name):
        config = PIPELINE.load_config(None)
        config.update(pre_enrichment_limit=20, provider_prefilter_minimum_pool=3)
        summary = PIPELINE.execute_pipeline(
            client, config, analysis_as_of=AS_OF, output_dir=tmp_path / name, include_packets=False
        ).summary
        audit = json.loads((tmp_path / name / "audit/broad-screen-audit.json").read_text())
        derived = derive_ranking_scope_from_audit(audit, deep_dive_count=0)["ranking_scope"]
        assert derived == summary["ranking_scope"]
        return derived

    assert run(BoundedClient(fail=False), "listed") == "final_marketwide"
    failed = answer_exchange(BoundedClient(fail=False), "AMEX", None)
    assert run(failed, "failed") == "final_scoped"


def test_failed_band_after_a_split_keeps_the_good_band():
    client = FakePipelineClient()
    listed = client.get_company_screener

    def screener(**kwargs):
        if kwargs["exchange"] != "NASDAQ":
            return []
        return None if kwargs["min_market_cap"] > 1e9 else listed(**kwargs)

    client.get_company_screener = screener
    rows, audit = PIPELINE.collect_listing_universe(
        client,
        min_market_cap=5e8,
        max_market_cap=4e9,
        min_price=5.0,
        page_limit=4,
        minimum_band_width=1e8,
        maximum_depth=1,
    )
    assert [row["symbol"] for row in rows] == ["T01", "T02", "T03"]
    assert audit["failed_leaf_count"] == 1
    assert audit["enumeration_verified"] is False


def test_failed_listing_request_blocks_a_complete_verdict():
    block = screen_coverage.screening_coverage(
        [{"symbol": "AAA", "listing_decision": {"status": "excluded"}}],
        [],
        [],
        CONFIG,
        acquisition_mode="bulk",
        liquidity_targets=set(),
        fetch_failures={},
        failed_listing_requests=2,
    )
    assert block["verdict"] == "partial"
    assert block["not_evaluated_reasons"] == {"universe_fetch_failed": 2}


def test_snapshot_is_not_frozen_from_a_failed_listing_request(tmp_path):
    client = answer_exchange(BoundedClient(fail=False), "AMEX", None)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    with pytest.raises(ValueError, match="AMEX"):
        PIPELINE.execute_collect_estimates(
            client,
            PIPELINE.load_config(None),
            analysis_as_of=now,
            collection_started_at=now,
            snapshot_dir=tmp_path / "snapshot",
            shard_index=0,
            shard_count=1,
            resume=False,
        )
    assert not (tmp_path / "snapshot").exists()


def run_snapshot(client, tmp_path, **snapshot):
    now = datetime.now(timezone.utc).replace(microsecond=0)
    config = PIPELINE.load_config(None)
    prepared = PIPELINE.prepare_screen_full_snapshot(
        _build_snapshot(tmp_path, now=now, **snapshot),
        analysis_as_of=now,
        screening_started_at=now,
        config=config,
    )
    return PIPELINE.execute_screen_full_snapshot(
        client,
        config,
        analysis_as_of=now,
        output_dir=tmp_path / "run",
        prepared_snapshot=prepared,
        include_packets=isinstance(client, BudgetOnPacketClient),
    )


def test_snapshot_with_measured_evidence_is_complete(tmp_path):
    result = run_snapshot(FakeScreenClient(), tmp_path)
    assert result.summary["evaluation_coverage"]["verdict"] == "complete"


def test_snapshot_without_estimates_is_not_evaluable(tmp_path):
    result = run_snapshot(FakeScreenClient(), tmp_path, count=3, with_estimates=False)
    assert result.exit_code == 0  # existing market-wide status and exit code
    assert result.summary["evaluation_coverage"]["not_evaluated_reasons"] == {"missing_data": 3}
    assert result.summary["evaluation_coverage"]["verdict"] == "not_evaluable"


def test_failed_liquidity_history_is_missing_data(tmp_path):
    client = FakeScreenClient()
    client.get_historical_prices = lambda *_args, **_kwargs: []
    result = run_snapshot(client, tmp_path)
    reasons = Counter(result.summary["evaluation_coverage"]["not_evaluated_reasons"])
    assert reasons == {"missing_data": 8}


def test_interrupted_snapshot_run_claims_no_coverage(tmp_path):
    result = run_snapshot(BudgetOnPacketClient(successful_packets=1), tmp_path)
    assert result.exit_code == 2
    for name in ("run-summary.json", "audit/broad-screen-audit.json"):
        saved = json.loads((tmp_path / "run" / name).read_text(encoding="utf-8"))
        assert "evaluation_coverage" not in saved


def test_markdown_line():
    render = evaluation_report._render_evaluation_coverage
    assert render("en", {}) == ["- **Evaluation coverage:** not reported"]
    block = {
        "schema_version": "1.0",
        "universe_size": 10,
        "evaluated": 4,
        "not_evaluated": 6,
        "not_evaluated_reasons": {"not_requested": 6},
        "verdict": "partial",
    }
    [line] = render("en", {"evaluation_coverage": block})
    assert "4 / 10 (partial) — not evaluated: not_requested 6" in line
    assert "undetermined" in line
    [line] = render(
        "ja", {"evaluation_coverage": block, "screening_audit": {"selected_symbols": ["AAA"]}}
    )
    assert "評価カバレッジ" in line and "undetermined" not in line
