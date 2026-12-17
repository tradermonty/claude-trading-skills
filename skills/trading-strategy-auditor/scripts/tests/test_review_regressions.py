"""Regression tests for the independent-review findings (items 1-14 and nits)."""

import copy
import json
from datetime import date, timedelta

import auditor_evidence as ev
import auditor_render as render
import auditor_series as sres
import fixture_builder as fb
import pytest
from fixture_builder import blocker_codes, probe_of, run_cli, standard_case, weekdays


def _all_text(out_dir):
    return "\n".join(p.read_text(encoding="utf-8") for p in sorted(out_dir.iterdir()))


def _net_return_case(tmp_path, meta_extra, claim_over=None, dates=None, rets=None):
    case = standard_case(tmp_path / "c", claim_over)
    dates = dates or weekdays()
    rets = rets if rets is not None else [0.0004] * len(dates)
    case.add_file("art-strategy", "series_csv", "strategy.csv", fb.returns_csv(dates, rets))
    for s in case.manifest["series"]:
        if s["id"] == "strategy":
            s["value_column"] = "net_return"
            s.update(meta_extra)
    return case


def _report(case, tmp_path):
    code, report, out = run_cli(case.write(), tmp_path / "out")
    assert code == 0 and report is not None
    return report, out


# ---------------------------------------------------------------------------
# 1. net_return without initial_capital / start_date
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "extra",
    [
        {},
        {"initial_capital": 100.0},
        {"start_date": "2024-01-01"},
        {"initial_capital": -5, "start_date": "2024-01-01"},
        {"initial_capital": "100", "start_date": "2024-01-01"},
    ],
)
def test_net_return_missing_capital_or_start_is_a_report_not_a_crash(tmp_path, extra):
    case = _net_return_case(tmp_path, extra)
    report, _ = _report(case, tmp_path)
    codes = blocker_codes(report)
    assert "series_probe_failed:initial_capital" in codes or "manifest_invalid" in codes
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"
    assert report["achieved_mode"] == "quick_review"


# ---------------------------------------------------------------------------
# 2. non-object artifacts and a type fuzz over every manifest path
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad", [[1], [[]], [0], ["x"], [None], [True]])
def test_non_object_artifact_entries_give_manifest_invalid(tmp_path, bad):
    case = standard_case(tmp_path / "c")
    case.manifest["artifacts"] = bad
    report, _ = _report(case, tmp_path)
    assert "manifest_invalid" in blocker_codes(report)
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"


def _paths(node, prefix=()):
    yield prefix
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _paths(v, prefix + (k,))
    elif isinstance(node, list) and node:
        yield from _paths(node[0], prefix + (0,))


def _set(root, path, value):
    node = root
    for key in path[:-1]:
        node = node[key]
    if value is fb_MISSING:
        if isinstance(node, dict):
            node.pop(path[-1], None)
        return
    node[path[-1]] = value


fb_MISSING = object()
FUZZ_VALUES = [[], {}, 5, -1, True, None, "zz-unknown", 1e30, fb_MISSING]


def _fuzz_cases(tmp_path):
    case = standard_case(tmp_path / "base")
    case.manifest["claim"]["reported_metrics"] = [
        {
            "metric": "total_return",
            "value": 0.1,
            "decimals": 2,
            "source_artifact": "art-strategy",
            "convention": {"basis": "nav_end_over_anchor", "period": "claim_period"},
        }
    ]
    case.manifest["stress_windows"] = [
        {"id": "w1", "label": "w", "start": "2024-03-01", "end": "2024-03-29"}
    ]
    case.manifest["claim"]["decision_criteria"]["stop_rules"] = [{"kind": "risk_limit_breached"}]
    case.write()
    base = json.loads((case.root / "manifest.json").read_text())
    return case, base


def test_type_fuzz_over_every_manifest_path_never_raises(tmp_path):
    case, base = _fuzz_cases(tmp_path)
    paths = [p for p in _paths(base) if p]
    assert len(paths) > 60
    n = 0
    for path in paths:
        for value in FUZZ_VALUES:
            m = copy.deepcopy(base)
            _set(m, path, value)
            target = case.root / "fuzz.json"
            target.write_text(json.dumps(m), encoding="utf-8")
            code, report, _ = run_cli(target, tmp_path / f"out{n}")
            n += 1
            assert code in (0, 2), (path, value)
            if code == 0:
                assert report["trade_authorization"] == "NOT_AUTHORIZED", (path, value)


