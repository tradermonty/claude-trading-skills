"""Cross-symbol session alignment at the monitor CLI (#1099)."""

import pytest
from helpers import make_history
from test_ibd_monitor_coverage import read_report, run_main


def histories(lagging=None, falling="SPY"):
    """The second consecutive DD is missing if the declining symbol lags."""
    result = {}
    for symbol in ("QQQ", "SPY"):
        rows = make_history([100] * 86, [1000] * 86)
        if symbol == falling:
            rows[0].update(close=98, low=98, volume=1500)
            rows[1].update(close=99, low=98, volume=1200)
        result[symbol] = rows[1:] if symbol == lagging else rows[:85]
    return result


@pytest.mark.parametrize("lagging", ["SPY", "QQQ"])
@pytest.mark.parametrize("reverse", [False, True])
def test_mixed_dates_block_adds_in_either_order(monkeypatch, tmp_path, lagging, reverse):
    args = ["--current-exposure", "50"]
    if reverse:
        config = tmp_path / "reversed.yaml"
        config.write_text("indexes: [{symbol: SPY}, {symbol: QQQ}]\n")
        args.extend(["--config", str(config)])
    data = histories(lagging, falling=lagging)
    rc, client, out = run_main(monkeypatch, tmp_path, data, args)
    assert rc == 0
    assert client.requested[0][0] == ("SPY" if reverse else "QQQ")
    report, _ = read_report(out)
    state, audit = report["market_distribution_state"], report["audit"]
    assert state["as_of"] is audit["as_of_resolved"] is None
    assert state["overall_risk_level"] == "UNAVAILABLE"
    assert state["primary_signal_symbol"] is None
    assert {r["symbol"]: r["d5_count"] for r in state["index_results"]}[lagging] == 1
    assert audit["lagging_symbols"] == [lagging]
    assert audit["session_dates"] == {s: rows[0]["date"] for s, rows in data.items()}
    assert "session_date_mismatch" in audit["audit_flags"]
    assert "incomplete_price_evidence_no_adds" in audit["audit_flags"]
    action = report["portfolio_action"]
    assert action["recommended_action"] == "AVOID_NEW_ADDS"
    assert action["target_exposure_pct"] == 50
    assert action["exposure_delta_pct"] == 0
    md = next(out.glob("*.md")).read_text()
    assert "UNAVAILABLE" in md and f"**Lagging symbols:** {lagging}" in md
    for symbol, day in audit["session_dates"].items():
        assert f"{symbol} {day}" in md


def test_mismatch_preserves_independent_reduction_and_bad_close_guard(monkeypatch, tmp_path):
    data = histories("QQQ")
    data["QQQ"][10]["close"] = None
    rc, _, out = run_main(monkeypatch, tmp_path, data)
    assert rc == 0
    report, _ = read_report(out)
    assert "invalid_close_data" in report["audit"]["audit_flags"]
    assert report["market_distribution_state"]["overall_risk_level"] == "UNAVAILABLE"
    action = report["portfolio_action"]
    assert action["recommended_action"] == "REDUCE_EXPOSURE"
    assert action["target_exposure_pct"] == 50
    assert action["trailing_stop_pct"] == 5


@pytest.mark.parametrize("empty", [False, True])
def test_missing_requested_date_stops_before_writing(monkeypatch, tmp_path, capsys, empty):
    data = histories("SPY")
    if empty:
        data["SPY"] = []
    rc, _, out = run_main(monkeypatch, tmp_path, data, ["--as-of", "2026-04-30"])
    assert rc == 1 and not out.exists()
    err = capsys.readouterr().err
    assert "SPY" in err and "2026-04-30" in err and "not found" in err
    assert "Traceback" not in err


@pytest.mark.parametrize("historical", [False, True])
def test_aligned_sessions_use_the_normal_policy(monkeypatch, tmp_path, historical):
    data = histories("SPY" if historical else None)
    day = "2026-04-29" if historical else "2026-04-30"
    args = ["--as-of", day] if historical else []
    data["QQQ"][int(historical)]["date"] += " 00:00:00"
    rc, _, out = run_main(monkeypatch, tmp_path, data, args)
    assert rc == 0
    report, _ = read_report(out)
    assert report["audit"]["audit_flags"] == []
    state = report["market_distribution_state"]
    assert state["as_of"] == day
    assert state["overall_risk_level"] == ("NORMAL" if historical else "HIGH")
    assert state["index_results"][1]["d5_count"] == (1 if historical else 2)
    assert report["portfolio_action"]["target_exposure_pct"] == (100 if historical else 50)


@pytest.mark.parametrize("instrument,target", [("TQQQ", 25), ("QQQ", 50)])
@pytest.mark.parametrize("offset", [-5, 0, 5])
def test_severe_hedge_survives_no_adds(instrument, target, offset):
    from exposure_policy import generate_portfolio_action
    from ibd_monitor import _block_adds

    action = generate_portfolio_action("SEVERE", instrument, target + offset, 10)
    original = action.recommended_action
    _block_adds(action, [], mismatched=True, incomplete=False)
    assert action.recommended_action == original
    assert action.target_exposure_pct == min(target, target + offset)
    assert action.exposure_delta_pct == min(0, -offset)
