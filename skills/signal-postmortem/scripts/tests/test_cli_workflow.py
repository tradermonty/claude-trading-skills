"""Deterministic recorder/analyzer CLI regressions with fictional market data."""

import json
import sys
from datetime import datetime, timezone

import postmortem_analyzer as analyzer
import postmortem_recorder as recorder
import pytest
import yaml
from requests.sessions import Session

NOW = datetime(2026, 10, 4, 12)


class FixedDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW if tz is None else NOW.replace(tzinfo=timezone.utc).astimezone(tz)

    @classmethod
    def utcnow(cls):
        raise AssertionError("Use timezone-aware UTC now")


@pytest.fixture(autouse=True)
def offline_clock(monkeypatch):
    monkeypatch.setattr(recorder, "datetime", FixedDatetime)
    monkeypatch.setattr(analyzer, "datetime", FixedDatetime)
    monkeypatch.delenv("FMP_API_KEY", raising=False)

    def forbidden(*args, **kwargs):
        raise AssertionError("Unexpected network request")

    monkeypatch.setattr(Session, "request", forbidden)


def cli(monkeypatch, module, *args):
    monkeypatch.setattr(sys, "argv", [module.__file__, *map(str, args)])
    return module.main()


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def signal(index=0, **overrides):
    return {
        "signal_id": f"sig_{index}",
        "ticker": f"FICTION{index}",
        "signal_date": "2026-09-01",
        "source_skill": "fictional-breakout",
        "predicted_direction": "LONG",
        "entry_price": 100.0,
        "regime": "RISK_ON",
        **overrides,
    }


