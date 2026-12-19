"""Holdings-based overlap and concentration tests.

Acceptance mapping (issue checkbox 2, PR 1):

| Checkbox item | Test |
|---|---|
| 60/40 vs 20/80 in the same two instruments give 60% overlap | test_overlap_60_40_vs_20_80_is_60pct |
| missing holdings yield unknown | test_missing_snapshot_overlap_unknown |
| snapshots after the decision time are not used | test_after_decision_snapshot_excluded |
| stale or partial coverage is reported | test_stale_and_partial_coverage_flagged |
| returns-based and holdings-based evidence stay separate | test_returns_and_holdings_sections_separate |
"""

from __future__ import annotations

from datetime import date

import pytest
import spa_holdings as H
import spa_manifest as M
import spa_report as R
from spa_fixtures import make_workspace, sha256_file, synthetic_returns

ANCHOR = date(2024, 1, 2)


def snap(text):
    return H.parse_snapshot(text.encode("utf-8"))


def entry(strategy_id, as_of, text):
    return {"strategy_id": strategy_id, "as_of": as_of, "parsed": snap(text), "path": "x.csv"}


CSV_6040 = "instrument_id,weight\nAAA,0.6\nBBB,0.4\n"
CSV_2080 = "instrument_id,weight\nAAA,0.2\nBBB,0.8\n"


def test_overlap_60_40_vs_20_80_is_60pct():
    a, b = snap(CSV_6040), snap(CSV_2080)
    assert H.overlap(a["weights"], b["weights"]) == pytest.approx(0.6, abs=1e-12)


def test_overlap_excludes_cash_line():
    a = snap("instrument_id,weight\nAAA,0.5\nCASH,0.5\n")
    b = snap("instrument_id,weight\nAAA,0.5\nCASH,0.5\n")
    assert H.overlap(a["weights"], b["weights"]) == pytest.approx(0.5)


def test_parse_snapshot_problems():
    assert snap("instrument_id,weight\nAAA,-0.1\n")["problems"] == ["shorts_not_supported"]
    assert snap("instrument_id,weight\nAAA,0.8\nBBB,0.8\n")["problems"] == ["leverage_in_holdings"]
    assert "invalid_instrument_id" in snap("instrument_id,weight\nbad id!,0.1\n")["problems"]
    assert snap("name,weight\nAAA,0.1\n")["problems"] == ["schema_invalid"]
    good = snap("instrument_id,weight,sector\nAAA,0.3,Tech\nBBB,0.2,\n")
    assert good["problems"] == [] and good["sectors"]["AAA"] == "Tech"


def test_missing_snapshot_overlap_unknown():
    selected = H.select_snapshots(
        [entry("a", date(2023, 12, 29), CSV_6040)], ["a", "b"], ANCHOR, 31, 0.98
    )
    matrix = H.overlap_matrix(selected, ["a", "b"])
    assert matrix["a"]["b"] == "unknown" and matrix["b"]["a"] == "unknown"
    assert matrix["a"]["a"] == pytest.approx(1.0)
    assert selected["b"]["status"] == "missing"


def test_shorts_snapshot_makes_overlap_unknown_for_that_strategy_only():
    entries = [
        entry("a", date(2023, 12, 29), CSV_6040),
        entry("b", date(2023, 12, 29), "instrument_id,weight\nAAA,-0.2\nBBB,0.4\n"),
        entry("c", date(2023, 12, 29), CSV_2080),
    ]
    selected = H.select_snapshots(entries, ["a", "b", "c"], ANCHOR, 31, 0.98)
    matrix = H.overlap_matrix(selected, ["a", "b", "c"])
    assert matrix["a"]["b"] == "unknown"
    assert matrix["a"]["c"] == pytest.approx(0.6)


def test_after_decision_snapshot_excluded():
    entries = [
        entry("a", date(2023, 12, 29), CSV_6040),
        entry("a", date(2024, 1, 10), CSV_2080),
    ]
    selected = H.select_snapshots(entries, ["a"], ANCHOR, 31, 0.98)
    assert selected["a"]["as_of"] == "2023-12-29"
    assert selected["a"]["excluded_after_decision_time"] == ["2024-01-10"]


def test_stale_and_partial_coverage_flagged():
    entries = [
        entry("a", date(2023, 10, 2), CSV_6040),
        entry("b", date(2023, 12, 29), "instrument_id,weight\nAAA,0.5\n"),
    ]
    selected = H.select_snapshots(entries, ["a", "b"], ANCHOR, 31, 0.98)
    assert selected["a"]["stale"] is True and selected["a"]["age_days"] == 92
    assert selected["b"]["partial"] is True and selected["b"]["coverage"] == pytest.approx(0.5)
    assert selected["a"]["partial"] is False


