"""Tests for the optional selection-coverage audit (issue #1339).

The reconciliation core is a pure function (lists of dicts in, dict out), so
these cases run without pandas. Two end-to-end checks exercise the real
pipeline recording and the opt-in file/report behaviour.
"""

import json
from datetime import date

import auto_detect_candidates as adc
import pytest
import yaml

AS_OF = date(2026, 2, 20)


def make_audit(events):
    """Build a SelectionAudit and replay (symbol, type, family, score, outcome, rank)."""
    audit = adc.SelectionAudit(AS_OF)
    for symbol, htype, family, score, outcome, rank in events:
        audit.record(
            symbol=symbol,
            hypothesis_type=htype,
            entry_family=family,
            score=score,
            stage="research_merge",
            outcome=outcome,
            limit=10,
            rank=rank,
        )
    return audit


# --- the issue's headline case: 12 tickets, 10 slots, one type only below cut ---


def test_twelve_tickets_ten_slots_one_type_omitted_entirely():
    # 10 sector_x_stock selected (ranks 1-10), 2 calendar_anomaly below the cut.
    events = [
        (f"SXS{i:02d}", "sector_x_stock", None, 90.0 - 2 * i, adc.OUTCOME_SELECTED, i + 1)
        for i in range(10)
    ]
    events += [
        ("CALA", "calendar_anomaly", None, 6.0, adc.OUTCOME_OMITTED, 11),
        ("CALB", "calendar_anomaly", None, 4.0, adc.OUTCOME_OMITTED, 12),
    ]
    coverage = adc.build_coverage_report(make_audit(events), skipped_modules=[], presented_ids=None)

    # Hand-worked totals: 12 considered = 10 selected + 2 omitted.
    assert coverage["totals"] == {
        "considered": 12,
        "selected": 10,
        "omitted_cap": 2,
        "not_scored": 0,
        "deduplicated": 0,
    }
    # The silent drop is now named, and distinguished from true absence.
    assert coverage["zero_representation_types"] == ["calendar_anomaly"]
    assert coverage["by_type"]["calendar_anomaly"] == {
        "considered": 2,
        "selected": 0,
        "omitted_cap": 2,
        "not_scored": 0,
        "deduplicated": 0,
    }
    # Every omitted candidate is recorded with a reason, score and rank.
    omitted = {o["symbol"]: o for o in coverage["omitted"]}
    assert set(omitted) == {"CALA", "CALB"}
    assert omitted["CALA"]["reason"] == "omitted_cap"
    assert omitted["CALA"]["hypothesis_type"] == "calendar_anomaly"
    assert omitted["CALA"]["score"] == 6.0
    assert coverage["reconciliation_ok"] is True


def test_true_absence_differs_from_omission():
    # The same 10 selected, but calendar_anomaly never occurred at all.
    events = [
        (f"SXS{i:02d}", "sector_x_stock", None, 90.0 - 2 * i, adc.OUTCOME_SELECTED, i + 1)
        for i in range(10)
    ]
    coverage = adc.build_coverage_report(make_audit(events), skipped_modules=[], presented_ids=None)
    assert coverage["zero_representation_types"] == []
    assert "calendar_anomaly" not in coverage["by_type"]
    assert coverage["totals"]["considered"] == 10


# --- distinct outcomes: missing score stays null, never measured zero ----------


def test_missing_score_is_null_not_zero_and_json_safe():
    events = [
        ("AAA", "breakout", "pivot_breakout", 50.0, adc.OUTCOME_SELECTED, 1),
        ("BBB", "breakout", "pivot_breakout", None, adc.OUTCOME_NOT_SCORED, None),
    ]
    coverage = adc.build_coverage_report(make_audit(events), skipped_modules=[], presented_ids=None)
    not_scored = [o for o in coverage["omitted"] if o["reason"] == "not_scored"]
    assert len(not_scored) == 1
    assert not_scored[0]["score"] is None  # null, not 0.0
    assert coverage["by_type"]["breakout"]["not_scored"] == 1
    # Serialises with allow_nan=False (as write_outputs does).
    text = json.dumps(coverage, allow_nan=False)
    assert '"score": null' in text