def test_recorder_to_analyzer_exports_real_feedback(monkeypatch, tmp_path, capsys):
    signals_path = tmp_path / "signals.json"
    write_json(signals_path, {"signals": [signal(i) for i in range(8)] + [signal(8, ticker="")]})
    original = signals_path.read_bytes()
    calls = []

    def prices(ticker, start, end, api_key):
        assert (start, end, api_key) == ("2026-09-01", "2026-09-26", "fictional-key")
        calls.append(ticker)
        positive = int(ticker.removeprefix("FICTION")) < 6
        # Day 5 is Sunday; the forward lookup must use Monday September 7.
        return {
            "2026-09-07": 110.0 if positive else 90.0,
            "2026-09-21": 120.0 if positive else 80.0,
        }

    monkeypatch.setattr(recorder, "fetch_price_data", prices)
    output = tmp_path / "recorded"
    assert (
        cli(
            monkeypatch,
            recorder,
            "--signals-file",
            signals_path,
            "--api-key",
            "fictional-key",
            "--holding-periods",
            "5,20",
            "--output-dir",
            output,
        )
        is None
    )
    captured = capsys.readouterr()
    assert "Processed 8/9 signals" in captured.out
    assert "TRUE_POSITIVE: 6" in captured.out
    assert "FALSE_POSITIVE_SEVERE: 2" in captured.out
    assert "missing ticker or date" in captured.err
    batch = read_json(output / "postmortem_batch_2026-10-04_120000.json")
    assert (batch["total_signals"], batch["processed"]) == (9, 8)
    assert batch["generated_at"] == "2026-10-04T12:00:00Z"
    assert batch["source_file"] == str(signals_path)
    records = batch["postmortems"]
    assert len(calls) == 8
    for index, record in enumerate(records):
        assert read_json(output / "postmortems" / f"pm_sig_{index}.json") == record
        assert record["recorded_at"] == "2026-10-04T12:00:00Z"
        assert record["exit_date"] == "2026-09-07"
        assert record["holding_days"] == 6
        assert record["realized_returns"] == pytest.approx(
            {"5d": 0.1 if index < 6 else -0.1, "20d": 0.2 if index < 6 else -0.2}
        )
        assert record["outcome_category"] == (
            "TRUE_POSITIVE" if index < 6 else "FALSE_POSITIVE_SEVERE"
        )

    pm_dir = output / "postmortems"
    write_json(pm_dir / "pm_stale.json", {**records[0], "recorded_at": "2020-01-01T00:00:00Z"})
    (pm_dir / "pm_broken.json").write_text("{broken", encoding="utf-8")
    before = {p.name: p.read_bytes() for p in pm_dir.iterdir()}
    analysis = tmp_path / "analysis"
    assert (
        cli(
            monkeypatch,
            analyzer,
            "--postmortems-dir",
            pm_dir,
            "--days-back",
            30,
            "--min-sample-size",
            8,
            "--generate-weight-feedback",
            "--generate-improvement-backlog",
            "--summary",
            "--output-dir",
            analysis,
        )
        is None
    )
    captured = capsys.readouterr()
    assert "Loaded 8 postmortems" in captured.out
    assert "Error loading" in captured.err
    feedback = read_json(analysis / "weight_feedback_2026-10-04.json")
    assert feedback["generated_at"] == "2026-10-04T12:00:00Z"
    assert feedback["min_sample_threshold"] == 8
    assert feedback["analysis_period"] == {"days_back": 30, "total_postmortems": 8}
    assert feedback["confidence"] == "LOW"
    assert len(feedback["skill_adjustments"]) == 1
    adjustment = feedback["skill_adjustments"][0]
    assert (adjustment["skill"], adjustment["sample_size"]) == ("fictional-breakout", 8)
    assert adjustment["suggested_weight"] == 1.1
    assert adjustment["accuracy"] == 0.75
    assert adjustment["false_positive_rate"] == 0.25
    backlog = yaml.safe_load((analysis / "skill_improvement_backlog_2026-10-04.yaml").read_text())
    assert [b["issue_type"] for b in backlog] == ["overconfidence", "false_positive_cluster"]
    assert [b["priority_score"] for b in backlog] == [300, 200]
    assert backlog[0]["evidence"] == {
        "severe_fp_rate": 0.25,
        "severe_fp_count": 2,
        "sample_size": 8,
    }
    assert backlog[1]["evidence"]["regime_correlation"] == "RISK_ON"
    assert all(
        b["status"] == "pending" and b["generated_at"] == "2026-10-04T12:00:00Z" for b in backlog
    )
    summary = (analysis / "postmortem_summary_2026-10-04.md").read_text()
    assert "| Overall Accuracy | 75.0% |" in summary
    assert "| fictional-breakout | 8 | 75.0% | 25.0% | 5.00% | 5.00% |" in summary
    assert "| 2026-09 | 8 | 75.0% |" in summary
    assert "| FALSE_POSITIVE_SEVERE | 2 | 25.0% |" in summary
    assert signals_path.read_bytes() == original
    assert {p.name: p.read_bytes() for p in pm_dir.iterdir()} == before


def test_correct_short_signals_report_a_gain_in_their_direction(monkeypatch, tmp_path, capsys):
    source = tmp_path / "signals.json"
    write_json(source, [signal(i, predicted_direction="SHORT") for i in range(10)])
    monkeypatch.setattr(recorder, "fetch_price_data", lambda *args: {"2026-09-07": 95.0})
    recorded = tmp_path / "recorded"
    cli(
        monkeypatch,
        recorder,
        "--signals-file",
        source,
        "--api-key",
        "fictional-key",
        "--output-dir",
        recorded,
    )
    pm_dir = recorded / "postmortems"
    record = read_json(pm_dir / "pm_sig_0.json")
    assert record["realized_returns"] == pytest.approx({"5d": -0.05})
    assert record["outcome_category"] == "TRUE_POSITIVE"
    output = tmp_path / "analysis"
    cli(monkeypatch, analyzer, "--postmortems-dir", pm_dir, "--summary", "--output-dir", output)
    summary = (output / "postmortem_summary_2026-10-04.md").read_text()
    assert "| Avg Return (5d) | Avg Return in Signal Direction (5d) |" in summary
    assert "| fictional-breakout | 10 | 100.0% | 0.0% | -5.00% | 5.00% |" in summary
    capsys.readouterr()
    cli(monkeypatch, analyzer, "--postmortems-dir", pm_dir, "--output-dir", output)
    printed = capsys.readouterr().out
    assert "  Avg Return (5d): -5.00%\n" in printed
    assert "  Avg Return in Signal Direction (5d): 5.00%\n" in printed


