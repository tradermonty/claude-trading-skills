"""Economic, point-in-time and offline CLI contract for the frozen G1 ranker.

All observations are synthetic. Real market data and private replay inputs do
not belong in this public test suite.
"""

import copy
import csv
import json
import math
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

SCRIPT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPT_DIR))

from screen_dividend_growth import InputError, screen_snapshot

AS_OF = "2024-06-28"


def event(ex_date, amount, **extra):
    return {
        "ex_date": ex_date,
        "amount": amount,
        "label": "Ordinary",
        "frequency": "Annual",
        "available_date": ex_date,
        "source": "synthetic-fixture",
        **extra,
    }


def security(symbol="AAA", totals=None, price=100.0):
    totals = totals if totals is not None else [1.0, 1.1, 1.21, 1.331]
    return {
        "symbol": symbol,
        "company_name": f"Synthetic {symbol}",
        "identity_verified": True,
        "price": {
            "date": AS_OF,
            "close": price,
            "basis": "decision_date",
            "currency": "USD",
            "source": "synthetic-fixture",
        },
        "dividends": {
            "basis": "decision_date",
            "basis_date": AS_OF,
            "source": "synthetic-fixture",
            "complete": True,
            "coverage_start": "2019-01-01",
            "coverage_end": AS_OF,
            "events": [event("2019-06-01", 0.9)]
            + [event(f"{year}-12-15", total) for year, total in zip(range(2020, 2024), totals)]
            + [event("2024-04-01", 1.4)],
        },
    }


def snapshot(*securities):
    securities = list(securities) if securities else [security()]
    return {
        "schema_version": "g1-snapshot/v1",
        "as_of": AS_OF,
        "collected_at": "2024-07-10T12:00:00Z",
        "profile": "custom",
        "universe": {
            "name": "Synthetic universe",
            "effective_date": AS_OF,
            "source": "synthetic-fixture",
            "complete": True,
            "members": [s["symbol"] for s in securities],
        },
        "securities": securities,
    }


def candidate(result, symbol="AAA"):
    return next(row for row in result["candidates"] if row["symbol"] == symbol)


def raw_security(split_date, ratio, *, symbol="AAA"):
    """Represent the same economics in actual event-date share units."""
    sec = security(symbol)
    history = sec["dividends"]
    history["basis"] = "as_traded"
    del history["basis_date"]
    for row in history["events"]:
        if row["ex_date"] < split_date:
            row["amount"] *= ratio
    sec["splits"] = {
        "complete": True,
        "source": "synthetic-fixture",
        "coverage_start": "2019-01-01",
        "coverage_end": AS_OF,
        "events": [
            {
                "effective_date": split_date,
                "numerator": ratio,
                "denominator": 1,
                "event_type": "share_split",
                "verified": True,
                "source": "synthetic-fixture",
            }
        ],
    }
    return sec


def test_economic_result_is_deterministic_and_input_is_unchanged():
    payload = snapshot()
    original = copy.deepcopy(payload)
    result = screen_snapshot(payload)
    assert result == screen_snapshot(payload)
    assert payload == original
    assert result["schema_version"] == "g1-screen/v1"
    assert result["as_of"] == AS_OF
    assert len(result["input_sha256"]) == 64
    int(result["input_sha256"], 16)
    row = candidate(result)
    assert row["status"] == "selected"
    assert row["selected"] and row["eligible"]
    assert row["annual_dps"] == pytest.approx(
        {"2020": 1.0, "2021": 1.1, "2022": 1.21, "2023": 1.331}
    )
    assert row["annual_growth"] == pytest.approx([0.1, 0.1, 0.1])
    assert row["dividend_cagr_3y"] == pytest.approx(0.1)
    assert row["dividend_yield_previous_year"] == pytest.approx(0.01331)
    assert row["target_weight"] == pytest.approx(0.1)
    assert not row["reasons"]
    assert result["summary"]["bil_weight"] == pytest.approx(0.9)
    assert result["provenance"]["fully_vintage_point_in_time"] is False


