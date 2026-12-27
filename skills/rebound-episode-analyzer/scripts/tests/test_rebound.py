"""Exercise the packaged CLI, chronology, capital accounting and auditor consumer."""

import csv
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import rebound
import rebound_output
from rebound_analysis import analyze
from rebound_episodes import group
from rebound_input import read_study, validate
from rebound_output import write_report

EXAMPLE = ROOT / "assets" / "example.json"


def tape(prices, **kw):
    s = read_study(EXAMPLE)
    s["bars"] = [dict(date=b["date"], close=v) for v, b in zip(prices, s["bars"])]
    s.update(resamples=100)
    s.update(kw)
    return validate(s)


def test_offline_cli_and_replay(tmp_path):
    args = [sys.executable, "-S", ROOT / "scripts/rebound.py", "--input", EXAMPLE, "--output-dir"]
    for directory in ("one", "two"):
        proc = subprocess.run(
            [*args, directory], cwd=tmp_path, check=True, capture_output=True, text=True, timeout=25
        )
        assert proc.stdout.strip() == "4 episodes, 9 signal days, 7 fills"
    out = tmp_path / "one"
    for p in out.iterdir():
        assert p.read_bytes() == (tmp_path / "two" / p.name).read_bytes()
    report = json.loads((out / "report.json").read_text())
    assert report["trade_authorization"] == "NOT_AUTHORIZED"
    assert report["design"]["seed"] == 42
    assert report["counts"] == dict(
        episodes=4,
        signal_days=9,
        entries=7,
        add_ons=3,
        skipped=2,
        pending=0,
        repeats=5,
        exit_censored=1,
        unrecovered=1,
        unmatched=1,
        auditor_eligible=3,
        incomplete_20=5,
    )
    text = (out / "summary.md").read_text()
    assert "adjusted_close" in text and "9.00%" in text and "most influential" in text
    with (out / "signal_map.csv").open(newline="") as src:
        rows = list(csv.DictReader(src))
    assert len(rows) == 9
    assert [r["status"] for r in rows[:3]] == ["first_entry", "add_on", "skipped"]
    assert len({r["episode_id"] for r in rows[:3]}) == 1
    assert rows[2]["reason"] == "capital_limit" and not rows[2]["entry_date"]
    assert rows[2]["reference_date"] and rows[2]["net_return_5"]
    assert rows[3]["episode_id"] != rows[0]["episode_id"]
    with (out / "episodes.csv").open(newline="") as src:
        eps = list(csv.DictReader(src))
    assert len(eps) == 4 and eps[0]["recovery_date"] == "2025-03-20"
    assert eps[0]["exit_date"] == "2025-03-21" and eps[0]["recovery_sessions"] == "5"
    assert eps[-1]["unrecovered"] == "True" and eps[-1]["with_addons_net"] == ""
    assert eps[-1]["exit_censored"] == "True" and eps[-1]["auditor_eligible"] == "False"


def test_export_is_read_as_recovery_by_real_auditor(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT.parent / "trading-strategy-auditor" / "scripts"))
    import auditor_checks_stats
    import auditor_evidence

    write_report(analyze(read_study(EXAMPLE)), tmp_path)
    data = (tmp_path / "auditor_episodes.csv").read_bytes()
    periods, err = auditor_evidence.parse_episodes(data)
    assert not err and len(periods) == 3
    assert [(exit_day - first).days for first, exit_day in periods] == [6, 11, 8]
    assert auditor_checks_stats._rebound_measure(SimpleNamespace(episodes=periods)) == {
        "non_overlapping_episodes": 3,
        "median_recovery_days": 8,
    }


def test_staggered_net_costs_and_matched_controls():
    result = analyze(read_study(EXAMPLE))
    a, b, _, last = result["episodes"]
    r1, r2 = [101 * 0.999 / (v * 1.001) - 1 for v in (86, 89)]
    assert a["entries"] == 2 and a["capital_used"] == 10000
    assert a["first_only_net"] == pytest.approx(r1 / 2)
    assert a["with_addons_net"] == pytest.approx((r1 + r2) / 2)
    assert a["incremental_net"] == pytest.approx(r2 / 2)
    assert a["timing_delta"] == pytest.approx((r2 - r1) / 2)
    assert a["control_reason"] == "no_eligible_history" and a["control_delta"] is None
    assert b["control_date"] < b["control_entry"] < b["control_exit"] < b["first_signal"]
    assert b["capital_used"] == 5000 and b["timing_delta"] == 0
    assert b["control_delta"] == pytest.approx((92 / 94 - 92 / 99) * 0.999 / 1.001)
    assert b["regime"] == "strong" and a["regime"] == "weak"
    assert last["control_date"] and last["control_delta"] is None
    assert result["paths"]["overall"]["control_delta"]["n"] == 2
    assert result["paths"]["by_regime"]["unknown"]["win_rate"]["mean"] is None