def test_concentration_aggregates_and_lower_bound():
    entries = [
        entry("a", date(2023, 12, 29), "instrument_id,weight,sector\nAAA,0.6,Tech\nBBB,0.4,Util\n"),
        entry("b", date(2023, 12, 29), "instrument_id,weight,sector\nAAA,0.2,Tech\nCCC,0.8,Fin\n"),
    ]
    selected = H.select_snapshots(entries, ["a", "b", "c"], ANCHOR, 31, 0.98)
    full = H.concentration({"a": 0.5, "b": 0.5, "c": 0.0}, selected, {}, cash_ids=set())
    assert full["lower_bound"] is False
    assert full["top1_weight"] == pytest.approx(0.4)  # AAA: 0.5*0.6 + 0.5*0.2 = 0.4
    assert full["hhi"] == pytest.approx(0.4**2 + 0.2**2 + 0.4**2)
    assert full["sectors"]["Tech"] == pytest.approx(0.4)
    partial = H.concentration({"a": 0.5, "b": 0.3, "c": 0.2}, selected, {}, cash_ids=set())
    assert partial["lower_bound"] is True
    cash_ok = H.concentration({"a": 0.5, "b": 0.3, "c": 0.2}, selected, {}, cash_ids={"c"})
    assert cash_ok["lower_bound"] is False
    assert cash_ok["cash_weight"] == pytest.approx(0.2)


def test_hashed_instrument_labels():
    label = H.instrument_label("AAA")
    assert label.startswith("inst-") and len(label) == 13 and "AAA" not in label


def holdings_workspace(tmp_path, with_second=True):
    n = 40
    ws = make_workspace(
        tmp_path,
        {"a": synthetic_returns(1, n, 0.0005, 0.01), "b": synthetic_returns(2, n, 0.0002, 0.005)},
        {"a": 0.5, "b": 0.5},
    )
    (tmp_path / "holdings").mkdir()
    entries = []
    for sid, text in (("a", CSV_6040), ("b", CSV_2080)):
        if sid == "b" and not with_second:
            continue
        p = tmp_path / "holdings" / (sid + ".csv")
        p.write_text(text, encoding="utf-8")
        entries.append(
            {
                "strategy_id": sid,
                "as_of": "2023-12-29",
                "path": f"holdings/{sid}.csv",
                "sha256": sha256_file(p),
            }
        )
    ws.manifest["holdings"] = entries
    ws.save()
    return ws


def test_returns_and_holdings_sections_separate(tmp_path):
    model, errors = M.load(str(holdings_workspace(tmp_path).path))
    assert errors == []
    report = R.build_analysis(model).report
    red = report["redundancy"]
    assert set(red) == {"returns", "holdings"}
    assert "correlation" in red["returns"]["pairs"][0]
    assert "overlap" not in red["returns"]["pairs"][0]
    assert red["holdings"]["overlap_matrix"]["a"]["b"] == pytest.approx(0.6)
    assert "correlation" not in str(red["holdings"])
    text = str(report)
    assert "AAA" not in text and "BBB" not in text  # raw instrument ids never reach the report


def test_report_unknown_without_holdings(tmp_path):
    model, errors = M.load(str(holdings_workspace(tmp_path, with_second=False).path))
    assert errors == []
    report = R.build_analysis(model).report
    assert report["redundancy"]["holdings"]["overlap_matrix"]["a"]["b"] == "unknown"


@pytest.mark.parametrize(
    "second", ["instrument_id,weight\nAAA,1\n", "instrument_id,weight,sector\nAAA,1, \n"]
)
def test_missing_sector_preserves_complete_name_evidence(tmp_path, second):
    ws = holdings_workspace(tmp_path)
    for item, text in zip(
        ws.manifest["holdings"], ["instrument_id,weight,sector\nAAA,1,Tech\n", second]
    ):
        path = tmp_path / item["path"]
        path.write_text(text, encoding="utf-8")
        item["sha256"] = sha256_file(path)
    ws.save()
    model, errors = M.load(str(ws.path))
    assert errors == []
    analysis = R.build_analysis(model)
    report = analysis.report
    assert report["redundancy"]["holdings"]["overlap_matrix"]["a"]["b"] == 1.0
    conc = report["scenarios"][0]["holdings_concentration"]
    assert conc["top1_weight"] == conc["hhi"] == 1.0
    assert conc["lower_bound"] is False
    assert conc["sectors"] == {"Tech": 0.5}
    assert conc["sector_lower_bound"] is True
    assert conc["unclassified_sector_weight"] == 0.5
    assert b"sector totals are lower bounds" in analysis.files["analysis.md"]
    assert b"AAA" not in analysis.files["analysis.json"]


def test_cash_and_zero_weight_holdings_do_not_need_sector_labels():
    entries = [
        entry("a", ANCHOR, "instrument_id,weight,sector\nAAA,0.6,Tech\nBBB,0,\nCASH,0.4,\n"),
        entry("b", ANCHOR, CSV_6040),
    ]
    selected = H.select_snapshots(entries, ["a", "b"], ANCHOR, 31, 0.98)
    conc = H.concentration({"a": 0.8, "b": 0.0, "cash": 0.2}, selected, {}, {"cash"})
    assert conc["cash_weight"] == pytest.approx(0.52)
    assert conc["sector_lower_bound"] is False
    assert conc["unclassified_sector_weight"] == 0.0


@pytest.mark.parametrize("weight, incomplete", [(1.0, False), (0.8, True)])
def test_sector_only_data_has_independent_coverage(weight, incomplete):
    conc = H.concentration({"a": 1.0}, {}, {"a": {"Tech": weight}}, set())
    assert conc["lower_bound"] is True
    assert conc["sector_lower_bound"] is incomplete
    assert conc["unclassified_sector_weight"] == 0.0
    assert conc["sectors"] == {"Tech": weight}
