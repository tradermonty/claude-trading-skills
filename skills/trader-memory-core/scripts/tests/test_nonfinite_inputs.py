"""Issue #496: non-finite input is refused, and stored MAE/MFE survive a postmortem."""

import json

import pytest
import thesis_ingest
import thesis_review
import thesis_store as store

NON_FINITE = [float("nan"), float("inf"), float("-inf")]
HUGE = pytest.param(10**400, id="huge-int")
DAY1, DAY2 = "2026-03-02T00:00:00+00:00", "2026-04-01T00:00:00+00:00"


def register(state, **extra):
    return store.register(
        state,
        {
            "ticker": "AAPL",
            "thesis_type": "dividend_income",
            "thesis_statement": "Non-finite input checks",
            "origin": {"skill": "test", "output_file": "test.json"},
            "_source_date": "2026-03-01",
            **extra,
        },
    )


def snapshot(state):
    return {p.name: p.read_bytes() for p in state.iterdir()}


def write_report(tmp_path, **changes):
    report = {
        "mode": "shares",
        "parameters": {"entry_price": 150, "stop_price": 140},
        "final_recommended_shares": 10,
        "final_position_value": 1500,
        "final_risk_dollars": 100,
        "final_risk_pct": 0.01,
        **changes,
    }
    path = tmp_path / "position.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    return str(path)


# -- Position reports ----------------------------------------------------------


@pytest.mark.parametrize("bad", [*NON_FINITE, HUGE])
@pytest.mark.parametrize("field", ["final_position_value", "final_risk_dollars", "final_risk_pct"])
def test_attach_refuses_non_finite_sizing_values(tmp_path, field, bad):
    state = tmp_path / "state"
    tid = register(state)
    before = snapshot(state)
    with pytest.raises(ValueError, match=f"{field} must be a finite number"):
        store.attach_position(state, tid, write_report(tmp_path, **{field: bad}))
    assert snapshot(state) == before


@pytest.mark.parametrize("bad", NON_FINITE)
def test_attach_refuses_non_finite_values_anywhere_in_the_report(tmp_path, bad):
    state = tmp_path / "state"
    tid = register(state)
    before = snapshot(state)
    report = write_report(tmp_path, calculations={"fixed_fractional": {"risk_per_share": bad}})
    with pytest.raises(ValueError, match="NaN or Infinity"):
        store.attach_position(state, tid, report)
    assert snapshot(state) == before


@pytest.mark.parametrize("value", [0, 12.5])
def test_attach_keeps_finite_sizing_values(tmp_path, value):
    state = tmp_path / "state"
    tid = register(state)
    thesis = store.attach_position(state, tid, write_report(tmp_path, final_risk_dollars=value))
    assert thesis["position"]["risk_dollars"] == value


# -- Planned prices ------------------------------------------------------------


@pytest.mark.parametrize("bad", [*NON_FINITE, HUGE])
@pytest.mark.parametrize(
    ("section", "field"),
    [
        ("entry", "target_price"),
        ("exit", "stop_loss"),
        ("exit", "stop_loss_pct"),
        ("exit", "take_profit"),
        ("exit", "take_profit_rr"),
    ],
)
def test_register_and_update_refuse_non_finite_plan_values(tmp_path, section, field, bad):
    state = tmp_path / "state"
    with pytest.raises(ValueError, match=f"{section}.{field} must be a finite number"):
        register(state, **{section: {field: bad}})
    tid = register(state)
    before = snapshot(state)
    with pytest.raises(ValueError, match=f"{section}.{field} must be a finite number"):
        store.update(state, tid, {section: {field: bad}})
    assert snapshot(state) == before


def test_ingest_skips_a_record_with_a_non_finite_target(tmp_path):
    state = tmp_path / "state"
    source = tmp_path / "manual.json"
    record = {
        "ticker": "AAPL",
        "thesis_type": "dividend_income",
        "thesis_statement": "Bad target",
        "take_profit": float("nan"),
    }
    good = {**record, "ticker": "MSFT", "take_profit": 200}
    source.write_text(json.dumps([record, good]), encoding="utf-8")
    ids = thesis_ingest.ingest("manual", str(source), str(state))
    assert [store.get(state, tid)["ticker"] for tid in ids] == ["MSFT"]


def test_bulk_csv_with_a_non_finite_target_registers_nothing(tmp_path):
    state = tmp_path / "state"
    source = tmp_path / "manual.csv"
    source.write_text(
        "ticker,thesis_type,thesis_statement,take_profit\n"
        "MSFT,dividend_income,Good,200\n"
        "AAPL,dividend_income,Bad,nan\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="row 3.*take_profit must be a finite number"):
        thesis_ingest.ingest_bulk_csv("manual", str(source), str(state))
    assert not list(state.glob("th_*.yaml"))


def test_a_stored_non_finite_plan_value_does_not_block_closing(tmp_path):
    """Records written before this check must stay closable and correctable."""
    state = tmp_path / "state"
    tid = register(state)
    store.transition(state, tid, "ENTRY_READY", "ok", event_date=DAY1)
    store.open_position(state, tid, 100.0, DAY1, shares=10, event_date=DAY1)
    thesis = store.get(state, tid)
    thesis["exit"]["take_profit"] = float("nan")
    store._save_thesis(state, thesis)
    assert store.close(state, tid, "manual", 110.0, DAY2)["outcome"]["pnl_dollars"] == 100.0
    fixed = store.update(state, tid, {"exit": {"take_profit": 120.0}})
    assert fixed["exit"]["take_profit"] == 120.0


# -- Postmortem MAE/MFE --------------------------------------------------------


class Prices:
    def __init__(self, *closes, error=None):
        self.closes, self.error = closes, error

    def get_daily_closes(self, ticker, from_date, to_date):
        if self.error:
            raise self.error
        return [{"date": from_date, "close": close} for close in self.closes]


def closed_with_excursions(state):
    tid = register(state)
    store.transition(state, tid, "ENTRY_READY", "ok", event_date=DAY1)
    store.open_position(state, tid, 100.0, DAY1, shares=10, event_date=DAY1)
    store.close(state, tid, "manual", 110.0, DAY2)
    thesis_review.generate_postmortem(tid, str(state), price_adapter=Prices(90.0, 120.0))
    return tid


@pytest.mark.parametrize(
    "adapter",
    [None, Prices(), Prices(error=RuntimeError("offline"))],
    ids=["no-adapter", "no-prices", "fetch-failed"],
)
def test_postmortem_without_prices_keeps_stored_excursions(tmp_path, adapter):
    state = tmp_path / "theses"
    tid = closed_with_excursions(state)
    before = snapshot(state)
    path = thesis_review.generate_postmortem(tid, str(state), price_adapter=adapter)
    assert snapshot(state) == before
    outcome = store.get(state, tid)["outcome"]
    assert (outcome["mae_pct"], outcome["mfe_pct"]) == (-10.0, 20.0)
    assert outcome["mae_mfe_source"] == "fmp_eod"
    with open(path, encoding="utf-8") as f:
        text = f.read()
    assert "| MAE (%) | -10.0% |" in text
    assert "| MFE (%) | 20.0% |" in text


def test_postmortem_with_prices_still_refreshes_excursions(tmp_path):
    state = tmp_path / "theses"
    tid = closed_with_excursions(state)
    thesis_review.generate_postmortem(tid, str(state), price_adapter=Prices(80.0, 130.0))
    outcome = store.get(state, tid)["outcome"]
    assert (outcome["mae_pct"], outcome["mfe_pct"]) == (-20.0, 30.0)
