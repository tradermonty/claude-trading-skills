"""Capital limits and marks use the same symbol and sector identities."""

from pathlib import Path

import pytest
from aps_inputs import load_study, read_signals
from aps_replay import replay

EXAMPLE = Path(__file__).resolve().parents[2] / "assets" / "example"


def pair(symbol, sector):
    return {
        "signals.csv": (
            "signal_id,symbol,sector,decision_at,priority,blocked,entry,stop,strength,strength_at\n"
            "A,AAA,tech,2024-01-02T15:00:00Z,1,0,100,95,,\n"
            f"a,{symbol},{sector},2024-01-02T15:00:00Z,2,0,100,95,,\n"
        ).encode(),
        "outcomes.csv": (
            b"signal_id,exit_at,exit_price,label_at\n"
            b"A,2024-01-03T16:00:00Z,100,2024-01-03T16:01:00Z\n"
            b"a,2024-01-02T19:00:00Z,100,2024-01-02T19:01:00Z\n"
        ),
    }


@pytest.mark.parametrize(("symbol", "limit"), [("aaa", "position"), ("BBB", "sector")])
def test_case_aliases_share_cap_but_signal_ids_remain_distinct(symbol, limit):
    config = load_study(EXAMPLE)[0]["config"]
    config.update(fee_per_share=0, slippage_bps=0)
    config[f"max_{limit}_pct"] = 10
    signals = read_signals(pair(symbol, "TECH"), config)
    days = config["sessions"][:2]
    orders, daily = replay(signals, days, {(days[0], "AAA"): 100}, config, {"A": 1, "a": 1})
    assert [(r["signal_id"], r["shares"]) for r in orders] == [("A", 100), ("a", 0)]
    assert orders[1]["binding_constraint"] == limit
    assert daily[0]["peak_exposure_pct"] == 10


def test_conflicting_sectors_for_aliases_are_rejected():
    with pytest.raises(ValueError, match="conflicting sector"):
        read_signals(pair("aAa", "finance"), load_study(EXAMPLE)[0]["config"])


def test_overnight_mark_uses_symbol_identity_and_rejects_duplicates(tmp_path):
    for name in ("study.json", "reference.csv"):
        (tmp_path / name).write_bytes((EXAMPLE / name).read_bytes())
    for name, content in pair("aAa", "Tech").items():
        (tmp_path / name).write_bytes(content)
    prices = tmp_path / "marks.csv"
    header = "date,symbol,close\n"
    prices.write_text(header + "2024-01-02,AaA,96\n", encoding="utf-8")
    _, signals, marks, _ = load_study(tmp_path)
    assert {(s["symbol"], s["sector"]) for s in signals} == {("AAA", "TECH")}
    assert marks == {("2024-01-02", "AAA"): 96}
    prices.write_text(header + "2024-01-02,AAA,96\n2024-01-02,aaa,97\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate mark"):
        load_study(tmp_path)
    # Validate the raw identifier before Unicode uppercasing can map it to ASCII.
    prices.write_text(header + "2024-01-02,AAA,96\n2024-01-02,ß,97\n", encoding="utf-8")
    with pytest.raises(ValueError, match="invalid symbol"):
        load_study(tmp_path)