def test_exact_five_percent_growth_and_half_percent_yield_are_inclusive():
    totals = [1.0, 1.05, 1.05**2, 1.05**3]
    result = screen_snapshot(snapshot(security(totals=totals, price=totals[-1] / 0.005)))
    assert candidate(result)["selected"]


@pytest.mark.parametrize(
    ("totals", "price", "reason"),
    [
        ([1.0, 1.049, 1.049**2, 1.049**3], 100.0, "rule:dividend_cagr_below_minimum"),
        ([1.0, 1.3, 1.2, 1.5], 100.0, "rule:annual_dividend_decrease"),
        ([1.0, 1.1, 1.21, 1.331], 267.0, "rule:dividend_yield_below_minimum"),
    ],
)
def test_economic_failures_are_distinct_from_missing_data(totals, price, reason):
    result = screen_snapshot(snapshot(security(totals=totals, price=price)))
    row = candidate(result)
    assert reason in row["reasons"]
    assert row["economic_rule_failed"]
    assert not row["data_incomplete"]
    assert not row["eligible"]
    assert result["allocations"] == [{"symbol": "BIL", "target_weight": 1.0}]


def test_flat_intermediate_year_is_allowed_when_three_year_growth_passes():
    assert candidate(screen_snapshot(snapshot(security(totals=[1.0, 1.0, 1.2, 1.4]))))["selected"]


def test_current_year_dividends_do_not_change_completed_year_growth_or_yield():
    baseline = candidate(screen_snapshot(snapshot()))
    sec = security()
    sec["dividends"]["events"][-1]["amount"] = 999.0
    changed = candidate(screen_snapshot(snapshot(sec)))
    assert changed["annual_dps"] == baseline["annual_dps"]
    assert changed["dividend_cagr_3y"] == baseline["dividend_cagr_3y"]
    assert changed["dividend_yield_previous_year"] == baseline["dividend_yield_previous_year"]


@pytest.mark.parametrize(("age", "eligible"), [(180, True), (181, False)])
def test_latest_ordinary_ex_date_age_is_inclusive_at_180_calendar_days(age, eligible):
    sec = security()
    current = sec["dividends"]["events"][-1]
    current["ex_date"] = (date.fromisoformat(AS_OF) - timedelta(days=age)).isoformat()
    current["available_date"] = current["ex_date"]
    row = candidate(screen_snapshot(snapshot(sec)))
    assert row["latest_regular_age_days"] == age
    assert row["eligible"] is eligible
    assert ("rule:regular_dividend_stale" in row["reasons"]) is (not eligible)


def test_recent_special_does_not_restart_ordinary_dividend_clock():
    sec = security()
    sec["dividends"]["events"][-1]["label"] = "Special dividend"
    row = candidate(screen_snapshot(snapshot(sec)))
    assert row["latest_regular_ex_date"] == "2023-12-15"
    assert "rule:regular_dividend_stale" in row["reasons"]


@pytest.mark.parametrize("missing_year", [2020, 2021, 2022, 2023])
def test_missing_completed_calendar_year_fails_as_data(missing_year):
    sec = security()
    sec["dividends"]["events"] = [
        e for e in sec["dividends"]["events"] if not e["ex_date"].startswith(str(missing_year))
    ]
    row = candidate(screen_snapshot(snapshot(sec)))
    assert not row["eligible"]
    assert row["data_incomplete"]
    assert "data:four_consecutive_completed_dividend_years_missing" in row["reasons"]


def test_four_totals_alone_do_not_establish_a_full_first_calendar_year():
    sec = security()
    sec["dividends"]["events"] = sec["dividends"]["events"][1:]
    row = candidate(screen_snapshot(snapshot(sec)))
    assert not row["full_first_calendar_year_established"]
    assert "data:full_first_calendar_dividend_year_not_established" in row["reasons"]
    assert not row["eligible"]


def test_only_regular_pre_window_payment_establishes_full_first_year():
    sec = security()
    sec["dividends"]["events"][0]["label"] = "Special"
    row = candidate(screen_snapshot(snapshot(sec)))
    assert "data:full_first_calendar_dividend_year_not_established" in row["reasons"]