def test_batch_keeps_signals_without_a_direction_out_of_the_figures(monkeypatch, tmp_path, capsys):
    unknown = [signal(i, direction="SHORT") for i in range(20)]
    for item in unknown:
        del item["predicted_direction"]
    known = [signal(20, predicted_direction="SHORT"), signal(21, predicted_direction="LONG")]
    source = tmp_path / "signals.json"
    monkeypatch.setattr(recorder, "fetch_price_data", lambda *args: {"2026-09-07": 95.0})
    recorded = tmp_path / "recorded"
    args = ("--signals-file", source, "--api-key", "fictional-key", "--output-dir", recorded)

    write_json(source, unknown)
    with pytest.raises(SystemExit) as stopped:
        cli(monkeypatch, recorder, *args)
    assert stopped.value.code == 1
    captured = capsys.readouterr()
    assert captured.err.count("must be LONG or SHORT") == 20
    assert "No signal had a LONG or SHORT direction" in captured.err
    assert not list((recorded / "postmortems").iterdir())

    write_json(source, [*unknown, *known])
    cli(monkeypatch, recorder, *args)
    assert "Processed 2/22 signals" in capsys.readouterr().out
    batch = read_json(recorded / "postmortem_batch_2026-10-04_120000.json")
    assert (batch["total_signals"], batch["processed"], batch["skipped"]) == (22, 2, 20)
    assert [(r["signal_id"], r["outcome_category"]) for r in batch["postmortems"]] == [
        ("sig_20", "TRUE_POSITIVE"),
        ("sig_21", "FALSE_POSITIVE_SEVERE"),
    ]


def test_invalid_directions_do_not_overwrite_records_or_affect_accuracy(monkeypatch, tmp_path):
    missing = signal(0)
    del missing["predicted_direction"]
    rows = [
        missing,
        signal(1, predicted_direction="LONG"),
        signal(2, predicted_direction=None),
        signal(3, predicted_direction="SHORT"),
        signal(4, predicted_direction="OTHER"),
    ]
    source = tmp_path / "signals.json"
    write_json(source, rows)
    records = tmp_path / "postmortems"
    prior = records / "pm_sig_4.json"
    write_json(prior, {"source_skill": "archive", "outcome_category": "TRUE_POSITIVE"})
    original = prior.read_bytes()
    lookups = []

    def prices(ticker, *args):
        lookups.append(ticker)
        return {"2026-09-07": 110.0}

    monkeypatch.setattr(recorder, "fetch_price_data", prices)
    monkeypatch.setenv("FMP_API_KEY", "fictional-key")
    cli(monkeypatch, recorder, "--signals-file", source, "--output-dir", tmp_path)

    assert lookups == ["FICTION1", "FICTION3"]
    assert prior.read_bytes() == original
    assert {p.stem for p in records.iterdir()} == {"pm_sig_1", "pm_sig_3", "pm_sig_4"}
    batch = read_json(tmp_path / "postmortem_batch_2026-10-04_120000.json")
    assert (batch["processed"], batch["skipped"]) == (2, 3)
    assert [row["signal_id"] for row in batch["postmortems"]] == ["sig_1", "sig_3"]
    metrics = analyzer.calculate_skill_metrics(analyzer.load_postmortems(records))
    result = metrics["fictional-breakout"]
    assert result["sample_size"] == 2
    assert (result["true_positive"], result["false_positive"]) == (1, 1)
    assert result["accuracy"] == 0.5