def test_deduplicated_distinct_from_omitted():
    events = [
        ("AAA", "sector_x_stock", None, 80.0, adc.OUTCOME_SELECTED, 1),
        ("AAA", "sector_x_stock", None, 70.0, adc.OUTCOME_DEDUPLICATED, None),
        ("BBB", "sector_x_stock", None, 10.0, adc.OUTCOME_OMITTED, 2),
    ]
    coverage = adc.build_coverage_report(make_audit(events), skipped_modules=[], presented_ids=None)
    counts = coverage["by_type"]["sector_x_stock"]
    assert counts == {
        "considered": 3,
        "selected": 1,
        "omitted_cap": 1,
        "not_scored": 0,
        "deduplicated": 1,
    }
    reasons = {o["symbol"] + ":" + o["reason"] for o in coverage["omitted"]}
    assert "AAA:deduplicated" in reasons and "BBB:omitted_cap" in reasons
    assert coverage["reconciliation_ok"] is True


# --- acceptance checklist edge cases -------------------------------------------


def test_tied_scores_keep_recorded_rank_order():
    # Two tied candidates recorded in a fixed order keep that order; no re-sort by symbol.
    events = [
        ("ZZZ", "sector_x_stock", None, 50.0, adc.OUTCOME_SELECTED, 1),
        ("AAA", "sector_x_stock", None, 50.0, adc.OUTCOME_OMITTED, 2),
    ]
    coverage = adc.build_coverage_report(make_audit(events), skipped_modules=[], presented_ids=None)
    # ZZZ (rank 1) was selected despite sorting after AAA alphabetically.
    assert coverage["by_type"]["sector_x_stock"]["selected"] == 1
    omitted = coverage["omitted"]
    assert len(omitted) == 1 and omitted[0]["symbol"] == "AAA" and omitted[0]["rank"] == 2


def test_repeated_symbol_across_types_counted_separately():
    events = [
        ("NVDA", "breakout", "pivot_breakout", 80.0, adc.OUTCOME_SELECTED, 1),
        ("NVDA", "panic_reversal", "panic_reversal", 5.0, adc.OUTCOME_OMITTED, 2),
    ]
    coverage = adc.build_coverage_report(make_audit(events), skipped_modules=[], presented_ids=None)
    assert coverage["totals"]["considered"] == 2
    ids = {o["candidate_id"] for o in coverage["omitted"]}
    # Distinct ids despite the same symbol (family tag differs).
    assert ids == {adc.compute_candidate_id("NVDA", "panic_reversal", "panic_reversal", AS_OF)}
    assert coverage["by_type"]["breakout"]["selected"] == 1
    assert coverage["by_type"]["panic_reversal"]["omitted_cap"] == 1


def test_zero_slots_omits_everything():
    events = [
        ("AAA", "breakout", "pivot_breakout", 80.0, adc.OUTCOME_OMITTED, 1),
        ("BBB", "sector_x_stock", None, 70.0, adc.OUTCOME_OMITTED, 2),
    ]
    coverage = adc.build_coverage_report(make_audit(events), skipped_modules=[], presented_ids=None)
    assert coverage["totals"]["selected"] == 0
    assert coverage["zero_representation_types"] == ["breakout", "sector_x_stock"]


def test_more_types_than_slots():
    # Three types, two slots: the lowest type is omitted entirely.
    events = [
        ("AAA", "breakout", "pivot_breakout", 90.0, adc.OUTCOME_SELECTED, 1),
        ("BBB", "sector_x_stock", None, 80.0, adc.OUTCOME_SELECTED, 2),
        ("CCC", "calendar_anomaly", None, 10.0, adc.OUTCOME_OMITTED, 3),
    ]
    coverage = adc.build_coverage_report(make_audit(events), skipped_modules=[], presented_ids=None)
    assert coverage["zero_representation_types"] == ["calendar_anomaly"]