@pytest.mark.parametrize("label", ["Special", "Supplemental", "One-time", "One Time", "Extra"])
def test_explicit_special_distributions_are_excluded(label):
    sec = security()
    sec["dividends"]["events"].append(event("2020-06-15", 100.0, label=label))
    row = candidate(screen_snapshot(snapshot(sec)))
    assert row["annual_dps"]["2020"] == 1.0
    assert row["excluded_special_count"] == 1
    assert row["selected"]


def test_large_distribution_without_special_label_is_not_silently_discarded():
    sec = security()
    sec["dividends"]["events"].append(event("2020-06-15", 100.0))
    row = candidate(screen_snapshot(snapshot(sec)))
    assert row["annual_dps"]["2020"] == 101.0
    assert "rule:annual_dividend_decrease" in row["reasons"]
    assert row["excluded_special_count"] == 0


def test_ranking_is_growth_descending_then_symbol_with_ten_fixed_slots():
    tickers = [f"S{n:02d}" for n in range(12)]
    result = screen_snapshot(snapshot(*(security(t) for t in reversed(tickers))))
    assert [r["symbol"] for r in result["selected"]] == tickers[:10]
    assert [r["rank"] for r in result["selected"]] == list(range(1, 11))
    assert all(r["target_weight"] == pytest.approx(0.1) for r in result["selected"])
    assert candidate(result, "S10")["status"] == "eligible_not_selected"
    assert candidate(result, "S10")["eligible"]
    assert not candidate(result, "S10")["selected"]
    assert "BIL" not in {r["symbol"] for r in result["allocations"]}
    assert sum(a["target_weight"] for a in result["allocations"]) == pytest.approx(1.0)
    higher = security("ZZZ", totals=[1.0, 1.2, 1.44, 1.728])
    two = screen_snapshot(snapshot(security("AAA"), higher))
    assert [r["symbol"] for r in two["selected"]] == ["ZZZ", "AAA"]
    assert two["summary"]["bil_weight"] == pytest.approx(0.8)


@pytest.mark.parametrize(
    ("split_date", "ratio"), [("2022-06-01", 4), ("2022-06-01", 0.5), ("2022-12-15", 3)]
)
def test_share_split_reverse_split_and_same_ex_date_normalize_to_decision_units(split_date, ratio):
    baseline = candidate(screen_snapshot(snapshot()))
    normalized = candidate(screen_snapshot(snapshot(raw_security(split_date, ratio))))
    for key in ["annual_dps", "dividend_cagr_3y", "dividend_yield_previous_year"]:
        assert normalized[key] == pytest.approx(baseline[key])
    assert normalized["selected"]


def test_future_split_has_no_effect_on_historical_ranking():
    sec = raw_security("2022-06-01", 4)
    sec["splits"]["events"].append(
        {
            "effective_date": "2025-01-01",
            "numerator": 100,
            "denominator": 1,
            "event_type": "share_split",
            "verified": True,
            "source": "synthetic-fixture",
        }
    )
    row = candidate(screen_snapshot(snapshot(sec)))
    assert row["annual_dps"]["2020"] == pytest.approx(1.0)
    assert row["dividend_cagr_3y"] == pytest.approx(0.1)


@pytest.mark.parametrize(
    ("field", "value"),
    [("verified", False), ("event_type", "spin_off"), ("numerator", 0), ("denominator", 0)],
)
def test_ambiguous_or_invalid_historical_share_action_is_rejected(field, value):
    sec = raw_security("2022-06-01", 4)
    sec["splits"]["events"][0][field] = value
    with pytest.raises(InputError):
        screen_snapshot(snapshot(sec))


def test_as_traded_dividends_require_an_audited_split_history():
    sec = raw_security("2022-06-01", 4)
    del sec["splits"]
    with pytest.raises(InputError):
        screen_snapshot(snapshot(sec))