# ---------------------------------------------------------------------------
# 3. finite but extreme values never raise and never emit inf
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "navs",
    [[1.0, 1e150, 1e300], [1.0, 1e200, 1e300], [1e-300, 1.0, 1e300], [1e300, 1e-300, 1e300]],
)
def test_extreme_nav_values_never_overflow_or_emit_inf(tmp_path, navs):
    dates = weekdays(date(2024, 1, 2), date(2024, 1, 4))
    claim = {"period": {"start": "2024-01-02", "end": "2024-01-04"}}
    case = standard_case(tmp_path / "c", claim)
    case.add_series("strategy", "strategy", dates, navs)
    case.add_series("benchmark", "benchmark", dates, [100.0, 101.0, 102.0])
    report, out = _report(case, tmp_path)
    text = _all_text(out).lower()
    assert "infinity" not in text and '"nan"' not in text and ": inf" not in text
    assert report["trade_authorization"] == "NOT_AUTHORIZED"


def test_extreme_returns_year_long_series_still_a_report(tmp_path):
    case = standard_case(tmp_path / "c")
    dates = weekdays()
    navs = [10.0 ** (-300 + (600 * i) / (len(dates) - 1)) for i in range(len(dates))]
    case.add_series("strategy", "strategy", dates, navs)
    report, out = _report(case, tmp_path)
    assert "Infinity" not in _all_text(out) and report["trade_authorization"] == "NOT_AUTHORIZED"


# ---------------------------------------------------------------------------
# 4. net_return start_date far before the first row hides missing years
# ---------------------------------------------------------------------------


def test_start_date_far_before_first_row_is_a_gap_fail(tmp_path):
    case = _net_return_case(tmp_path, {"initial_capital": 100.0, "start_date": "2000-01-03"})
    report, _ = _report(case, tmp_path)
    gaps = [p for p in report["series_validation"][0]["probes"] if p["id"] == "gaps"][0]
    assert gaps["status"] == "FAIL"
    assert "series_probe_failed:gaps" in blocker_codes(report)


def test_start_date_on_previous_session_is_accepted(tmp_path):
    case = _net_return_case(tmp_path, {"initial_capital": 100.0, "start_date": "2024-01-01"})
    report, _ = _report(case, tmp_path)
    assert probe_of(report, "A1", "strategy_series_verified")["status"] == "PASS"


# ---------------------------------------------------------------------------
# 5. sessions calendar must cover the whole claim period
# ---------------------------------------------------------------------------


def test_sessions_calendar_ending_before_claim_end_fails_coverage(tmp_path):
    case = standard_case(tmp_path / "c")
    short = [d for d in weekdays() if d <= date(2024, 6, 28)]
    case.add_file(
        "art-cal",
        "calendar_csv",
        "cal.csv",
        "date\n" + "\n".join(d.isoformat() for d in short) + "\n",
    )
    case.manifest["calendar"] = {"kind": "sessions_artifact", "artifact_id": "art-cal"}
    for sid in ("strategy", "benchmark"):
        case.add_series(sid, sid, short, fb.nav_path(short, 3 if sid == "strategy" else 4))
    report, _ = _report(case, tmp_path)
    cov = [p for p in report["series_validation"][0]["probes"] if p["id"] == "coverage"][0]
    assert cov["status"] == "FAIL" and "calendar" in cov["reason"]
    assert report["achieved_mode"] == "quick_review"


# ---------------------------------------------------------------------------
# 6. user-controlled dict keys are redacted
# ---------------------------------------------------------------------------


def test_provenance_keys_are_allowlisted_and_never_leak(tmp_path):
    case = standard_case(tmp_path / "c")
    case.manifest["claim"]["provenance"]["token=ZZSECRETZZ"] = {"fixed_before_testing": True}
    report, out = _report(case, tmp_path)
    assert "ZZSECRETZZ" not in _all_text(out)
    assert "manifest_invalid" in blocker_codes(report)


def test_series_id_keys_in_observed_are_redacted(tmp_path):
    case = standard_case(tmp_path / "c")
    case.add_series("acct-123456789012", "control", weekdays(), fb.nav_path(weekdays(), 5))
    _, out = _report(case, tmp_path)
    assert "123456789012" not in _all_text(out)


def test_redact_report_redacts_keys():
    import auditor_redact as red

    clean, n = red.redact_report({"api_key=ABCD1234": {"x": 1}, "ok": 2})
    assert "ABCD1234" not in json.dumps(clean) and n >= 1


