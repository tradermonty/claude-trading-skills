"""Offline tests for scripts/market_regime_observations.py (#1255).

All reports are fictional and built in this file.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import market_regime_observations as mro


def at(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


QUALITY = {"available_count": 5, "total_components": 5}


def provenance(as_of="2026-12-18", retrieved="2026-12-18T22:00:00Z", run_id="run-a"):
    return {
        "schema_version": "1.0",
        "provider": "fictional-csv",
        "endpoint": "https://example.invalid/breadth.csv",
        "retrieved_at": retrieved,
        "as_of": as_of,
        "timezone": "America/New_York",
        "adjusted": False,
        "point_in_time": False,
        "survivorship_free": False,
        "corporate_actions_handled": False,
        "run_id": run_id,
    }


def coverage(evaluated=12, size=12):
    missing = size - evaluated
    return {
        "schema_version": "1.0",
        "universe_size": size,
        "evaluated": evaluated,
        "not_evaluated": missing,
        "not_evaluated_reasons": {"missing_rows": missing} if missing else {},
        "verdict": "complete" if missing == 0 else "partial",
    }


def breadth_report(ma8=0.61, score=72, **prov):
    return {
        "data_provenance": provenance(**prov),
        "composite": {"composite_score": score, "data_quality": QUALITY},
        "components": {
            "breadth_level_trend": {
                "data_available": True,
                "current_8ma": ma8,
                "current_200ma": 0.55,
            },
            "ma_crossover": {"data_available": True, "gap": round(ma8 - 0.55, 4)},
        },
        "evaluation_coverage": coverage(),
    }


def uptrend_report(ratio=0.31, **prov):
    return {
        "data_provenance": provenance(**prov),
        "composite": {"composite_score": 48.5, "data_quality": QUALITY},
        "components": {
            "market_breadth": {"data_available": True, "ratio": ratio, "ma_10": 0.29},
            "sector_participation": {"data_available": True, "spread": 0.22, "uptrend_count": 6},
        },
        "evaluation_coverage": coverage(),
    }


def write(path: Path, payload: dict) -> str:
    path.write_text(json.dumps(payload), encoding="utf-8")
    return str(path)


def run(argv, now="2026-12-18T23:00:00Z", capsys=None):
    code = mro.main(argv, now=at(now))
    out = capsys.readouterr().out if capsys else ""
    return code, (json.loads(out) if out.strip() else None)


def ask(store, as_of, capsys, *extra):
    capsys.readouterr()
    code, out = run(["query", "--store", str(store), "--as-of", as_of, *extra], capsys=capsys)
    assert code == 0
    return {(o["source_skill"], o["metric_id"]): o for o in out["observations"]}


def test_export_records_values_units_and_availability(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    b = write(tmp_path / "b.json", breadth_report())
    u = write(tmp_path / "u.json", uptrend_report())
    code, out = run(
        ["export", "--store", str(store), "--breadth", b, "--uptrend", u], capsys=capsys
    )
    assert code == 0 and out["added_records"] == 9
    got = ask(store, "2026-12-18T23:00:00Z", capsys)
    ma8 = got[("market-breadth-analyzer", "breadth.index_8ma")]
    assert ma8["value"] == 0.61 and ma8["unit"] == "fraction_0_1"
    assert ma8["metric_kind"] == "raw_ratio"
    assert ma8["source_session"] == "2026-12-18"
    assert ma8["provider_published_at"] is None
    assert ma8["retrieved_at"] == "2026-12-18T22:00:00Z"
    assert ma8["available_at"] == "2026-12-18T23:00:00Z"
    assert ma8["report_available_basis"] == "recorded_at"
    assert ma8["run_id"] == "run-a" and ma8["flags"] == []
    assert ma8["revision_id"] == f"sha256:{ma8['source_report_sha256']}"
    score = got[("uptrend-analyzer", "uptrend.composite_score")]
    assert score["metric_kind"] == "composite_score" and score["unit"] == "score_0_100"
    assert got[("uptrend-analyzer", "uptrend.sectors_in_uptrend")]["unit"] == "sectors"


def test_late_release_is_invisible_before_it_was_available(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    # Session 12-18 was only retrieved on the morning of 12-19.
    b = write(tmp_path / "b.json", breadth_report(retrieved="2026-12-19T13:00:00Z"))
    assert (
        run(["export", "--store", str(store), "--breadth", b], now="2026-12-19T13:05:00Z")[0] == 0
    )
    assert ask(store, "2026-12-19T12:59:59Z", capsys) == {}
    assert ask(store, "2026-12-19T13:04:59Z", capsys) == {}
    got = ask(store, "2026-12-19T13:05:00Z", capsys)
    assert got[("market-breadth-analyzer", "breadth.index_8ma")]["source_session"] == "2026-12-18"


def test_asserted_availability_cannot_precede_retrieval_or_be_future(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    b = write(tmp_path / "b.json", breadth_report())
    base = ["export", "--store", str(store), "--breadth", b, "--report-available-at"]
    assert run([*base, "2026-12-18T21:00:00Z"], capsys=capsys)[0] == 1
    assert run([*base, "2026-12-19T00:00:00Z"], capsys=capsys)[0] == 1
    assert run([*base, "2026-12-18"], capsys=capsys)[0] == 1
    assert run([*base, "2026-12-18T22:30:00Z"], capsys=capsys)[0] == 0
    got = ask(store, "2026-12-18T22:30:00Z", capsys)
    rec = got[("market-breadth-analyzer", "breadth.index_8ma")]
    assert rec["report_available_basis"] == "operator_asserted"
    assert rec["recorded_at"] == "2026-12-18T23:00:00Z"


def test_generation_time_cannot_follow_asserted_availability(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    report = breadth_report()
    report["metadata"] = {"generated_at": "2026-12-19T14:00:00Z"}
    b = write(tmp_path / "b.json", report)
    argv = [
        "export",
        "--store",
        str(store),
        "--breadth",
        b,
        "--report-available-at",
        "2026-12-18T23:00:00Z",
    ]
    assert run(argv, capsys=capsys)[0] == 1
    assert not store.exists()


@pytest.mark.parametrize(
    ("path", "field"),
    [
        (("components", "breadth_level_trend"), "date"),
        (("metadata", "data_freshness"), "latest_date"),
    ],
)
def test_breadth_session_fields_must_match_provenance(
    tmp_path, capsys, path, field
):
    store = tmp_path / "obs.jsonl"
    report = breadth_report()
    target = report
    for key in path:
        target = target.setdefault(key, {})
    target[field] = "2026-12-19"
    b = write(tmp_path / "b.json", report)
    argv = ["export", "--store", str(store), "--breadth", b]
    assert run(argv, capsys=capsys)[0] == 1
    assert not store.exists()


def test_uptrend_session_fields_must_match_provenance(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    report = uptrend_report()
    report["components"]["market_breadth"]["date"] = "2026-12-19"
    report["metadata"] = {"latest_data_date": "2026-12-18"}
    u = write(tmp_path / "u.json", report)
    argv = ["export", "--store", str(store), "--uptrend", u]
    assert run(argv, capsys=capsys)[0] == 1
    assert not store.exists()


def test_later_revision_keeps_earlier_value_for_earlier_queries(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    first = write(tmp_path / "b1.json", breadth_report(ma8=0.61))
    run(["export", "--store", str(store), "--breadth", first], now="2026-12-18T23:00:00Z")
    revised = write(
        tmp_path / "b2.json",
        breadth_report(ma8=0.58, retrieved="2026-12-19T11:00:00Z", run_id="run-b"),
    )
    run(["export", "--store", str(store), "--breadth", revised], now="2026-12-19T11:10:00Z")
    capsys.readouterr()
    before = ask(store, "2026-12-19T11:09:59Z", capsys)
    assert before[("market-breadth-analyzer", "breadth.index_8ma")]["value"] == 0.61
    after = ask(store, "2026-12-19T12:00:00Z", capsys)
    rec = after[("market-breadth-analyzer", "breadth.index_8ma")]
    assert rec["value"] == 0.58 and rec["revisions_visible"] == 2
    assert rec["conflicting_values"] is True
    assert len(rec["superseded_revision_ids"]) == 1
    lines = store.read_text().splitlines()
    assert len(lines) == 8  # both revisions are preserved


def test_missing_provenance_is_flagged_not_dated(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    report = breadth_report()
    del report["data_provenance"]
    b = write(tmp_path / "b.json", report)
    assert run(["export", "--store", str(store), "--breadth", b], capsys=capsys)[0] == 0
    rec = ask(store, "2026-12-18T23:00:00Z", capsys)[
        ("market-breadth-analyzer", "breadth.index_8ma")
    ]
    assert rec["source_session"] is None and rec["retrieved_at"] is None
    assert rec["available_at"] == "2026-12-18T23:00:00Z"
    assert "unverified_input" in rec["flags"] and "mixed_run" in rec["flags"]


def test_stable_reexport_deduplicates_identical_inputs(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    b = write(tmp_path / "b.json", breadth_report())
    run(["export", "--store", str(store), "--breadth", b], capsys=capsys)
    before = store.read_bytes()
    code, out = run(
        ["export", "--store", str(store), "--breadth", b], now="2026-12-20T00:00:00Z", capsys=capsys
    )
    assert code == 0 and out["added_records"] == 0
    assert out["duplicate_reports_skipped"] == ["market-breadth-analyzer"]
    assert store.read_bytes() == before


def test_missing_values_stay_missing(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    report = uptrend_report()
    report["components"]["sector_participation"] = {"data_available": False}
    report["components"]["market_breadth"]["ma_10"] = None
    del report["composite"]
    u = write(tmp_path / "u.json", report)
    run(["export", "--store", str(store), "--uptrend", u], capsys=capsys)
    got = ask(store, "2026-12-18T23:00:00Z", capsys)
    assert (
        got[("uptrend-analyzer", "uptrend.sector_spread")]["missing_reason"]
        == "component_unavailable"
    )
    assert got[("uptrend-analyzer", "uptrend.ratio_ma10")]["missing_reason"] == "not_numeric"
    assert (
        got[("uptrend-analyzer", "uptrend.composite_score")]["missing_reason"] == "absent_in_report"
    )
    for rec in got.values():
        assert (rec["value"] is None) == (rec["missing_reason"] is not None)


def test_stale_mixed_and_partial_inputs_are_flagged(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    stale = breadth_report(as_of="2026-12-10")
    stale["evaluation_coverage"] = coverage(evaluated=10)
    b = write(tmp_path / "b.json", stale)
    u = write(tmp_path / "u.json", uptrend_report(run_id="run-other"))
    run(["export", "--store", str(store), "--breadth", b, "--uptrend", u], capsys=capsys)
    got = ask(store, "2026-12-18T23:00:00Z", capsys)
    brec = got[("market-breadth-analyzer", "breadth.index_8ma")]
    assert {"stale_session", "incomplete_coverage", "mixed_run"} <= set(brec["flags"])
    assert brec["coverage"]["verdict"] == "partial"
    assert "mixed_run" in got[("uptrend-analyzer", "uptrend.ratio")]["flags"]


def test_missing_coverage_block_is_flagged(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    report = breadth_report()
    del report["evaluation_coverage"]
    run(
        ["export", "--store", str(store), "--breadth", write(tmp_path / "b.json", report)],
        capsys=capsys,
    )
    rec = ask(store, "2026-12-18T23:00:00Z", capsys)[("market-breadth-analyzer", "breadth.ma_gap")]
    assert rec["coverage"] == {"verdict": "missing"} and "incomplete_coverage" in rec["flags"]


def test_session_after_retrieval_is_unverified(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    b = write(tmp_path / "b.json", breadth_report(as_of="2026-12-19"))
    run(["export", "--store", str(store), "--breadth", b], capsys=capsys)
    rec = ask(store, "2026-12-18T23:00:00Z", capsys)[
        ("market-breadth-analyzer", "breadth.index_8ma")
    ]
    assert "unverified_input" in rec["flags"]


def test_query_session_filter_and_naive_cutoff(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    run(
        ["export", "--store", str(store), "--breadth", write(tmp_path / "b.json", breadth_report())]
    )
    capsys.readouterr()
    assert ask(store, "2026-12-18T23:00:00Z", capsys, "--session", "2026-12-17") == {}
    assert len(ask(store, "2026-12-18T23:00:00Z", capsys, "--session", "2026-12-18")) == 4
    assert (
        run(["query", "--store", str(store), "--as-of", "2026-12-18T23:00:00"], capsys=capsys)[0]
        == 1
    )
    assert run(["query", "--store", str(store), "--as-of", "2026-12-18"], capsys=capsys)[0] == 1


@pytest.mark.parametrize(
    "line",
    [
        "not json",
        '{"schema_version": "other"}',
        '{"schema_version": "market-regime-observations/v1", "available_at": "2026-12-18T23:00:00Z"}',
    ],
)
def test_malformed_store_exits_2(tmp_path, capsys, line):
    store = tmp_path / "obs.jsonl"
    store.write_text(line + "\n")
    assert (
        run(["query", "--store", str(store), "--as-of", "2026-12-19T00:00:00Z"], capsys=capsys)[0]
        == 2
    )
    b = write(tmp_path / "b.json", breadth_report())
    assert run(["export", "--store", str(store), "--breadth", b], capsys=capsys)[0] == 2
    assert store.read_text() == line + "\n"


def test_export_requires_a_readable_json_report(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    assert run(["export", "--store", str(store)], capsys=capsys)[0] == 1
    assert (
        run(
            ["export", "--store", str(store), "--breadth", str(tmp_path / "nope.json")],
            capsys=capsys,
        )[0]
        == 1
    )
    bad = tmp_path / "bad.json"
    bad.write_text("[1, 2]")
    assert run(["export", "--store", str(store), "--breadth", str(bad)], capsys=capsys)[0] == 1
    assert not store.exists()


def test_nan_value_is_missing_and_store_stays_strict_json(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    b = tmp_path / "b.json"
    b.write_text(json.dumps(breadth_report()).replace("0.61", "NaN"))
    run(["export", "--store", str(store), "--breadth", str(b)], capsys=capsys)
    assert "NaN" not in store.read_text()
    rec = ask(store, "2026-12-18T23:00:00Z", capsys)[
        ("market-breadth-analyzer", "breadth.index_8ma")
    ]
    assert rec["value"] is None and rec["missing_reason"] == "not_numeric"


def test_real_analyzer_output_shapes_are_read(tmp_path, capsys):
    """Key paths match the calculators that build the reports."""
    root = Path(__file__).resolve().parents[2]
    sources = {
        "breadth.index_8ma": "skills/market-breadth-analyzer/scripts/calculators/trend_level_calculator.py",
        "breadth.ma_gap": "skills/market-breadth-analyzer/scripts/calculators/ma_crossover_calculator.py",
        "uptrend.ratio_ma10": "skills/uptrend-analyzer/scripts/calculators/market_breadth_calculator.py",
        "uptrend.sectors_in_uptrend": "skills/uptrend-analyzer/scripts/calculators/sector_participation_calculator.py",
    }
    for metric_id, rel in sources.items():
        skill = "market-breadth-analyzer" if metric_id.startswith("breadth") else "uptrend-analyzer"
        key = mro.METRICS[skill][metric_id][0][-1]
        assert f'"{key}":' in (root / rel).read_text(encoding="utf-8"), (metric_id, rel)


# --- Regression tests for the independent review of #1255 ---


def test_asserted_time_never_precedes_retrieval_when_other_provenance_is_bad(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    report = breadth_report(retrieved="2026-12-19T13:00:00Z")
    del report["data_provenance"]["adjusted"]
    b = write(tmp_path / "b.json", report)
    base = ["export", "--store", str(store), "--breadth", b, "--report-available-at"]
    assert run([*base, "2026-12-01T00:00:00Z"], now="2026-12-20T00:00:00Z", capsys=capsys)[0] == 1
    no_prov = breadth_report()
    del no_prov["data_provenance"]
    nb = write(tmp_path / "nb.json", no_prov)
    argv = ["export", "--store", str(store), "--breadth", nb, "--report-available-at"]
    assert run([*argv, "2026-12-01T00:00:00Z"], capsys=capsys)[0] == 1
    assert not store.exists()


def test_unverified_reports_of_different_sessions_do_not_merge(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    for name, as_of, ma8 in (("a", "2026-12-10", 0.40), ("b", "2026-12-18", 0.70)):
        report = breadth_report(ma8=ma8, as_of=as_of)
        del report["data_provenance"]["adjusted"]
        run(
            ["export", "--store", str(store), "--breadth", write(tmp_path / f"{name}.json", report)]
        )
    capsys.readouterr()
    code, out = run(
        ["query", "--store", str(store), "--as-of", "2026-12-19T00:00:00Z"], capsys=capsys
    )
    ma8 = [o for o in out["observations"] if o["metric_id"] == "breadth.index_8ma"]
    assert sorted((o["source_session"], o["value"]) for o in ma8) == [
        ("2026-12-10", 0.4),
        ("2026-12-18", 0.7),
    ]
    assert all(o["revisions_visible"] == 1 and "unverified_input" in o["flags"] for o in ma8)


def test_unreadable_session_records_stay_separate(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    for name, ma8 in (("a", 0.40), ("b", 0.70)):
        report = breadth_report(ma8=ma8)
        del report["data_provenance"]
        run(
            ["export", "--store", str(store), "--breadth", write(tmp_path / f"{name}.json", report)]
        )
    capsys.readouterr()
    code, out = run(
        ["query", "--store", str(store), "--as-of", "2026-12-19T00:00:00Z"], capsys=capsys
    )
    ma8 = [o for o in out["observations"] if o["metric_id"] == "breadth.index_8ma"]
    assert len(ma8) == 2 and all(o["source_session"] is None for o in ma8)


def test_backfilled_older_retrieval_does_not_override_newer(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    newer = write(tmp_path / "n.json", breadth_report(ma8=0.58, retrieved="2026-12-19T11:00:00Z"))
    run(["export", "--store", str(store), "--breadth", newer], now="2026-12-19T12:00:00Z")
    older = write(tmp_path / "o.json", breadth_report(ma8=0.61))
    run(["export", "--store", str(store), "--breadth", older], now="2026-12-20T12:00:00Z")
    rec = ask(store, "2026-12-21T00:00:00Z", capsys)[
        ("market-breadth-analyzer", "breadth.index_8ma")
    ]
    assert rec["value"] == 0.58 and rec["revisions_visible"] == 2


def test_query_flags_runs_mixed_across_exports(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    run(
        ["export", "--store", str(store), "--breadth", write(tmp_path / "b.json", breadth_report())]
    )
    u = write(tmp_path / "u.json", uptrend_report(run_id="run-z"))
    run(["export", "--store", str(store), "--uptrend", u])
    got = ask(store, "2026-12-18T23:00:00Z", capsys)
    assert "mixed_run" in got[("market-breadth-analyzer", "breadth.index_8ma")]["flags"]
    assert "mixed_run" in got[("uptrend-analyzer", "uptrend.ratio")]["flags"]


def test_same_run_across_exports_is_not_mixed(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    run(
        ["export", "--store", str(store), "--breadth", write(tmp_path / "b.json", breadth_report())]
    )
    run(
        ["export", "--store", str(store), "--uptrend", write(tmp_path / "u.json", uptrend_report())]
    )
    got = ask(store, "2026-12-18T23:00:00Z", capsys)
    assert all("mixed_run" not in rec["flags"] for rec in got.values())


def test_composite_from_neutral_defaults_is_flagged_or_missing(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    partial = uptrend_report()
    partial["composite"]["data_quality"] = {"available_count": 3, "total_components": 5}
    run(["export", "--store", str(store), "--uptrend", write(tmp_path / "u.json", partial)])
    none = breadth_report(score=50.0)
    none["composite"]["data_quality"] = {"available_count": 0, "total_components": 6}
    run(["export", "--store", str(store), "--breadth", write(tmp_path / "b.json", none)])
    got = ask(store, "2026-12-18T23:00:00Z", capsys)
    up = got[("uptrend-analyzer", "uptrend.composite_score")]
    assert up["value"] == 48.5 and "composite_partial" in up["flags"]
    assert "composite_partial" not in got[("uptrend-analyzer", "uptrend.ratio")]["flags"]
    br = got[("market-breadth-analyzer", "breadth.composite_score")]
    assert br["value"] is None and br["missing_reason"] == "no_components_available"


def test_composite_without_quality_block_is_flagged(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    report = breadth_report()
    report["composite"] = {"composite_score": 70}
    run(["export", "--store", str(store), "--breadth", write(tmp_path / "b.json", report)])
    got = ask(store, "2026-12-18T23:00:00Z", capsys)
    assert (
        "composite_partial" in got[("market-breadth-analyzer", "breadth.composite_score")]["flags"]
    )


def test_complete_composite_has_no_quality_flag(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    run(
        ["export", "--store", str(store), "--breadth", write(tmp_path / "b.json", breadth_report())]
    )
    got = ask(store, "2026-12-18T23:00:00Z", capsys)
    assert got[("market-breadth-analyzer", "breadth.composite_score")]["flags"] == []


def test_staleness_is_measured_at_availability(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    b = write(tmp_path / "b.json", breadth_report())
    run(["export", "--store", str(store), "--breadth", b], now="2027-01-08T00:00:00Z")
    got = ask(store, "2027-01-08T00:00:00Z", capsys)
    assert "stale_session" in got[("market-breadth-analyzer", "breadth.index_8ma")]["flags"]


def test_future_retrieval_is_unverified_and_not_visible_early(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    b = write(tmp_path / "b.json", breadth_report(retrieved="2026-12-25T00:00:00Z"))
    run(["export", "--store", str(store), "--breadth", b], now="2026-12-20T00:00:00Z")
    assert ask(store, "2026-12-24T23:59:59Z", capsys) == {}
    got = ask(store, "2026-12-25T00:00:00Z", capsys)
    assert "unverified_input" in got[("market-breadth-analyzer", "breadth.index_8ma")]["flags"]


def test_known_at_repeats_an_earlier_query(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    b = write(tmp_path / "b.json", breadth_report(retrieved="2026-12-18T21:00:00Z"))
    argv = ["export", "--store", str(store), "--breadth", b]
    run([*argv, "--report-available-at", "2026-12-18T21:30:00Z"], now="2026-12-25T00:00:00Z")
    assert len(ask(store, "2026-12-19T00:00:00Z", capsys)) == 4
    assert ask(store, "2026-12-19T00:00:00Z", capsys, "--known-at", "2026-12-24T00:00:00Z") == {}
    bad = [
        "query",
        "--store",
        str(store),
        "--as-of",
        "2026-12-19T00:00:00Z",
        "--known-at",
        "2026-12-24",
    ]
    assert run(bad, capsys=capsys)[0] == 1


@pytest.mark.parametrize(
    "change",
    [
        {"value": float("nan")},
        {"source_skill": None},
        {"metric_id": "breadth.unknown"},
        {"revision_id": None},
        {"value": True},
        {"recorded_at": "2026-12-18"},
    ],
)
def test_store_lines_with_bad_fields_exit_2(tmp_path, capsys, change):
    store = tmp_path / "obs.jsonl"
    run(
        ["export", "--store", str(store), "--breadth", write(tmp_path / "b.json", breadth_report())]
    )
    first = json.loads(store.read_text().splitlines()[0])
    first.update(change)
    store.write_text(json.dumps(first) + "\n")
    query = ["query", "--store", str(store), "--as-of", "2026-12-19T00:00:00Z"]
    assert run(query, capsys=capsys)[0] == 2


def test_store_permissions_are_preserved_and_lock_is_used(tmp_path):
    store = tmp_path / "obs.jsonl"
    store.write_text("")
    store.chmod(0o644)
    run(
        ["export", "--store", str(store), "--breadth", write(tmp_path / "b.json", breadth_report())]
    )
    assert store.stat().st_mode & 0o777 == 0o644
    assert (tmp_path / "obs.jsonl.lock").exists()


def test_metric_units_include_signed_gap():
    assert mro.METRICS["market-breadth-analyzer"]["breadth.ma_gap"][2] == "fraction_difference"


# --- Regression tests for the second review of #1255 ---


def test_swapped_or_duplicated_report_flags_are_refused(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    b = write(tmp_path / "b.json", breadth_report())
    u = write(tmp_path / "u.json", uptrend_report())
    assert (
        run(["export", "--store", str(store), "--breadth", u, "--uptrend", b], capsys=capsys)[0]
        == 1
    )
    assert (
        run(["export", "--store", str(store), "--breadth", b, "--uptrend", b], capsys=capsys)[0]
        == 1
    )
    assert not store.exists()


@pytest.mark.parametrize("retrieved", ["0001-01-01T00:00:00+05:00", "9999-12-31T23:59:59-05:00"])
def test_extreme_report_timestamps_are_unverified_not_crashes(tmp_path, capsys, retrieved):
    store = tmp_path / "obs.jsonl"
    b = write(tmp_path / "b.json", breadth_report(retrieved=retrieved))
    assert run(["export", "--store", str(store), "--breadth", b], capsys=capsys)[0] == 0
    got = ask(store, "2026-12-18T23:00:00Z", capsys)
    rec = got[("market-breadth-analyzer", "breadth.index_8ma")]
    assert rec["retrieved_at"] is None and "unverified_input" in rec["flags"]


def test_extreme_cutoff_and_huge_value_do_not_crash(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    b = tmp_path / "b.json"
    b.write_text(json.dumps(breadth_report()).replace("0.61", "1" + "0" * 400))
    assert run(["export", "--store", str(store), "--breadth", str(b)], capsys=capsys)[0] == 0
    got = ask(store, "2026-12-18T23:00:00Z", capsys)
    assert got[("market-breadth-analyzer", "breadth.index_8ma")]["missing_reason"] == "not_numeric"
    for cutoff in ("9999-12-31T23:59:59-05:00", "0001-01-01T00:00:00+05:00"):
        argv = ["query", "--store", str(store), "--as-of", cutoff]
        assert run(argv, capsys=capsys)[0] == 1


def test_infinite_store_value_exits_2(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    run(
        ["export", "--store", str(store), "--breadth", write(tmp_path / "b.json", breadth_report())]
    )
    line = store.read_text().splitlines()[0]
    store.write_text(line.replace('"value": 0.61', '"value": 1e400') + "\n")
    argv = ["query", "--store", str(store), "--as-of", "2026-12-19T00:00:00Z"]
    assert run(argv, capsys=capsys)[0] == 2


def test_unwritable_store_directory_exits_2(tmp_path, capsys):
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o500)
    try:
        b = write(tmp_path / "b.json", breadth_report())
        argv = ["export", "--store", str(locked / "obs.jsonl"), "--breadth", b]
        assert run(argv, capsys=capsys)[0] == 2
    finally:
        locked.chmod(0o700)


def test_query_on_missing_store_exits_2(tmp_path, capsys):
    argv = ["query", "--store", str(tmp_path / "typo.jsonl"), "--as-of", "2026-12-19T00:00:00Z"]
    assert run(argv, capsys=capsys)[0] == 2


def test_verified_revision_outranks_unverified(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    good = write(tmp_path / "g.json", breadth_report(ma8=0.6, retrieved="2026-12-18T22:05:00Z"))
    run(["export", "--store", str(store), "--breadth", good], now="2026-12-18T22:10:00Z")
    bad_report = breadth_report(ma8=0.1)
    bad_report["data_provenance"]["retrieved_at"] = "garbage"
    bad = write(tmp_path / "x.json", bad_report)
    run(["export", "--store", str(store), "--breadth", bad], now="2026-12-18T23:00:00Z")
    rec = ask(store, "2026-12-19T00:00:00Z", capsys)[
        ("market-breadth-analyzer", "breadth.index_8ma")
    ]
    assert rec["value"] == 0.6 and rec["conflicting_values"] is True


def test_stale_at_cutoff_is_flagged_in_query(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    run(
        ["export", "--store", str(store), "--breadth", write(tmp_path / "b.json", breadth_report())]
    )
    fresh = ask(store, "2026-12-19T00:00:00Z", capsys)
    assert "stale_at_cutoff" not in fresh[("market-breadth-analyzer", "breadth.index_8ma")]["flags"]
    old = ask(store, "2027-02-01T00:00:00Z", capsys)
    assert "stale_at_cutoff" in old[("market-breadth-analyzer", "breadth.index_8ma")]["flags"]
    loose = ask(store, "2027-02-01T00:00:00Z", capsys, "--max-age-days", "60")
    assert "stale_at_cutoff" not in loose[("market-breadth-analyzer", "breadth.index_8ma")]["flags"]


def test_query_rejects_bad_session_and_negative_age(tmp_path, capsys):
    store = tmp_path / "obs.jsonl"
    run(
        ["export", "--store", str(store), "--breadth", write(tmp_path / "b.json", breadth_report())]
    )
    base = ["query", "--store", str(store), "--as-of", "2026-12-19T00:00:00Z"]
    assert run([*base, "--session", "12/18"], capsys=capsys)[0] == 1
    assert run([*base, "--max-age-days", "-1"], capsys=capsys)[0] == 1


@pytest.mark.parametrize("change", [{"run_id": ["x"]}, {"flags": [1]}, {"source_session": "soon"}])
def test_store_lines_with_bad_types_exit_2(tmp_path, capsys, change):
    store = tmp_path / "obs.jsonl"
    run(
        ["export", "--store", str(store), "--breadth", write(tmp_path / "b.json", breadth_report())]
    )
    first = json.loads(store.read_text().splitlines()[0])
    first.update(change)
    store.write_text(json.dumps(first) + "\n")
    argv = ["query", "--store", str(store), "--as-of", "2026-12-19T00:00:00Z"]
    assert run(argv, capsys=capsys)[0] == 2