def test_future_ex_date_and_not_yet_available_data_cannot_change_known_totals():
    sec = security()
    sec["dividends"]["events"].extend(
        [
            event("2025-01-01", 1000.0, available_date="2024-06-01"),
            event("2020-01-01", 1000.0, available_date="2024-07-01"),
        ]
    )
    row = candidate(screen_snapshot(snapshot(sec)))
    assert row["annual_dps"]["2020"] == pytest.approx(1.0)
    assert row["selected"]
    assert row["ignored_future_count"] >= 2


def test_missing_publication_dates_are_disclosed_without_claiming_vintage_pit():
    sec = security()
    for row in sec["dividends"]["events"]:
        del row["available_date"]
    result = screen_snapshot(snapshot(sec))
    assert candidate(result)["selected"]
    assert result["warnings"]
    assert result["provenance"]["fully_vintage_point_in_time"] is False


def test_exact_duplicate_dividend_is_deduplicated_but_conflicting_amount_fails():
    sec = security()
    duplicate = copy.deepcopy(sec["dividends"]["events"][1])
    sec["dividends"]["events"].append(duplicate)
    row = candidate(screen_snapshot(snapshot(sec)))
    assert row["annual_dps"]["2020"] == 1.0
    assert row["duplicate_removed_count"] == 1
    duplicate["amount"] = 2.0
    with pytest.raises(InputError):
        screen_snapshot(snapshot(sec))


@pytest.mark.parametrize("missing_first", [True, False])
def test_duplicate_merge_keeps_availability_evidence_regardless_of_order(missing_first):
    sec = security()
    known = copy.deepcopy(sec["dividends"]["events"][1])
    missing = copy.deepcopy(known)
    del missing["available_date"]
    pair = [missing, known] if missing_first else [known, missing]
    sec["dividends"]["events"][1:2] = pair
    result = screen_snapshot(snapshot(sec))
    row = candidate(result)
    assert row["duplicate_removed_count"] == 1
    assert row["missing_availability_count"] == 0
    assert result["warnings"] == screen_snapshot(snapshot(security()))["warnings"]


def test_ordinary_and_special_on_same_ex_date_are_not_duplicate_conflicts():
    sec = security()
    sec["dividends"]["events"].append(event("2020-12-15", 5.0, label="Special"))
    row = candidate(screen_snapshot(snapshot(sec)))
    assert row["annual_dps"]["2020"] == 1.0
    assert row["excluded_special_count"] == 1


@pytest.mark.parametrize(
    "field",
    [
        "dividend_complete",
        "identity",
        "unavailable",
        "missing_price",
        "missing_history",
        "coverage_starts_late",
        "coverage_ends_early",
    ],
)
def test_data_unavailable_candidates_are_retained_with_data_reasons(field):
    sec = security()
    if field == "dividend_complete":
        sec["dividends"]["complete"] = False
    elif field == "identity":
        sec["identity_verified"] = False
    elif field == "unavailable":
        sec = {
            "symbol": "AAA",
            "company_name": "Synthetic AAA",
            "data_status": "unavailable",
            "data_reason": "Synthetic missing historical evidence",
        }
    elif field == "missing_price":
        del sec["price"]
    elif field == "missing_history":
        del sec["dividends"]
    elif field == "coverage_starts_late":
        sec["dividends"]["coverage_start"] = "2021-01-01"
    else:
        sec["dividends"]["coverage_end"] = "2024-05-31"
    result = screen_snapshot(snapshot(sec))
    row = candidate(result)
    assert row["data_incomplete"]
    assert not row["eligible"]
    assert any(reason.startswith("data:") for reason in row["reasons"])
    assert result["summary"]["data_incomplete_count"] == 1


@pytest.mark.parametrize("symbol", ["AXP", "GS", "JPM", "TRV", "UNH"])
def test_frozen_financial_and_insurance_exclusions_remain_explicit(symbol):
    row = candidate(screen_snapshot(snapshot(security(symbol))), symbol)
    assert "rule:financial_or_insurance_business_excluded" in row["reasons"]
    assert not row["eligible"]