@pytest.mark.parametrize("args,days", [((), 90), (("--days-back", 45), 45)])
def test_weight_feedback_records_the_period_used(monkeypatch, tmp_path, args, days):
    output = tmp_path / "analysis"
    cli(
        monkeypatch,
        analyzer,
        "--postmortems-dir",
        analyzer_fixture(tmp_path),
        *args,
        "--generate-weight-feedback",
        "--output-dir",
        output,
    )
    feedback = read_json(output / "weight_feedback_2026-10-04.json")
    assert feedback["analysis_period"] == {"days_back": days, "total_postmortems": 1}


def test_batch_without_key_skips_all_without_inventing_outcomes(monkeypatch, tmp_path, capsys):
    source = tmp_path / "signals.json"
    write_json(source, [signal(), signal(1, entry_price=0), signal(2, signal_date="invalid")])
    original = source.read_bytes()
    output = tmp_path / "reports"
    with pytest.raises(SystemExit) as error:
        cli(monkeypatch, recorder, "--signals-file", source, "--output-dir", output)
    assert error.value.code == 1
    batch = read_json(output / "postmortem_batch_2026-10-04_120000.json")
    assert (batch["processed"], batch["skipped"], batch["total_signals"]) == (0, 3, 3)
    assert batch["postmortems"] == []
    assert not list((output / "postmortems").iterdir())
    captured = capsys.readouterr()
    assert "No FMP API key" in captured.err
    assert "No observed 5d exit" in captured.err
    assert "No entry price" in captured.err
    assert "Invalid signal date" in captured.err
    assert "NEUTRAL" not in captured.out
    assert source.read_bytes() == original


def test_list_ready_uses_fixed_cutoff_and_does_not_record(monkeypatch, tmp_path, capsys):
    source = tmp_path / "signals"
    write_json(
        source / "one.json", [signal(signal_date="2026-09-29"), signal(1, signal_date="2026-09-30")]
    )
    write_json(source / "two.json", {"signals": [signal(2, signal_date="2026-09-28")]})
    (source / "broken.json").write_text("{", encoding="utf-8")
    output = tmp_path / "reports"
    cli(
        monkeypatch,
        recorder,
        "--signals-dir",
        source,
        "--list-ready",
        "--min-days",
        "5",
        "--output-dir",
        output,
    )
    captured = capsys.readouterr()
    assert "Found 2 signals" in captured.out
    assert "sig_0:" in captured.out and "sig_2:" in captured.out
    assert "sig_1:" not in captured.out
    assert "Error reading" in captured.err
    assert not list(output.rglob("*.json"))


def test_batch_warnings_identify_each_skipped_signal(monkeypatch, tmp_path, capsys):
    source = tmp_path / "signals.json"
    rows = [
        signal(0, signal_date="2026-01- 1"),
        signal(1, signal_date="2026-01- 1"),
        signal(2, signal_date=20260101),
        signal(3, signal_date=None),
        signal(4, ticker="", notes="private marker"),
    ]
    write_json(source, rows)

    with pytest.raises(SystemExit) as stopped:
        cli(monkeypatch, recorder, "--signals-file", source, "--output-dir", tmp_path)
    assert stopped.value.code == 1
    errors = capsys.readouterr().err
    assert "private marker" not in errors
    warnings = [line for line in errors.splitlines() if "signal_id=" in line]
    assert len(warnings) == len(rows)
    for warning, row in zip(warnings, rows):
        assert f"signal_id={row['signal_id']} skipped" in warning