def test_modules_not_evaluated_are_distinct_from_zero():
    events = [("AAA", "breakout", "pivot_breakout", 90.0, adc.OUTCOME_SELECTED, 1)]
    coverage = adc.build_coverage_report(
        make_audit(events),
        skipped_modules=["news_reaction(no_input)", "futures_trigger(no_input)"],
        presented_ids=None,
    )
    assert coverage["modules_not_evaluated"] == [
        "news_reaction(no_input)",
        "futures_trigger(no_input)",
    ]
    # Not evaluated is not the same as considered-with-zero.
    assert "news_reaction" not in coverage["by_type"]


# --- downstream presentation ---------------------------------------------------


def test_presentation_unobserved_without_ids():
    events = [("AAA", "breakout", "pivot_breakout", 90.0, adc.OUTCOME_SELECTED, 1)]
    coverage = adc.build_coverage_report(make_audit(events), skipped_modules=[], presented_ids=None)
    adc.record_written_tickets(coverage, coverage["exports"]["expected_ids"])
    assert coverage["presentation"]["observed"] is False
    # Unknown, not "every ticket was missed".
    assert coverage["presentation"]["exported_not_presented"] is None


def test_presentation_confirmed_empty_lists_every_ticket():
    events = [("AAA", "breakout", "pivot_breakout", 90.0, adc.OUTCOME_SELECTED, 1)]
    coverage = adc.build_coverage_report(make_audit(events), skipped_modules=[], presented_ids=[])
    assert coverage["presentation"]["observed"] is True
    assert coverage["presentation"]["exported_not_presented"] == ["edge_auto_vcp_aaa_20260220"]


def test_presentation_observed_with_ids():
    selected_id = adc.compute_candidate_id("AAA", "pivot_breakout", "breakout", AS_OF)
    events = [
        ("AAA", "breakout", "pivot_breakout", 90.0, adc.OUTCOME_SELECTED, 1),
        ("BBB", "breakout", "pivot_breakout", 80.0, adc.OUTCOME_SELECTED, 2),
    ]
    coverage = adc.build_coverage_report(
        make_audit(events), skipped_modules=[], presented_ids=[selected_id]
    )
    assert coverage["presentation"]["observed"] is True
    # BBB was exported but not presented downstream.
    assert coverage["presentation"]["exported_not_presented"] == [
        adc.compute_candidate_id("BBB", "pivot_breakout", "breakout", AS_OF)
    ]


# --- stable ids ----------------------------------------------------------------


def test_compute_candidate_id_matches_ticket_payload():
    candidate = {
        "symbol": "brk",
        "entry_family": "pivot_breakout",
        "hypothesis_type": "breakout",
        "priority_score": 50.0,
    }
    payload = adc.build_ticket_payload(
        candidate=candidate, as_of_date=AS_OF, regime_label="RiskOn", rank=1, market_summary={}
    )
    assert payload["id"] == adc.compute_candidate_id("brk", "pivot_breakout", "breakout", AS_OF)
    assert payload["id"] == "edge_auto_vcp_brk_20260220"


# --- end-to-end: opt-in file + report, real pipeline recording -----------------


@pytest.fixture(scope="module")
def ohlcv(tmp_path_factory):
    pytest.importorskip("pyarrow")
    import synthetic_ohlcv as so

    path = tmp_path_factory.mktemp("cov") / "ohlcv.parquet"
    so.build_market().to_parquet(path)
    return path


def run_main(monkeypatch, *argv):
    monkeypatch.setattr("sys.argv", ["auto_detect_candidates.py", *argv])
    return adc.main()


def test_flag_off_writes_no_audit(monkeypatch, ohlcv, tmp_path):
    out = tmp_path / "off"
    assert run_main(monkeypatch, "--ohlcv", str(ohlcv), "--output-dir", str(out)) == 0
    assert not (out / "coverage_audit.json").exists()
    assert "Selection Coverage" not in (out / "daily_report.md").read_text()
    assert "coverage" not in json.loads((out / "run_manifest.json").read_text())