@pytest.mark.parametrize("symbol", ["DD", "DWDP"])
def test_frozen_unresolved_identity_exclusions_are_data_failures(symbol):
    row = candidate(screen_snapshot(snapshot(security(symbol))), symbol)
    assert row["data_incomplete"]
    assert not row["eligible"]


@pytest.mark.parametrize("close", [0, -1, float("nan"), float("inf"), True, "bad"])
def test_invalid_decision_prices_fail_closed(close):
    sec = security(price=close)
    with pytest.raises(InputError):
        screen_snapshot(snapshot(sec))


@pytest.mark.parametrize("amount", [0, -1, float("nan"), float("inf"), True, "bad"])
def test_invalid_cash_dividend_values_fail_closed(amount):
    sec = security()
    sec["dividends"]["events"][1]["amount"] = amount
    with pytest.raises(InputError):
        screen_snapshot(snapshot(sec))


@pytest.mark.parametrize(
    "mutation",
    [
        "wrong_version",
        "invalid_as_of",
        "future_price",
        "stale_price",
        "wrong_price_basis",
        "wrong_dividend_basis",
        "wrong_basis_date",
        "incomplete_universe",
        "future_universe",
        "duplicate_member",
        "missing_security",
        "duplicate_security",
        "unknown_profile",
    ],
)
def test_structural_and_share_basis_errors_are_not_partial_successes(mutation):
    payload = snapshot()
    sec = payload["securities"][0]
    if mutation == "wrong_version":
        payload["schema_version"] = "g1-snapshot/v0"
    elif mutation == "invalid_as_of":
        payload["as_of"] = "not-a-date"
    elif mutation in {"future_price", "stale_price"}:
        sec["price"]["date"] = "2024-07-01" if mutation == "future_price" else "2024-06-27"
    elif mutation == "wrong_price_basis":
        sec["price"]["basis"] = "total_return_adjusted"
    elif mutation == "wrong_dividend_basis":
        sec["dividends"]["basis"] = "unknown"
    elif mutation == "wrong_basis_date":
        sec["dividends"]["basis_date"] = "2026-12-04"
    elif mutation == "incomplete_universe":
        payload["universe"]["complete"] = False
    elif mutation == "future_universe":
        payload["universe"]["effective_date"] = "2025-01-01"
    elif mutation == "duplicate_member":
        payload["universe"]["members"].append("AAA")
    elif mutation == "missing_security":
        payload["securities"] = []
    elif mutation == "duplicate_security":
        payload["securities"].append(copy.deepcopy(sec))
    else:
        payload["profile"] = "g2"
    with pytest.raises(InputError):
        screen_snapshot(payload)


def test_dow_profile_requires_thirty_unique_members():
    payload = snapshot()
    payload["profile"] = "g1_dow"
    with pytest.raises(InputError):
        screen_snapshot(payload)
    payload = snapshot(*(security(f"S{n:02d}") for n in range(30)))
    payload["profile"] = "g1_dow"
    result = screen_snapshot(payload)
    assert result["summary"]["universe_count"] == 30
    assert result["summary"]["selected_count"] == 10


def test_bil_is_reserved_for_residual_allocation_and_not_a_ranked_stock():
    with pytest.raises(InputError):
        screen_snapshot(snapshot(security("BIL")))


@pytest.mark.parametrize("location", ["price", "dividends", "event"])
def test_explicit_non_usd_currency_cannot_be_mixed_into_a_usd_yield(location):
    sec = security()
    if location == "event":
        sec["dividends"]["events"][2]["currency"] = "EUR"
    else:
        sec[location]["currency"] = "EUR"
    with pytest.raises(InputError):
        screen_snapshot(snapshot(sec))


def test_explicit_usd_dividend_currency_is_compatible_with_the_snapshot_contract():
    sec = security()
    sec["dividends"]["currency"] = "USD"
    for row in sec["dividends"]["events"]:
        row["currency"] = "USD"
    assert candidate(screen_snapshot(snapshot(sec)))["selected"]


