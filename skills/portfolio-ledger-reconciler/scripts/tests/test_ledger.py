"""Verify each independently hand-worked close and key accounting boundaries."""

import json
from decimal import Decimal
from pathlib import Path

import pytest
import reconcile_ledger as cli

ASSETS = Path(__file__).resolve().parents[2] / "assets"


@pytest.mark.parametrize("name", ["demo", "execution"])
def test_worked_example(name, tmp_path):
    out = tmp_path / "reports"
    expected = json.loads((ASSETS / "expected.json").read_text())[name]
    assert cli.main(["--manifest", str(ASSETS / (name + ".json")), "--output-dir", str(out)]) == 0
    report = json.loads((out / "report.json").read_text())
    assert report["status"] == expected["status"] == "MATCH"
    assert report["findings"] == []
    assert report["first_divergence"] is None
    assert "MATCH" in (out / "report.md").read_text()
    days = json.loads((out / "ledger.json").read_text())["days"]
    for key in ("nav", "investment_pnl", "spendable_cash"):
        assert [Decimal(row[key]) if row[key] is not None else None for row in days] == expected[
            key
        ]


@pytest.fixture
def demo():
    return json.loads((ASSETS / "demo.json").read_text())


def event_named(demo, eid):
    return next(e for e in demo["events"] if e["id"] == eid)


def run(tmp_path, data):
    path = tmp_path / "study.json"
    path.write_text(json.dumps(data))
    return cli.reconcile(cli.load(path))


def test_settlement_split_payment_and_flow(demo, tmp_path):
    ledger, report = run(tmp_path, demo)
    rows = ledger["days"]
    buy, split, income, sold, paid, deposit, reverse, cash = rows[1:9]
    assert buy["settled_cash"] == 400 and buy["pending_obligations"] == 201
    assert split["settled_cash"] == 199 and split["pending_obligations"] == 0
    assert buy["nav"] == split["nav"] == 499
    assert split["positions"] == {"DEMO": 6}
    assert income["dividend_receivable"] == sold["dividend_receivable"] == 6
    assert sold["positions"] == {"DEMO": 2}
    assert sold["pending_proceeds"] == 195 and sold["spendable_cash"] == 199
    assert paid["pending_proceeds"] == paid["dividend_receivable"] == 0
    assert paid["settled_cash"] == 400 and paid["nav"] == sold["nav"]
    assert set(paid["event_ids"]) == {"pay-six", "div-six", "sell-four"}
    assert deposit["external_flow"] == 100 and deposit["investment_pnl"] == 0
    assert reverse["positions"] == {} and reverse["fractions"] == {"DEMO": Decimal("0.5")}
    assert reverse["market_value"] == 98 and reverse["nav"] == deposit["nav"] == cash["nav"]
    assert cash["fractions"] == {} and cash["settled_cash"] == 598
    assert rows[-1]["fees"] == 2
    assert report["reconstructed_days"] == report["scheduled_days"] == 10


def test_wrong_shares_at_unchanged_nav_and_fee_omission_are_both_reported(demo, tmp_path):
    demo["days"][4]["snapshot"]["positions"]["DEMO"] = 3
    demo["events"].pop()
    ledger, report = run(tmp_path, demo)
    assert report["status"] == "MISMATCH"
    first = report["first_divergence"]
    assert first["date"] == "2025-02-07"
    assert first["field"] == "positions.DEMO"
    assert first["expected"] == 2 and first["recorded"] == 3 and first["difference"] == 1
    assert "sell-four" in first["event_ids"]
    assert ledger["days"][4]["positions"]["DEMO"] == 2
    fee = report["findings"][-1]
    assert fee["field"] == "nav" and fee["date"] == "2025-02-14"
    assert fee["event_ids"] == []
    assert fee["expected"] == 598 and fee["recorded"] == 596 and fee["difference"] == -2
    assert demo["days"][4]["snapshot"]["positions"]["DEMO"] == 3


def test_fee_must_be_explicit_and_not_counted_twice(demo, tmp_path):
    del demo["events"][0]["fees"]
    ledger, report = run(tmp_path, demo)
    assert len(ledger["days"]) == 1
    assert report["first_finding"]["code"] == "missing_event_field"
    assert report["first_finding"]["field"] == "fees"
    demo["events"][0]["fees"] = 0
    demo["days"][1]["snapshot"]["fees"] = 1
    ledger, report = run(tmp_path, demo)
    codes = [f["field"] for f in report["findings"] if f["date"] == "2025-02-04"]
    assert codes == ["pending_obligations", "spendable_cash", "nav", "fees"]
    assert ledger["days"][1]["fees"] == 0