# ---------------------------------------------------------------------------
# 7. reported CAGR under one year is not compared
# ---------------------------------------------------------------------------


def _cagr_item(value, source="art-strategy"):
    return {
        "metric": "cagr",
        "value": value,
        "decimals": 6,
        "source_artifact": source,
        "convention": {"day_count": "act_365_25", "period": "claim_period"},
    }


def test_reported_cagr_under_one_year_is_not_tested_and_not_blocking(tmp_path):
    case = standard_case(tmp_path / "c")
    report, _ = _report(case, tmp_path)
    cum = report["series_validation"][0]["metrics"]["total_return"]
    assert report["series_validation"][0]["metrics"]["cagr"] is None
    case2 = standard_case(tmp_path / "c2")
    case2.manifest["claim"]["reported_metrics"] = [_cagr_item(round(cum, 6))]
    report2, _ = _report(case2, tmp_path / "r2")
    probe = probe_of(report2, "A1", "reported_vs_recomputed")
    assert probe["status"] == "NOT_TESTED"
    assert probe["reason"] == "period under one year; CAGR not compared"
    assert "reported_metric_not_tested" not in blocker_codes(report2)
    assert "cumulative" not in json.dumps(probe["observed"])


def test_reported_cagr_wrong_value_is_not_a_contradiction_under_one_year(tmp_path):
    case = standard_case(tmp_path / "c")
    case.manifest["claim"]["reported_metrics"] = [_cagr_item(0.9)]
    report, _ = _report(case, tmp_path)
    assert probe_of(report, "A1", "reported_vs_recomputed")["status"] == "NOT_TESTED"
    assert "reproduction_contradiction" not in blocker_codes(report)
    assert report["disposition"] != "INVALID_BACKTEST"


# ---------------------------------------------------------------------------
# 8. round trips do not depend on file order
# ---------------------------------------------------------------------------


def _fill(d, side, qty=10.0, sym="AAA"):
    return ev.Fill(date(2024, 3, d), sym, side, qty, 10.0, 0.0, date(2024, 3, d))


def test_round_trips_independent_of_file_order():
    fills = [_fill(4, "buy"), _fill(5, "sell"), _fill(6, "buy", 5.0), _fill(7, "sell", 5.0)]
    assert ev.round_trips(fills) == 2
    assert ev.round_trips(list(reversed(fills))) == 2
    assert ev.round_trips([fills[1], fills[0], fills[3], fills[2]]) == 2


def test_same_day_open_and_close_counts_once():
    assert ev.round_trips([_fill(4, "sell"), _fill(4, "buy")]) == 1


# ---------------------------------------------------------------------------
# 9. calendar span over 80 years is not silently skipped
# ---------------------------------------------------------------------------


def test_gap_probe_over_80_year_span_is_not_silently_passed():
    cal = sres.Calendar("weekdays", [])
    assert cal.sessions_between(date(1900, 1, 1), date(2024, 1, 1)) is None
    meta = {
        "value_column": "net_return",
        "initial_capital": 100.0,
        "start_date": "1900-01-01",
        "flow_treatment": "none",
        "basis": "net",
    }
    data = sres.SeriesData()
    data.value_column = "net_return"
    data.rows = [(date(1900, 1, 2), 0.001, None), (date(2024, 1, 2), 0.001, None)]
    probes, _ = sres.validate_series(meta, data, cal, None, set())
    gaps = [p for p in probes if p["id"] == "gaps"][0]
    assert gaps["status"] in ("FAIL", "NOT_TESTED") and "span" in gaps["reason"]


# ---------------------------------------------------------------------------
# 10. declared_clock and fills_sanity agree on lag
# ---------------------------------------------------------------------------


def _clock_case(tmp_path, lag, execution="next_session_open"):
    clock = dict(fb.base_claim()["trading_clock"], execution=execution, execution_lag_sessions=lag)
    return standard_case(tmp_path / "c", {"trading_clock": clock})


def test_next_session_with_zero_lag_is_a_contradiction(tmp_path):
    report, _ = _report(_clock_case(tmp_path, 0), tmp_path)
    probe = probe_of(report, "A2", "declared_clock")
    assert probe["status"] == "WARN" and "pass_basis" not in probe
    assert "clock_contradiction" in blocker_codes(report)