@pytest.mark.parametrize("exit_price,win", [(100.25, 0), (100.250000001, 1), (100.249999999, 0)])
def test_break_even_is_not_a_win(exit_price, win):
    s = tape([110, 95, 99.75, exit_price], cost_bps=25, exit_sessions=1, max_entries=1)
    r = analyze(s)
    w = r["signals"][0]["forward"]["1"]
    assert w["win"] == win == r["paths"]["overall"]["win_rate"]["mean"]
    if exit_price == 100.25:
        assert w["net_return"] == r["episodes"][0]["with_addons_net"] == 0


def test_canceling_tranches_leave_exactly_zero():
    s = tape([130, 100, 100, 150, 120], cost_bps=0, exit_sessions=2)
    r = analyze(s)
    assert r["episodes"][0]["with_addons_net"] == 0
    assert r["paths"]["overall"]["win_rate"]["mean"] == 0


def test_forward_denominators_excursions_and_overlap():
    r = analyze(read_study(EXAMPLE))
    first, second = r["signals"][:2]
    f = first["forward"]
    assert set(f) == {"1", "3", "5", "10", "20"}
    assert not f["1"]["overlap"]
    assert f["3"]["overlap"] and not f["3"]["cross_episode_overlap"]
    assert f["20"]["cross_episode_overlap"] and second["forward"]["3"]["overlap"]
    assert f["5"]["net_return"] == r["episodes"][0]["first_fill_net"]
    assert f["3"]["mae"] == 0 and f["3"]["mfe"] == pytest.approx(96 / 86 - 1)
    assert r["signals"][3]["forward"]["5"]["mae"] == pytest.approx(92 / 94 - 1)
    assert r["signals"][-1]["forward"]["5"]["win"] is None
    assert r["signals"][-3]["forward"]["5"]["available_sessions"] == 1
    assert r["forward"]["first"]["20"]["net_return"]["n"] == 2
    assert r["forward"]["first"]["5"]["net_return"]["n"] == 3
    assert r["forward"]["repeat"]["20"]["win"]["episodes"] == 1
    assert r["forward"]["repeat"]["20"]["win"]["n"] == 2
    assert r["forward"]["skipped"]["1"]["net_return"]["n"] == 1


def test_future_crash_cannot_relocate_earlier_signals_or_control():
    s = read_study(EXAMPLE)
    before = analyze(s)
    for bar in s["bars"][20:]:
        bar["close"] = 1
    after = analyze(s)
    for a, b in zip(before["signals"][:4], after["signals"][:4]):
        assert {k: v for k, v in a.items() if k != "forward"} == {
            k: v for k, v in b.items() if k != "forward"
        }
    assert before["episodes"][1]["match"] == after["episodes"][1]["match"]
    assert before["episodes"][1]["recovery_date"] and after["episodes"][1]["unrecovered"]
    assert after["episodes"][1]["with_addons_net"] < before["episodes"][1]["with_addons_net"]


def test_reserve_pending_tranches_and_skip_over_budget():
    s = tape([100, 90, 80, 70], execution_lag=3)
    out = analyze(s)
    assert [x["status"] for x in out["signals"]] == ["pending", "pending", "skipped"]
    assert out["counts"]["pending"] == 2 and out["counts"]["entries"] == 0
    assert out["episodes"][0]["capital_used"] == 0
    assert out["episodes"][0]["entry_date"] is None


def test_reset_requires_recovery_streak_and_flat_position():
    s = tape([100, 90, 85, 100, 89, 90, 88, 100, 101, 90, 90], exit_sessions=3, max_entries=6)
    r = analyze(s)
    assert [e["first_signal"] for e in r["episodes"]] == [s["bars"][i]["date"] for i in (1, 9)]
    assert r["episodes"][0]["reset_date"] == s["bars"][8]["date"]
    assert r["signals"][2]["reason"] == "already_recovered"
    assert r["episodes"][0]["recovery_sessions"] == 2


def test_late_and_post_exit_repeats_cannot_reopen_a_decline():
    s = tape([100, 90, 88, 84, 80, 79, 79, 100], exit_sessions=1, max_entries=5)
    r = analyze(s)
    assert r["counts"]["episodes"] == r["counts"]["entries"] == 1
    assert r["signals"][1]["reason"] == "too_late_to_fill"
    assert r["signals"][2]["reason"] == "holding_period_over"
    assert r["episodes"][0]["reset_date"] is None


def test_recovery_before_fill_and_open_trade_excluded(tmp_path):
    s = tape([100, 90, 100, 101, 102, 90, 102], execution_lag=2, exit_sessions=1)
    r = analyze(s)
    assert r["episodes"][0]["recovery_date"] < r["episodes"][0]["entry_date"]
    assert r["episodes"][1]["exit_censored"]
    write_report(r, tmp_path)
    assert (tmp_path / "auditor_episodes.csv").read_text() == "entry_date,exit_date\n"


def test_no_signal_remains_an_empty_study(tmp_path):
    r = analyze(tape([100, 110, 120]))
    write_report(r, tmp_path)
    assert r["counts"]["episodes"] == 0 and not r["signals"]
    assert r["paths"]["overall"]["win_rate"]["mean"] is None
    assert len((tmp_path / "episodes.csv").read_text().splitlines()) == 1
    assert len((tmp_path / "signal_map.csv").read_text().splitlines()) == 1