@pytest.mark.parametrize("use_pending", ["sale", "obligation"])
def test_cannot_fund_purchases_with_unsettled_sales_or_committed_cash(demo, tmp_path, use_pending):
    day = "2025-02-07" if use_pending == "sale" else "2025-02-04"
    demo["events"].append(
        dict(demo["events"][0], id="extra", date=day, settlement_date=day, fees=0, sequence=2)
    )
    _, report = run(tmp_path, demo)
    finding = report["first_finding"]
    assert finding["date"] == day and finding["code"] == "insufficient_settled_cash"
    assert finding["expected"] == 200 and finding["recorded"] == 199
    assert finding["difference"] == -1 and "extra" in finding["event_ids"]
    assert report["status"] == "UNVERIFIED"


@pytest.mark.parametrize(
    ("event", "code"),
    [
        ({"type": "merger"}, "unsupported_event"),
        ({"extra": 1}, "unsupported_field"),
        ({"fees": None}, "missing_event_field"),
        ({"side": "sell"}, "insufficient_units"),
        ({"settlement_date": "2025-02-08"}, "missing_calendar_date"),
    ],
)
def test_invalid_event_never_generates_a_matched_close(demo, tmp_path, event, code):
    demo["events"][0].update(event)
    ledger, report = run(tmp_path, demo)
    assert report["status"] == "UNVERIFIED"
    assert report["first_finding"]["code"] == code
    assert len(ledger["days"]) == 1


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({}, "duplicate_id"),
        ({"quantity": 1}, "conflicting_id"),
        ({"id": "other"}, "ambiguous_order"),
    ],
)
def test_duplicate_or_conflicting_fill_is_not_replayed(demo, tmp_path, change, code):
    demo["events"].append(dict(demo["events"][0], **change))
    _, report = run(tmp_path, demo)
    assert report["first_finding"]["code"] == code
    assert report["reconstructed_days"] == 1


@pytest.mark.parametrize("payment", ["pay-six", "pay-half"])
def test_missing_and_duplicate_payments(demo, tmp_path, payment):
    events = demo["events"]
    original = next(e for e in events if e["id"] == payment)
    events.remove(original)
    ledger, report = run(tmp_path, demo)
    issue = report["first_finding"]
    assert issue["code"] == "missing_payment" and issue["date"] == original["date"]
    assert original["source_id"] in issue["event_ids"]
    assert ledger["days"][-1]["date"] < original["date"]
    events.extend([original, dict(original, id="second")])
    _, report = run(tmp_path, demo)
    assert report["first_finding"]["code"] == "unknown_or_paid_claim"


def test_dividend_not_recomputed_from_reduced_holdings(demo, tmp_path):
    demo["events"][4]["amount"] = 2
    _, report = run(tmp_path, demo)
    issue = report["first_finding"]
    assert issue["code"] == "payment_mismatch" and issue["difference"] == -4
    assert issue["event_ids"] == ["div-six", "pay-six"]


def test_missing_fraction_price_does_not_imply_zero_or_invent_profit(demo, tmp_path):
    del demo["days"][7]["marks"]["DEMO"]
    ledger, report = run(tmp_path, demo)
    assert report["status"] == "UNVERIFIED"
    issue = report["first_finding"]
    assert issue["code"] == "missing_mark" and issue["field"] == "marks.DEMO"
    assert "reverse-four" in issue["event_ids"]
    rows = ledger["days"]
    assert rows[7]["nav"] is rows[7]["market_value"] is rows[7]["investment_pnl"] is None
    assert rows[8]["nav"] == 598 and rows[8]["investment_pnl"] is None
    assert report["first_divergence"] is None


def test_no_snapshot_cannot_hide_later_numeric_discrepancies(demo, tmp_path):
    del demo["days"][1]["snapshot"]
    del demo["days"][2]["snapshot"]["fractions"]
    demo["days"][3]["snapshot"]["nav"] = 499.01
    _, report = run(tmp_path, demo)
    assert report["status"] == "UNVERIFIED"
    assert [i["code"] for i in report["findings"]] == [
        "missing_snapshot",
        "missing_snapshot_field",
        "difference",
    ]
    assert report["first_divergence"]["difference"] == Decimal("0.01")


def test_replay_is_deterministic_and_independent_of_event_array_order(tmp_path, demo):
    a = run(tmp_path, demo)
    assert a == run(tmp_path, demo)
    demo["events"].reverse()
    b = run(tmp_path, demo)
    assert a[0]["days"] == b[0]["days"]
    assert a[1]["findings"] == b[1]["findings"] == []
    assert a[1]["manifest_sha256"] != b[1]["manifest_sha256"]


def test_open_claims_can_extend_beyond_the_last_close(demo, tmp_path):
    demo["days"] = demo["days"][:5]
    demo["events"] = demo["events"][:4]
    ledger, report = run(tmp_path, demo)
    assert report["status"] == "MATCH"
    assert ledger["days"][-1]["dividend_receivable"] == 6
    assert ledger["days"][-1]["pending_proceeds"] == 195