def test_batch_rejects_noncanonical_dates_before_lookup(monkeypatch, tmp_path, capsys):
    source = tmp_path / "signals.json"
    dates = ["2026-01- 1", "2024-02-29", "2026-1-01", "2026-01-1", "2026-02-29"]
    write_json(source, [signal(i, signal_date=day) for i, day in enumerate(dates)])
    records = tmp_path / "postmortems"
    prior = records / "pm_sig_0.json"
    write_json(prior, {"outcome_notes": "Keep this earlier observation"})
    original = prior.read_bytes()
    lookups = []

    def prices(ticker, start, end, api_key):
        lookups.append((ticker, start))
        return {"2024-03-05": 110.0, "2026-01-06": 110.0}

    monkeypatch.setattr(recorder, "fetch_price_data", prices)
    monkeypatch.setenv("FMP_API_KEY", "fictional-key")
    cli(monkeypatch, recorder, "--signals-file", source, "--output-dir", tmp_path)

    assert lookups == [("FICTION1", "2024-02-29")]
    assert capsys.readouterr().err.count("Invalid signal date") == 4
    assert prior.read_bytes() == original
    assert {p.stem for p in records.iterdir()} == {"pm_sig_0", "pm_sig_1"}
    batch = read_json(tmp_path / "postmortem_batch_2026-10-04_120000.json")
    assert (batch["processed"], batch["skipped"]) == (1, 4)
    assert [row["signal_id"] for row in batch["postmortems"]] == ["sig_1"]


@pytest.mark.parametrize(
    "bad_date",
    [20260901, "2026-02-30", True, ["2026-09-01"], None, "2026-01- 1", "2026-1-01", "2026-01-1"],
)
def test_list_ready_skips_bad_dates_and_continues_in_same_file(
    monkeypatch, tmp_path, capsys, bad_date
):
    source = tmp_path / "signals"
    rows = [signal(0), signal(1, signal_date=bad_date), signal(2)]
    write_json(source / "mixed.json", {"signals": rows})
    output = tmp_path / "reports"

    cli(monkeypatch, recorder, "--list-ready", "--signals-dir", source, "--output-dir", output)

    captured = capsys.readouterr()
    assert "Found 2 signals" in captured.out
    assert "sig_0:" in captured.out and "sig_2:" in captured.out
    assert "sig_1:" not in captured.out
    assert "Warning:" in captured.err and "mixed.json" in captured.err and "row 2" in captured.err
    assert read_json(source / "mixed.json") == {"signals": rows}
    assert not list(output.rglob("*.json"))


def test_list_ready_skips_malformed_rows_and_files(monkeypatch, tmp_path, capsys):
    source = tmp_path / "signals"
    write_json(source / "invalid.json", {"signals": None})
    write_json(source / "scalar.json", 20260901)
    (source / "broken.json").write_bytes(b"\xff")
    write_json(source / "rows.json", [None, signal(3), signal(4, signal_date=20260901)])
    output = tmp_path / "reports"

    cli(monkeypatch, recorder, "--list-ready", "--signals-dir", source, "--output-dir", output)

    captured = capsys.readouterr()
    assert "sig_3:" in captured.out and "sig_4:" not in captured.out
    assert "broken.json" in captured.err
    assert "invalid.json" in captured.err and "scalar.json" in captured.err
    assert "rows.json" in captured.err and "row 1" in captured.err and "row 3" in captured.err
    assert not list(output.rglob("*.json"))


@pytest.mark.parametrize(
    "args,message",
    [
        ((), "--signals-file required"),
        (("--list-ready",), "--signals-dir required"),
        (("--signal-id", "manual"), "--exit-price and --exit-date required"),
        (("--signals-file", "missing.json"), "Signals file not found"),
        (("--signals-file", "empty.json"), "No signals found"),
    ],
)
def test_recorder_errors_write_no_records(monkeypatch, tmp_path, capsys, args, message):
    monkeypatch.chdir(tmp_path)
    write_json(tmp_path / "empty.json", {"signals": []})
    output = tmp_path / "reports"
    with pytest.raises(SystemExit) as error:
        cli(monkeypatch, recorder, *args, "--output-dir", output)
    assert error.value.code == 1
    assert message in capsys.readouterr().err
    assert not list(output.rglob("*.json"))


def analyzer_fixture(tmp_path):
    pm_dir = tmp_path / "postmortems"
    write_json(
        pm_dir / "pm_one.json",
        {
            "source_skill": "fictional-breakout",
            "signal_date": "2026-09-01",
            "outcome_category": "TRUE_POSITIVE",
            "realized_returns": {"5d": 0.1},
            "recorded_at": "2026-10-01T00:00:00Z",
        },
    )
    return pm_dir