def test_flag_on_real_pipeline_surfaces_a_silent_drop(monkeypatch, ohlcv, tmp_path):
    out = tmp_path / "on"
    # Only one exportable slot: lower-scored types are omitted by the cap, and a
    # whole type that lands below the cut is reported as omitted entirely.
    rc = run_main(
        monkeypatch,
        "--ohlcv",
        str(ohlcv),
        "--output-dir",
        str(out),
        "--top-n",
        "1",
        "--coverage-audit",
    )
    assert rc == 0
    coverage = json.loads((out / "coverage_audit.json").read_text())
    assert coverage["reconciliation_ok"] is True
    # Three exportable candidates considered, one selected, two omitted by cap.
    exportable = [
        counts
        for htype, counts in coverage["by_type"].items()
        if htype in {"breakout", "earnings_drift"}
    ]
    considered = sum(c["considered"] for c in exportable)
    selected = sum(c["selected"] for c in exportable)
    assert considered == 3 and selected == 1
    # At least one exportable type is now omitted entirely (the silent drop).
    assert coverage["zero_representation_types"]
    assert "coverage" in json.loads((out / "run_manifest.json").read_text())
    assert "Selection Coverage" in (out / "daily_report.md").read_text()


# --- end-to-end: tickets on disk, presented ids, futures mapping ---------------

NEWS_AAA = "edge_auto_news_reaction_aaa_20260220"
NEWS_BBB = "edge_auto_news_reaction_bbb_20260220"


@pytest.mark.parametrize("limit", [0, 1, 2])
def test_omitted_research_ids_continue_selected_numbering(limit):
    ranked = [
        {"symbol": "AAA", "hypothesis_type": "news_reaction", "priority_score": 90.0}
        for _ in range(3)
    ]
    audit = adc.SelectionAudit(AS_OF)
    adc.record_research_merge(audit, ranked, limit)
    ids = [NEWS_AAA, f"{NEWS_AAA}_2", f"{NEWS_AAA}_3"]
    report = adc.build_coverage_report(audit, [], ids[:limit])
    assert report["exports"]["expected_ids"] == ids[:limit]
    assert [item["candidate_id"] for item in report["omitted"]] == ids[limit:]
    assert report["reconciliation_ok"] is True
    assert adc.build_coverage_report(audit, [], ids[:limit]) == report
    with pytest.raises(adc.AutoDetectError, match="not tickets"):
        adc.build_coverage_report(audit, [], [ids[limit]])


def run_news(monkeypatch, ohlcv, tmp_path, symbols, *argv, audit=True, second=0.11, limit=2):
    """Run with two news reactions of the target day and a shared research cap."""
    news = tmp_path / "news.csv"
    news.write_text(
        "symbol,timestamp,reaction_1d\n"
        f"{symbols[0]},2026-02-20T12:00:00Z,0.12\n"
        f"{symbols[1]},2026-02-20T13:00:00Z,{second}\n"
    )
    out = tmp_path / "out"
    rc = run_main(
        monkeypatch,
        *("--ohlcv", str(ohlcv), "--output-dir", str(out), "--news-reactions", str(news)),
        *("--top-n", "0", "--top-research-n", str(limit)),
        *(["--coverage-audit"] if audit else []),
        *argv,
    )
    return rc, out


def ticket_ids(out):
    return sorted(path.stem for path in (out / "tickets").rglob("*.yaml"))