def test_partial_sale_cannot_hide_entitlement_provenance(demo, tmp_path):
    demo["days"][4]["snapshot"]["dividend_receivable"] = 0
    _, report = run(tmp_path, demo)
    assert report["first_divergence"]["event_ids"] == ["div-six"]


def test_reverse_split_uses_full_ratio_for_money(demo, tmp_path):
    demo["days"] = demo["days"][:2]
    first, second = demo["days"]
    first["marks"] = {"DEMO": 100.015}
    first["snapshot"].update(market_value=100.02, nav=500.02)
    second["marks"] = {"DEMO": 300.045}
    second["snapshot"] = dict(first["snapshot"], positions={}, fractions={"DEMO": 0.33333333})
    demo["events"] = [dict(event_named(demo, "reverse-four"), date=second["date"], denominator=3)]
    ledger, report = run(tmp_path, demo)
    assert report["status"] == "MATCH"
    assert ledger["days"][1]["investment_pnl"] == 0


@pytest.mark.parametrize(
    ("price", "fee", "cash", "code"),
    [
        (0.004, 0, 0, "subcent_notional"),
        (1.005, 0.005, 1, "insufficient_settled_cash"),
    ],
)
def test_cannot_round_away_costs(demo, tmp_path, price, fee, cash, code):
    demo["opening"]["settled_cash"] = cash
    demo["events"][0].update(price=price, quantity=1, fees=fee)
    demo["days"][0]["snapshot"].update(settled_cash=cash, spendable_cash=cash, nav=cash + 100)
    _, report = run(tmp_path, demo)
    assert report["first_finding"]["code"] == code


def test_one_cent_funding_and_same_day_order(demo, tmp_path):
    demo["days"] = demo["days"][:2]
    day = demo["days"][1]
    sale = dict(
        demo["events"][0],
        id="sale",
        side="sell",
        quantity=1,
        price=100,
        fees=0,
        settlement_date=day["date"],
    )
    buy = dict(sale, id="buy", side="buy", price=500, sequence=2)
    demo["events"] = [buy, sale]
    day["snapshot"].update(
        settled_cash=0,
        pending_obligations=0,
        positions={"DEMO": 1},
        spendable_cash=0,
        market_value=100,
        nav=100,
    )
    ledger, report = run(tmp_path, demo)
    assert report["status"] == "MATCH"
    assert ledger["days"][-1]["event_ids"] == ["sale", "buy"]
    buy["fees"] = 0.01
    _, report = run(tmp_path, demo)
    assert report["first_finding"]["difference"] == Decimal("-0.01")


@pytest.mark.parametrize(
    ("eid", "updates", "expected"),
    [
        ("reverse-four", {"denominator": 1000000000}, "unrepresentable_fraction"),
        ("reverse-four", {"instrument": "ABSENT"}, "no_eligible_units"),
        ("pay-six", {"date": "2025-02-07"}, "invalid_payment"),
        ("div-six", {"per_share": 0.000001}, "zero_entitlement"),
        ("sell-four", {"fees": 197}, "fees_exceed_proceeds"),
        ("pay-half", {"type": "dividend_payment"}, "invalid_payment"),
    ],
)
def test_unverifiable_records(demo, tmp_path, eid, updates, expected):
    event_named(demo, eid).update(updates)
    _, report = run(tmp_path, demo)
    assert report["status"] == "UNVERIFIED" and report["first_finding"]["code"] == expected


def test_fraction_cannot_be_discarded_by_a_second_action(demo, tmp_path):
    demo["events"].append(dict(demo["events"][1], id="another", date="2025-02-13"))
    _, report = run(tmp_path, demo)
    assert report["first_finding"]["code"] == "unsupported_overlapping_action"
    demo["events"].pop()
    del event_named(demo, "reverse-four")["payment_date"]
    _, report = run(tmp_path, demo)
    assert report["first_finding"]["field"] == "payment_date"