def test_analyzer_default_metrics_and_group_selection(monkeypatch, tmp_path, capsys):
    pm_dir = analyzer_fixture(tmp_path)
    output = tmp_path / "analysis"
    cli(monkeypatch, analyzer, "--postmortems-dir", pm_dir, "--output-dir", output)
    captured = capsys.readouterr()
    assert "Samples: 1" in captured.out
    assert "Accuracy: 100.0%" in captured.out
    assert "FP Rate: 0.0%" in captured.out
    assert "Avg Return (5d): 10.00%" in captured.out
    assert list(output.iterdir()) == []
    cli(
        monkeypatch,
        analyzer,
        "--postmortems-dir",
        pm_dir,
        "--summary",
        "--group-by",
        "month",
        "--generate-weight-feedback",
        "--min-sample-size",
        "2",
        "--output-dir",
        output,
    )
    summary = (output / "postmortem_summary_2026-10-04.md").read_text()
    assert "## By Month" in summary
    assert "## By Skill" not in summary
    assert "| 2026-09 | 1 | 100.0% |" in summary
    assert read_json(output / "weight_feedback_2026-10-04.json")["skill_adjustments"] == []


@pytest.mark.parametrize("stale", [False, True])
def test_analyzer_empty_or_stale_inputs_create_no_output(monkeypatch, tmp_path, capsys, stale):
    pm_dir = tmp_path / "postmortems"
    if stale:
        write_json(pm_dir / "pm_stale.json", {"recorded_at": "2020-01-01T00:00:00Z"})
    output = tmp_path / "analysis"
    with pytest.raises(SystemExit) as error:
        cli(monkeypatch, analyzer, "--postmortems-dir", pm_dir, "--output-dir", output)
    assert error.value.code == 1
    assert "No postmortems found" in capsys.readouterr().err
    assert not output.exists()


def test_batch_filters_ambiguous_ids_before_price_lookup(monkeypatch, tmp_path, capsys):
    source = tmp_path / "signals.json"
    output = tmp_path / "recorded"
    records = output / "postmortems"
    existing = records / "pm_sig_1.json"
    write_json(existing, {"prior": True})
    missing = signal()
    del missing["signal_id"]
    invalid = [signal(signal_id=value) for value in ("", " ", None, [], 42, "a/b", "a" * 201)]
    rows = [
        missing,
        missing,
        signal(1),
        signal(2, signal_id="sig_1"),
        signal(3),
        signal(4, signal_id="SIG_3"),
        *invalid,
    ]
    calls = []

    def prices(ticker, *args):
        calls.append(ticker)
        return {"2026-09-07": 110.0}

    monkeypatch.setattr(recorder, "fetch_price_data", prices)
    args = ("--signals-file", source, "--api-key", "fictional-key", "--output-dir", output)
    summary = output / "postmortem_batch_2026-10-04_120000.json"
    write_json(source, rows)
    with pytest.raises(SystemExit) as stopped:
        cli(monkeypatch, recorder, *args)
    assert stopped.value.code == 1
    assert calls == []
    errors = capsys.readouterr().err
    assert errors.count("invalid signal_id") == 2 + len(invalid)
    assert errors.count("duplicate signal_id") == 4
    assert "valid unique signal_id" in errors
    assert read_json(summary)["skipped"] == len(rows)
    assert read_json(existing) == {"prior": True}

    for entry in (100, 120):
        write_json(source, {"signals": [*rows, signal(5, entry_price=entry)]})
        cli(monkeypatch, recorder, *args)
        batch = read_json(summary)
        assert (batch["processed"], batch["skipped"]) == (1, len(rows))
        saved = read_json(records / "pm_sig_5.json")
        assert batch["postmortems"] == [saved]
        assert saved["entry_price"] == entry
        assert read_json(existing) == {"prior": True}
        assert sorted(p.name for p in records.iterdir()) == ["pm_sig_1.json", "pm_sig_5.json"]
    assert calls == ["FICTION5", "FICTION5"]