@pytest.mark.parametrize("audit", [False, True])
@pytest.mark.parametrize(("second", "score"), [(0.11, 84.17), (-0.12, 90.0)])
def test_same_symbol_news_keeps_both_observations(
    monkeypatch, ohlcv, tmp_path, audit, second, score
):
    ids = [NEWS_AAA, f"{NEWS_AAA}_2"]
    presented = tmp_path / "presented"
    presented.write_text(json.dumps(ids))
    args = ["--presented-ids", str(presented)] if audit else []
    rc, out = run_news(
        monkeypatch, ohlcv, tmp_path, ["AAA", "AAA"], *args, audit=audit, second=second
    )
    assert rc == 0
    on_disk = ticket_ids(out)
    assert [key for key in on_disk if "news_reaction" in key] == ids
    report = (out / "daily_report.md").read_text().splitlines()
    for key, reaction, priority in zip(ids, [0.12, second], [90.0, score]):
        ticket = yaml.safe_load((out / "tickets" / "research_only" / f"{key}.yaml").read_text())
        assert ticket["id"] == key
        assert ticket["priority_score"] == priority
        assert ticket["observation"]["abs_reaction_1d"] == abs(reaction)
        assert ticket["observation"]["reaction_direction"] == ("up" if reaction > 0 else "down")
        assert report.count(f"- {key} | news_reaction | score={priority} | symbol=AAA") == 1

    manifest = json.loads((out / "run_manifest.json").read_text())
    assert manifest["research_ticket_count"] == 2
    assert manifest["exportable_ticket_count"] + 2 == len(on_disk)
    audit_path = out / "coverage_audit.json"
    if not audit:
        assert not audit_path.exists()
        assert "coverage" not in manifest
        return

    coverage = json.loads(audit_path.read_text())
    assert coverage["exports"]["expected_ids"] == coverage["exports"]["written_ids"] == on_disk
    assert coverage["exports"]["collisions"] == []
    assert coverage["presentation"]["presented_ids"] == ids
    assert coverage["reconciliation_ok"] is True
    summary = manifest["coverage"]
    assert summary["selected"] == summary["tickets_written"] == len(on_disk)
    assert summary["reconciliation_ok"] is True
    assert not any("Ticket overwritten" in line for line in report)


def test_news_omission_id_matches_ticket_when_merge_cap_is_raised(monkeypatch, ohlcv, tmp_path):
    # The sector candidate ranks between the two same-day reactions.
    rc, out = run_news(monkeypatch, ohlcv, tmp_path, ["AAA", "AAA"], second=-0.02)
    assert rc == 0
    coverage = json.loads((out / "coverage_audit.json").read_text())
    (omitted,) = [row for row in coverage["omitted"] if row["hypothesis_type"] == "news_reaction"]
    assert NEWS_AAA in ticket_ids(out)
    assert omitted["candidate_id"] not in ticket_ids(out)
    assert omitted["reason"] == "omitted_cap"

    larger = tmp_path / "larger"
    larger.mkdir()
    rc, expanded = run_news(monkeypatch, ohlcv, larger, ["AAA", "AAA"], second=-0.02, limit=3)
    assert rc == 0
    ticket = expanded / "tickets" / "research_only" / f"{omitted['candidate_id']}.yaml"
    payload = yaml.safe_load(ticket.read_text())
    assert payload["id"] == omitted["candidate_id"] == f"{NEWS_AAA}_2"
    assert payload["priority_score"] == omitted["score"]
    assert payload["observation"]["reaction_direction"] == "down"


def test_distinct_selections_reconcile_with_the_files(monkeypatch, ohlcv, tmp_path):
    rc, out = run_news(monkeypatch, ohlcv, tmp_path, ["AAA", "BBB"])
    assert rc == 0
    coverage = json.loads((out / "coverage_audit.json").read_text())
    on_disk = ticket_ids(out)
    assert {NEWS_AAA, NEWS_BBB} <= set(on_disk)
    assert coverage["exports"] == {
        "expected_ids": on_disk,
        "written_ids": on_disk,
        "collisions": [],
        "missing_ids": [],
        "unexpected_ids": [],
    }
    assert coverage["reconciliation_ok"] is True
    assert coverage["totals"]["selected"] == len(on_disk)


@pytest.mark.parametrize(
    ("written", "missing", "unexpected"),
    [
        ([], ["edge_auto_vcp_aaa_20260220"], []),
        (["edge_auto_vcp_aaa_20260220", "other"], [], ["other"]),
    ],
)
def test_missing_or_unexpected_files_fail_reconciliation(written, missing, unexpected):
    events = [("AAA", "breakout", "pivot_breakout", 90.0, adc.OUTCOME_SELECTED, 1)]
    coverage = adc.build_coverage_report(make_audit(events), skipped_modules=[], presented_ids=None)
    assert coverage["reconciliation_ok"] is True
    adc.record_written_tickets(coverage, written)
    assert coverage["exports"]["missing_ids"] == missing
    assert coverage["exports"]["unexpected_ids"] == unexpected
    assert coverage["reconciliation_ok"] is False