def test_fill_on_decision_day_is_impossible_for_next_session_even_with_lag_zero(tmp_path):
    case = _clock_case(tmp_path, 0)
    d = date(2024, 3, 4)
    case.add_file(
        "art-fills",
        "fills_csv",
        "fills.csv",
        "date,symbol,side,quantity,price,fees,decision_date\n"
        f"{d.isoformat()},AAA,buy,10,10,0.1,{d.isoformat()}\n",
    )
    case.manifest["fills"] = {"artifact_id": "art-fills"}
    report, _ = _report(case, tmp_path)
    assert probe_of(report, "A4", "fills_sanity")["status"] == "FAIL"


# ---------------------------------------------------------------------------
# 11. check status aggregation matches plan 4.1
# ---------------------------------------------------------------------------


def test_optional_probe_without_blocker_does_not_change_status():
    from auditor_probe import build_check, make_probe

    probes = [
        make_probe("p1", "advancement", "PASS", "reported"),
        make_probe("p2", "optional", "WARN", "reported", reason="note", blockers=None),
    ]
    record, blockers, _ = build_check("AX", "t", probes)
    assert record["status"] == "PASS" and not blockers


def test_optional_probe_with_blocker_aggregates():
    from auditor_probe import B, build_check, make_probe

    probes = [
        make_probe("p1", "advancement", "PASS", "reported"),
        make_probe(
            "p2",
            "optional",
            "WARN",
            "reported",
            reason="x",
            blockers=[B("c", "HOLD", "m", (), None, True)],
        ),
    ]
    record, blockers, _ = build_check("AX", "t", probes)
    assert record["status"] == "WARN" and len(blockers) == 1


# ---------------------------------------------------------------------------
# 12. dividend probe with A3 not applicable
# ---------------------------------------------------------------------------


def test_dividend_blocker_check_id_matches_the_record_holding_the_probe(tmp_path):
    case = standard_case(tmp_path / "c")
    for s in case.manifest["series"]:
        if s["id"] == "benchmark":
            s["total_return"] = False
    report, _ = _report(case, tmp_path)
    blocker = next(b for b in report["blocking_reasons"] if b["code"] == "total_return_mismatch")
    holder = [c for c in report["checks"] if c["id"] == blocker["check_id"]][0]
    assert any(p["id"] == blocker["probe_id"] for p in holder["probes"])
    pairs = [e.get("pair") for e in report["series_validation"] if e.get("pair")]
    assert ["strategy", "compared"] not in pairs
    assert "benchmark" in json.dumps(holder["probes"])


# ---------------------------------------------------------------------------
# 13. tolerance overrides are echoed and loosening needs provenance
# ---------------------------------------------------------------------------


def test_loosened_tolerance_is_echoed_and_flagged_retrospective(tmp_path):
    case = standard_case(tmp_path / "c", {"tolerances": {"metric_abs": 0.2}})
    case.manifest["claim"]["reported_metrics"] = [
        {
            "metric": "total_return",
            "value": 0.0,
            "decimals": 2,
            "source_artifact": "art-strategy",
            "convention": {"basis": "nav_end_over_anchor", "period": "claim_period"},
        }
    ]
    report, _ = _report(case, tmp_path)
    crit = probe_of(report, "A1", "reported_vs_recomputed")["criterion"]
    assert "0.2" in crit
    assert report["claims"]["provenance_labels"]["tolerances"] == "retrospective"
    assert "criteria_retrospective" in blocker_codes(report)


def test_default_tolerances_need_no_provenance(tmp_path):
    report, _ = _report(standard_case(tmp_path / "c"), tmp_path)
    assert "criteria_retrospective" not in blocker_codes(report)


def test_loosened_tolerance_predeclared_is_not_retrospective(tmp_path):
    case = standard_case(tmp_path / "c", {"tolerances": {"metric_abs": 0.2}})
    case.manifest["claim"]["provenance"]["tolerances"] = {"fixed_before_testing": True}
    report, _ = _report(case, tmp_path)
    assert "criteria_retrospective" not in blocker_codes(report)


# ---------------------------------------------------------------------------
# 14. markdown escaping
# ---------------------------------------------------------------------------


def test_md_escape_keeps_quotes_and_escapes_markup():
    assert render.md_escape('it\'s "x" & <b>') == 'it\'s "x" &amp; &lt;b&gt;'
    assert render.md_escape("# h") == "\\# h"
    assert "&#x27;" not in render.md_escape("a'b") and "&quot;" not in render.md_escape('a"b')