def test_payment_after_reverse_split_never_uses_mark_as_cash(demo, tmp_path):
    event_named(demo, "pay-half")["amount"] = 97
    ledger, report = run(tmp_path, demo)
    assert report["status"] == "MISMATCH"
    assert ledger["days"][8]["investment_pnl"] == -1
    assert report["first_divergence"]["event_ids"] == ["pay-half", "reverse-four"]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("currency", "usd"),
        ("schema", "portfolio_ledger/2"),
        ("cash_policy", "margin"),
        ("price_basis", "dividend_adjusted"),
        ("opening", {"settled_cash": True, "positions": {}}),
        ("days", []),
        ("events", None),
        ("unexpected", 1),
    ],
)
def test_invalid_inputs_leave_no_partial_report(demo, tmp_path, field, value, capsys):
    demo[field] = value
    path = tmp_path / "in.json"
    path.write_text(json.dumps(demo))
    out = tmp_path / "out"
    assert cli.main(["--manifest", str(path), "--output-dir", str(out)]) == 2
    assert capsys.readouterr().err
    assert not out.exists()


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("quantity", True),
        ("quantity", 0),
        ("quantity", 0.000000001),
        ("price", float("nan")),
        ("fees", -1),
        ("id", "event|a"),
        ("sequence", 0),
        ("settlement_date", "2025-01-31"),
        ("instrument", "invalid/path"),
        ("date", "2025-02-01"),
        ("side", "short"),
    ],
)
def test_malformed_event(demo, tmp_path, key, value):
    demo["events"][0][key] = value
    with pytest.raises(ValueError):
        run(tmp_path, demo)


def test_duplicate_json_keys_rejected(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text('{"events":[],"events":[]}')
    with pytest.raises(ValueError, match="duplicate JSON"):
        cli.load(path)


def test_cli_records_first_gap_and_prevents_overwrite(demo, tmp_path, capsys):
    demo["events"].pop()
    path = tmp_path / "in.json"
    path.write_text(json.dumps(demo))
    original = path.read_bytes()
    out = tmp_path / "review"
    args = ["--manifest", str(path), "--output-dir", str(out)]
    assert cli.main(args) == 1
    md = (out / "report.md").read_bytes()
    assert b"settled_cash" in md and b"2025-02-14" in md
    assert b"598" in md and b"596" in md
    assert cli.main(args) == 2
    assert "new output directory" in capsys.readouterr().err
    assert md == (out / "report.md").read_bytes() and path.read_bytes() == original


def test_staged_files_removed_if_second_write_fails(tmp_path, monkeypatch, capsys):
    write = Path.write_bytes

    def fail_report(path, data):
        if path.name == "report.json":
            raise OSError("private directory")
        return write(path, data)

    monkeypatch.setattr(Path, "write_bytes", fail_report)
    out = tmp_path / "out"
    assert cli.main(["--manifest", str(ASSETS / "demo.json"), "--output-dir", str(out)]) == 2
    assert "private directory" not in capsys.readouterr().err
    assert not list(tmp_path.iterdir())


def test_per_instrument_valuation_differences_cannot_offset(demo, tmp_path):
    demo["opening"]["positions"]["SECOND"] = 2
    demo["days"] = demo["days"][:1]
    demo["events"] = []
    day = demo["days"][0]
    day["marks"]["SECOND"] = 25
    day["snapshot"].update(
        positions={"DEMO": 1, "SECOND": 2},
        market_value=150,
        nav=550,
        market_values={"DEMO": 99, "SECOND": 51},
    )
    _, report = run(tmp_path, demo)
    assert [f["field"] for f in report["findings"]] == [
        "market_values.DEMO",
        "market_values.SECOND",
    ]
    assert [f["difference"] for f in report["findings"]] == [-1, 1]
    day["marks"]["SECOND"] = None
    _, report = run(tmp_path, demo)
    assert report["status"] == "UNVERIFIED"
    assert report["first_finding"]["code"] == "missing_mark"
    assert report["first_divergence"]["field"] == "market_values.DEMO"


def test_negative_flows_are_not_investment_losses(demo, tmp_path):
    demo["events"] = [dict(event_named(demo, "deposit"), amount=-10, date="2025-02-04")]
    demo["days"] = demo["days"][:2]
    demo["days"][1]["snapshot"] = dict(
        demo["days"][0]["snapshot"], settled_cash=390, spendable_cash=390, nav=490
    )
    ledger, report = run(tmp_path, demo)
    assert report["status"] == "MATCH" and ledger["days"][1]["investment_pnl"] == 0


def test_outstanding_buy_provenance_survives_later_events(demo, tmp_path):
    demo["events"][0]["settlement_date"] = "2025-02-10"
    _, report = run(tmp_path, demo)
    issue = next(
        f
        for f in report["findings"]
        if f["field"] == "pending_obligations" and f["date"] == "2025-02-07"
    )
    assert issue["event_ids"] == ["buy-two"]


def test_fractional_fill_and_exact_eight_place_difference(demo, tmp_path):
    demo["days"] = demo["days"][:2]
    day = demo["days"][1]
    demo["events"] = [dict(demo["events"][0], quantity=0.125, fees=0)]
    day["snapshot"].update(
        pending_obligations=12.50,
        spendable_cash=387.50,
        positions={"DEMO": 1.12500001},
        market_value=112.5,
        nav=500,
    )
    _, report = run(tmp_path, demo)
    assert len(report["findings"]) == 1
    assert report["first_divergence"]["difference"] == Decimal("0.00000001")