@pytest.mark.parametrize("field", ["profile", "data_status"])
def test_non_string_enum_values_are_input_errors_not_uncaught_type_errors(field):
    payload = snapshot()
    if field == "profile":
        payload["profile"] = {}
    else:
        payload["securities"][0]["data_status"] = []
    with pytest.raises(InputError):
        screen_snapshot(payload)


def test_malformed_future_or_explicit_special_amounts_do_not_pollute_known_regular_cash():
    sec = security()
    sec["dividends"]["events"].extend(
        [
            event("2025-01-01", "unusable-future-amount"),
            event("2020-06-01", "unusable-special-amount", label="Special"),
        ]
    )
    row = candidate(screen_snapshot(snapshot(sec)))
    assert row["selected"]
    assert row["annual_dps"]["2020"] == 1.0


def invoke_cli(input_path, output_dir, *extra):
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT_DIR / "screen_dividend_growth.py"),
            "--input-json",
            str(input_path),
            "--output-dir",
            str(output_dir),
            *extra,
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )


def test_cli_writes_json_markdown_and_csv_with_selection_audit(tmp_path):
    source = tmp_path / "synthetic snapshot.json"
    source.write_text(json.dumps(snapshot()), encoding="utf-8")
    output_dir = tmp_path / "output with spaces"
    result = invoke_cli(source, output_dir)
    assert result.returncode == 0, result.stderr
    stem = f"g1_dividend_growth_{AS_OF}"
    artifacts = {p.name for p in output_dir.iterdir()}
    assert {stem + ".json", stem + ".md", stem + ".csv"} <= artifacts
    report = json.loads((output_dir / (stem + ".json")).read_text())
    assert [row["symbol"] for row in report["selected"]] == ["AAA"]
    assert "AAA" in (output_dir / (stem + ".md")).read_text()
    with (output_dir / (stem + ".csv")).open(newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert any(r["symbol"] == "AAA" and r["status"] == "selected" for r in rows)
    assert math.isfinite(float(next(r for r in rows if r["symbol"] == "AAA")["target_weight"]))


@pytest.mark.parametrize(
    "failure", ["malformed_json", "invalid_snapshot", "missing_file", "bad_flag"]
)
def test_cli_failure_is_nonzero_stderr_and_does_not_emit_success_artifacts(tmp_path, failure):
    source = tmp_path / "input.json"
    output_dir = tmp_path / "output"
    if failure != "missing_file":
        source.write_text(
            "{"
            if failure == "malformed_json"
            else json.dumps({} if failure == "invalid_snapshot" else snapshot())
        )
    result = invoke_cli(
        source, output_dir, *(["--unknown-option"] if failure == "bad_flag" else [])
    )
    assert result.returncode == (2 if failure == "bad_flag" else 1)
    assert result.stderr.strip()
    assert "traceback" not in result.stderr.lower()
    assert not output_dir.exists() or not list(output_dir.iterdir())


def test_bundled_example_runs_from_an_unrelated_working_directory(tmp_path):
    result = subprocess.run(
        [sys.executable, str(SCRIPT_DIR / "run_example.py")],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )
    assert result.returncode == 0, result.stderr
    output_dir = tmp_path / "reports"
    stem = "g1_dividend_growth_2026-06-30"
    assert {path.name for path in output_dir.iterdir()} == {
        f"{stem}.json",
        f"{stem}.md",
        f"{stem}.csv",
    }
    report = json.loads((output_dir / f"{stem}.json").read_text())
    assert report["profile"] == "custom"
    assert [row["symbol"] for row in report["selected"]] == ["SYN1"]


@pytest.mark.parametrize("location", ["root", "nested_price"])
def test_cli_rejects_duplicate_json_keys_instead_of_overwriting_financial_evidence(
    tmp_path, location
):
    source = tmp_path / "duplicate-key.json"
    raw = json.dumps(snapshot())
    if location == "root":
        raw = raw.replace(
            '"as_of": "2024-06-28"', '"as_of": "2024-06-28", "as_of": "2024-06-28"', 1
        )
    else:
        raw = raw.replace('"close": 100.0', '"close": 100.0, "close": 200.0', 1)
    source.write_text(raw)
    output_dir = tmp_path / "output"
    result = invoke_cli(source, output_dir)
    assert result.returncode == 1
    assert "duplicate" in result.stderr.lower()
    assert "traceback" not in result.stderr.lower()
    assert not output_dir.exists() or not list(output_dir.iterdir())


def test_failed_report_write_keeps_previous_set_and_leaves_no_temp_files(tmp_path, monkeypatch):
    import screen_dividend_growth as module

    output_dir = tmp_path / "output"
    first = screen_snapshot(snapshot())
    paths = module._write_reports(first, output_dir)
    before = {path.name: path.read_bytes() for path in paths}

    second = copy.deepcopy(first)
    second["selected"] = []
    real_open = Path.open

    def failing_open(self, *args, **kwargs):
        if self.name.endswith(".md.tmp"):
            raise PermissionError("simulated write failure")
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", failing_open)
    with pytest.raises(PermissionError):
        module._write_reports(second, output_dir)
    monkeypatch.undo()

    assert {path.name: path.read_bytes() for path in output_dir.iterdir()} == before


def test_failed_report_replace_restores_previous_set(tmp_path, monkeypatch):
    import screen_dividend_growth as module

    output_dir = tmp_path / "output"
    first = screen_snapshot(snapshot())
    paths = module._write_reports(first, output_dir)
    before = {path.name: path.read_bytes() for path in paths}

    second = copy.deepcopy(first)
    second["selected"] = []
    real_replace = module.os.replace
    calls = []

    def failing_replace(src, dst):
        calls.append(dst)
        if len(calls) == 2:
            raise PermissionError("simulated replace failure")
        return real_replace(src, dst)

    monkeypatch.setattr(module.os, "replace", failing_replace)
    with pytest.raises(PermissionError):
        module._write_reports(second, output_dir)
    monkeypatch.undo()

    assert {path.name: path.read_bytes() for path in output_dir.iterdir()} == before


def test_failed_restore_keeps_backup_and_restores_the_rest(tmp_path, monkeypatch):
    import screen_dividend_growth as module

    output_dir = tmp_path / "output"
    first = screen_snapshot(snapshot())
    paths = module._write_reports(first, output_dir)
    before = {path.name: path.read_bytes() for path in paths}

    second = copy.deepcopy(first)
    second["selected"] = []
    real_replace = module.os.replace

    def failing_replace(src, dst):
        name = Path(src).name
        if name.endswith(".csv.tmp") or (name.endswith(".json.bak")):
            raise PermissionError("simulated failure")
        return real_replace(src, dst)

    monkeypatch.setattr(module.os, "replace", failing_replace)
    with pytest.raises(PermissionError):
        module._write_reports(second, output_dir)
    monkeypatch.undo()

    json_name, md_name, _ = (path.name for path in paths)
    backup = output_dir / f".{json_name}.bak"
    assert backup.read_bytes() == before[json_name]
    assert (output_dir / md_name).read_bytes() == before[md_name]
    assert not list(output_dir.glob(".*.tmp"))


def test_retry_refuses_to_run_while_a_recovery_backup_remains(tmp_path, monkeypatch):
    import screen_dividend_growth as module

    output_dir = tmp_path / "output"
    first = screen_snapshot(snapshot())
    paths = module._write_reports(first, output_dir)
    json_name = paths[0].name
    backup = output_dir / f".{json_name}.bak"
    backup.write_bytes(b"previous complete set")

    second = copy.deepcopy(first)
    second["selected"] = []
    with pytest.raises(FileExistsError):
        module._write_reports(second, output_dir)

    assert backup.read_bytes() == b"previous complete set"
    assert not list(output_dir.glob(".*.tmp"))


@pytest.mark.parametrize("field", ["label", "frequency"])
def test_non_text_classification_field_is_rejected(field):
    sec = security()
    sec["dividends"]["events"][0][field] = ["Special"]
    with pytest.raises(InputError):
        screen_snapshot(snapshot(sec))