def test_md_escape_breaks_bare_url_autolinks():
    out = render.md_escape("see https://example.com/x and www.example.com")
    assert "https://" not in out and "www." not in out


def test_rendered_markdown_has_no_entity_noise(tmp_path):
    case = standard_case(tmp_path / "c")
    case.manifest["claim"]["strategy"]["name"] = 'Bob\'s "Model"'
    case.manifest["claim"]["benchmark"] = "https://example.com/idx"
    case.manifest["claim"]["reported_metrics"] = [_cagr_item(0.9)]
    _, out = _report(case, tmp_path)
    md = (out / "audit.md").read_text(encoding="utf-8")
    assert "&#x27;" not in md and "&quot;" not in md and "&\\#" not in md
    assert "Bob's" in md and "https://example.com" not in md


# ---------------------------------------------------------------------------
# Nits
# ---------------------------------------------------------------------------


def test_achieved_mode_never_exceeds_requested(tmp_path):
    case = standard_case(tmp_path / "c", mode="quick_review")
    report, _ = _report(case, tmp_path)
    assert report["achieved_mode"] == "quick_review"


def test_write_outputs_replaces_only_after_all_temp_files_exist(tmp_path, monkeypatch):
    import os

    calls = []
    real_replace = os.replace

    def spy(src, dst):
        calls.append(("replace", sorted(p.name for p in tmp_path.glob("o/*/*.tmp*"))))
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", spy)
    case = standard_case(tmp_path / "c")
    code, _, _ = run_cli(case.write(), tmp_path / "o")
    assert code == 0 and calls
    assert len(calls[0][1]) == 3


def test_rejected_artifact_path_is_not_echoed_beyond_basename(tmp_path):
    case = standard_case(tmp_path / "c")
    case.manifest["artifacts"][0]["path"] = "/Users/alice/private/data.csv"
    report, out = _report(case, tmp_path)
    text = _all_text(out)
    assert "alice" not in text and "/Users" not in text


def test_second_base_portfolio_series_is_a_manifest_error(tmp_path):
    case = standard_case(tmp_path / "c")
    dates = weekdays()
    case.add_series("base1", "base_portfolio", dates, fb.nav_path(dates, 21))
    case.add_series("base2", "base_portfolio", dates, fb.nav_path(dates, 22))
    report, _ = _report(case, tmp_path)
    assert "manifest_invalid" in blocker_codes(report)


def test_python39_compatible_syntax():
    import ast
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    for path in sorted(root.glob("*.py")):
        ast.parse(path.read_text(encoding="utf-8"), feature_version=(3, 9))


_ = timedelta


def test_only_optional_probes_without_blocker_leave_status_unchanged():
    from auditor_probe import build_check, make_probe

    probes = [make_probe("p2", "optional", "WARN", "reported", reason="note", blockers=None)]
    record, blockers, _ = build_check("AX", "t", probes)
    assert record["status"] == "PASS" and record["severity"] == "warning" and not blockers


def test_optional_a9_retrospective_windows_emit_a_hold_blocker_and_aggregate(tmp_path):
    case = standard_case(tmp_path / "c")
    case.manifest["stress_windows"] = [
        {"id": "w1", "label": "w", "start": "2024-03-01", "end": "2024-03-29"}
    ]
    del case.manifest["claim"]["provenance"]["stress_windows"]
    report, _ = _report(case, tmp_path)
    a9 = next(c for c in report["checks"] if c["id"] == "A9")
    assert a9["status"] == "WARN"
    codes = blocker_codes(report)
    assert "stress_windows_retrospective" in codes or "single_crisis_dependence" in codes


# ---------------------------------------------------------------------------
# Second review
# ---------------------------------------------------------------------------


def _sessions_case(tmp_path, start, end, cal_end=None, scope_end=None):
    claim = {"period": {"start": start.isoformat(), "end": end.isoformat()}}
    case = standard_case(tmp_path / "c", claim)
    last = cal_end or end
    days = [d for d in weekdays(date(start.year, 1, 1), last) if d >= start]
    text = "date\n" + "\n".join(d.isoformat() for d in days) + "\n"
    scope = {"run_id": fb.RUN_ID}
    if scope_end:
        scope["period"] = {"start": start.isoformat(), "end": scope_end.isoformat()}
    case.add_file("art-cal", "calendar_csv", "cal.csv", text, scope=scope)
    case.manifest["calendar"] = {"kind": "sessions_artifact", "artifact_id": "art-cal"}
    for sid, seed in (("strategy", 3), ("benchmark", 4)):
        case.add_series(sid, sid, days, fb.nav_path(days, seed))
    return case