@pytest.mark.parametrize(
    ("content", "missed_news"),
    [
        (json.dumps([NEWS_AAA]), [NEWS_BBB]),
        (f"{NEWS_AAA}\n\n  {NEWS_BBB}  \n", []),
        ("[]", [NEWS_AAA, NEWS_BBB]),
    ],
)
def test_presented_ids_in_both_formats(monkeypatch, ohlcv, tmp_path, content, missed_news):
    presented = tmp_path / "presented"
    presented.write_text(content)
    rc, out = run_news(
        monkeypatch, ohlcv, tmp_path, ["AAA", "BBB"], "--presented-ids", str(presented)
    )
    assert rc == 0
    presentation = json.loads((out / "coverage_audit.json").read_text())["presentation"]
    assert presentation["observed"] is True
    missed = presentation["exported_not_presented"]
    assert [item for item in missed if "news_reaction" in item] == missed_news


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("[null, {}]", "nonblank id strings"),
        ('["  "]', "nonblank id strings"),
        ("[oops", "cannot be read"),
        ('["edge_auto_news_reaction_aaa_20260219"]', "not tickets of the 2026-02-20 run"),
        (
            f"{NEWS_AAA}\nedge_auto_news_reaction_aaa_20260219\n",
            "not tickets of the 2026-02-20 run",
        ),
    ],
    ids=["not-strings", "blank", "malformed", "previous-day", "previous-day-line"],
)
def test_bad_presented_ids_stop_the_run(monkeypatch, capsys, ohlcv, tmp_path, content, message):
    presented = tmp_path / "presented"
    presented.write_text(content)
    rc, out = run_news(
        monkeypatch, ohlcv, tmp_path, ["AAA", "BBB"], "--presented-ids", str(presented)
    )
    assert rc == 1
    error = capsys.readouterr().err
    assert error.startswith("[ERROR] presented-ids") and message in error
    assert not out.exists()


@pytest.mark.parametrize(
    ("mapping", "reasons", "candidates"),
    [
        (None, ["futures_trigger(no_mapping)"], 0),
        ("mappings: {}\n", ["futures_trigger(no_mapping)"], 0),
        ("ES: [AAA]\n", [], 1),
    ],
    ids=["no-map", "empty-map", "mapped"],
)
def test_futures_without_a_mapping_are_named(
    monkeypatch, ohlcv, tmp_path, mapping, reasons, candidates
):
    import pandas as pd

    days = pd.bdate_range(end="2026-02-20", periods=60, tz="UTC")
    futures = tmp_path / "futures.csv"
    pd.DataFrame({"symbol": "ES", "timestamp": days, "close": [100.0] * 59 + [110.0]}).to_csv(
        futures, index=False
    )
    argv = ["--ohlcv", str(ohlcv), "--futures-ohlcv", str(futures)]
    if mapping is not None:
        path = tmp_path / "map.yaml"
        path.write_text(mapping)
        argv += ["--futures-map", str(path)]

    on, off = tmp_path / "on", tmp_path / "off"
    assert run_main(monkeypatch, *argv, "--output-dir", str(on), "--coverage-audit") == 0
    assert run_main(monkeypatch, *argv, "--output-dir", str(off)) == 0

    coverage = json.loads((on / "coverage_audit.json").read_text())
    assert [m for m in coverage["modules_not_evaluated"] if "futures" in m] == reasons
    assert coverage["by_type"].get("futures_trigger", {"considered": 0})["considered"] == candidates
    # The new reason belongs to the audit only.
    for out in (on, off):
        assert "no_mapping" not in str(
            json.loads((out / "run_manifest.json").read_text())["skipped_modules"]
        )
    assert "no_mapping" not in (off / "daily_report.md").read_text()