def test_explicit_flags_and_as_of_regimes():
    s = tape([100, 98, 97, 96])
    s["signal"] = {"kind": "flag"}
    for i, b in enumerate(s["bars"]):
        b["signal"] = i == 1
    bar = s["bars"][1]
    bar["regime"] = {"as_of": bar["date"], "breadth": 0.5, "uptrend": 0.35}
    assert group(validate(s))[0][0]["regime"] == "mixed"
    bar["regime"]["as_of"] = s["bars"][0]["date"]
    assert group(validate(s))[0][0]["regime"] == "unknown"
    bar["regime"]["as_of"] = s["bars"][2]["date"]
    with pytest.raises(ValueError, match="future regime"):
        validate(s)
    bar["regime"] = {"as_of": bar["date"], "uptrend": 0.4}
    assert group(validate(s))[0][0]["regime"] == "unknown"
    s["bars"][0]["signal"] = True
    with pytest.raises(ValueError, match="outside a decline"):
        group(validate(s))


def test_inclusive_decimal_boundary():
    s = tape([100, 93, 93.001], signal={"kind": "drawdown", "threshold": 0.07})
    assert group(s)[1] == [False, True, False]


def test_cli_rejects_bad_inputs_and_preserves_old_results(tmp_path, capsys):
    bad = tmp_path / "invalid.json"
    bad.write_text('{"seed":2,"seed":3}')
    args = ["--input", str(bad), "--output-dir", str(tmp_path / "output")]
    assert rebound.main(args) == 2
    assert "duplicate key" in capsys.readouterr().err
    assert not (tmp_path / "output").exists()
    args[1] = str(EXAMPLE)
    assert rebound.main(args) == 0
    assert rebound.main(args) == 2
    assert "new or empty" in capsys.readouterr().err


@pytest.mark.parametrize("existing", [False, True])
def test_cli_failed_write_leaves_no_partial_report_and_can_retry(tmp_path, monkeypatch, existing):
    out = tmp_path / "results"
    if existing:
        out.mkdir()
    args = ["--input", str(EXAMPLE), "--output-dir", str(out)]
    write_csv = rebound_output._csv

    def fail_mid_write(path, keys, rows):
        if path.name == "signal_map.csv":
            path.write_text("partial")
            raise OSError("disk full")
        write_csv(path, keys, rows)

    with monkeypatch.context() as patch:
        patch.setattr(rebound_output, "_csv", fail_mid_write)
        assert rebound.main(args) == 2
    assert list(tmp_path.iterdir()) == ([out] if existing else [])
    assert not existing or not any(out.iterdir())
    if existing:
        # Exercise the Windows empty-target fallback on all CI platforms.
        monkeypatch.setattr(rebound_output, "platform", "win32")
    assert rebound.main(args) == 0
    assert {p.name for p in out.iterdir()} == {
        "report.json",
        "summary.md",
        "episodes.csv",
        "signal_map.csv",
        "auditor_episodes.csv",
    }


def test_interruption_cleans_staging_directory(tmp_path, monkeypatch):
    def interrupt(report):
        raise KeyboardInterrupt

    monkeypatch.setattr(rebound_output, "summary", interrupt)
    with pytest.raises(KeyboardInterrupt):
        write_report(analyze(tape([100, 90, 95])), tmp_path / "results")
    assert not any(tmp_path.iterdir())


def test_publication_preserves_concurrent_results(tmp_path, monkeypatch):
    out = tmp_path / "results"
    out.mkdir()
    write_csv = rebound_output._csv

    def competing_writer(path, keys, rows):
        write_csv(path, keys, rows)
        if path.name == "auditor_episodes.csv":
            (out / "report.json").write_text("other run")

    monkeypatch.setattr(rebound_output, "_csv", competing_writer)
    with pytest.raises(OSError):
        write_report(analyze(tape([100, 90, 95])), out)
    assert list(tmp_path.iterdir()) == [out]
    assert list(out.iterdir()) == [out / "report.json"]
    assert (out / "report.json").read_text() == "other run"


@pytest.mark.parametrize(
    "field,value",
    [
        ("execution_lag", 0),
        ("cost_bps", True),
        ("exit_sessions", 1.1),
        ("seed", None),
        ("max_entries", -1),
        ("observation_clock", "open"),
        ("price_basis", "unknown"),
        ("capital_limit", float("inf")),
        ("recovery", "later_low"),
        ("reset_sessions", 0),
        ("signal", {"kind": "drawdown", "threshold": 1}),
        ("signal", {"kind": "flag"}),
        ("study_id", "=SUM()"),
        ("match", {"lookback": 4}),
        ("bars", []),
        ("bars", [{"date": "2025-02-30", "close": 1}]),
        ("bars", [{"date": "2025-02-01", "close": float("nan")}]),
        ("bars", [{"date": "2025-02-01", "close": 1}] * 2),
        (
            "bars",
            [{"date": "2025-02-01", "close": 1, "regime": {"as_of": "2025-02-01", "breadth": 1.2}}],
        ),
    ],
)
def test_bad_study(field, value):
    s = read_study(EXAMPLE)
    s[field] = value
    with pytest.raises(ValueError):
        validate(s)