@pytest.mark.parametrize(
    "start,end", [(date(2022, 1, 3), date(2022, 12, 31)), (date(2023, 1, 2), date(2023, 12, 31))]
)
def test_weekend_year_end_claim_passes_coverage_with_complete_calendar(tmp_path, start, end):
    report, _ = _report(_sessions_case(tmp_path, start, end), tmp_path)
    cov = [p for p in report["series_validation"][0]["probes"] if p["id"] == "coverage"][0]
    assert cov["status"] == "PASS"
    assert report["achieved_mode"] == "standard_audit"


def test_calendar_ending_three_weeks_early_still_fails(tmp_path):
    case = _sessions_case(tmp_path, date(2023, 1, 2), date(2023, 12, 31), cal_end=date(2023, 12, 8))
    report, _ = _report(case, tmp_path)
    cov = [p for p in report["series_validation"][0]["probes"] if p["id"] == "coverage"][0]
    assert cov["status"] == "FAIL"


def test_calendar_scope_period_ending_before_claim_end_fails(tmp_path):
    case = _sessions_case(
        tmp_path, date(2023, 1, 2), date(2023, 12, 31), scope_end=date(2023, 12, 27)
    )
    report, _ = _report(case, tmp_path)
    # the scope.period check quarantines the calendar artifact before coverage is judged
    assert "artifact_quarantined:scope_mismatch" in blocker_codes(report)
    assert report["achieved_mode"] == "quick_review"


def test_coverage_criterion_echoes_the_seven_day_rule():
    assert sres.CALENDAR_END_SLACK_DAYS == 7


def test_two_account_like_series_ids_stay_distinguishable():
    import auditor_redact as red

    clean, _ = red.redact_report(
        {"series": "acct-111111111111", "pair": ["acct-111111111111", "acct-222222222222"]}
    )
    assert clean["series"] != clean["pair"][1]
    assert clean["series"] == clean["pair"][0]
    assert "111111111111" not in json.dumps(clean)


def test_series_ids_with_digit_runs_get_suffixes_in_the_report(tmp_path):
    case = standard_case(tmp_path / "c")
    dates = weekdays()
    case.add_series("acct-111111111111", "control", dates, fb.nav_path(dates, 5))
    case.add_series("acct-222222222222", "control", dates, fb.nav_path(dates, 6))
    _, out = _report(case, tmp_path)
    text = _all_text(out)
    assert "111111111111" not in text and "222222222222" not in text
    ids = {
        e["series"]
        for e in json.loads((out / "audit.json").read_text())["series_validation"]
        if "series" in e
    }
    assert len(ids) == 4


def test_tolerance_is_capped_at_materiality_so_material_deviation_fails(tmp_path):
    case = standard_case(tmp_path / "c", {"tolerances": {"metric_abs": 0.2}})
    case.manifest["claim"]["provenance"]["tolerances"] = {"fixed_before_testing": True}
    first, _ = _report(case, tmp_path)
    cum = first["series_validation"][0]["metrics"]["total_return"]
    case.manifest["claim"]["reported_metrics"] = [
        {
            "metric": "total_return",
            "value": round(cum + 0.10, 4),
            "decimals": 4,
            "source_artifact": "art-strategy",
            "convention": {"basis": "nav_end_over_anchor", "period": "claim_period"},
        }
    ]
    report, _ = _report(case, tmp_path / "r2")
    probe = probe_of(report, "A1", "reported_vs_recomputed")
    assert probe["status"] == "FAIL"
    assert "reproduction_contradiction" in blocker_codes(report)
    assert "capped at the materiality" in probe["criterion"]


def test_compare_caps_tolerance_at_materiality():
    import auditor_compare as cmp

    tol = dict(__import__("auditor_manifest").TOLERANCE_DEFAULTS, metric_abs=0.5)
    t, material, _ = cmp.tolerances("total_return", 0.1, 4, tol)
    assert t == material == tol["material_abs_pct"]


def test_path_invalid_artifact_shows_fixed_placeholder(tmp_path):
    case = standard_case(tmp_path / "c")
    case.manifest["artifacts"][0]["path"] = "/Users/alice/private/data.csv"
    report, _ = _report(case, tmp_path)
    art = next(a for a in report["artifacts"] if a["id"] == "art-strategy")
    assert art["path"] == "[invalid path]"
