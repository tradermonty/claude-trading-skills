"""evaluation_coverage for the CANSLIM screener (#923, the #711 rollout's second step).

main() runs on a fake FMP session that serves the market data (^GSPC, ^VIX) and
answers every stock request the same way, so the report must say how many of
the requested symbols were evaluated instead of reading like a quiet day.
"""

import importlib.util
import json
from datetime import date, timedelta
from pathlib import Path

import fmp_client
import pytest
import screen_canslim

SCRIPTS = Path(__file__).resolve().parents[1]
SYMBOLS = [f"S{i:03d}" for i in range(20)]
MARKET = ("^GSPC", "^VIX")


def _contract():
    spec = importlib.util.spec_from_file_location(
        "canslim_cov_contract", SCRIPTS / "evaluation_coverage.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _bars():
    rows, d = [], date.today()
    while len(rows) < 300:
        d -= timedelta(days=1)
        if d.weekday() < 5:
            rows.append(
                {
                    "symbol": "^GSPC",
                    "date": d.isoformat(),
                    "open": 5000,
                    "high": 5010,
                    "low": 4990,
                    "close": 5000 + len(rows) % 7,
                    "volume": 1_000_000,
                }
            )
    return rows


class _Resp:
    def __init__(self, payload=None, status=200, text=""):
        self.payload, self.status_code, self.text = payload, status, text

    def json(self):
        return self.payload


class _Session:
    def __init__(self, stock_answer):
        self.headers = {}
        self.stock_calls = 0
        self._stock_answer = stock_answer
        self._bars = _bars()

    def get(self, url, params=None, timeout=None):
        blob = url + " " + json.dumps(params or {})
        if any(m in blob for m in MARKET):
            if "quote" in url:
                return _Resp(
                    [
                        {
                            "symbol": "^GSPC",
                            "price": 5000.0,
                            "changesPercentage": 0.4,
                            "change": 20,
                            "yearHigh": 5100,
                            "yearLow": 4100,
                            "priceAvg50": 4950,
                            "priceAvg200": 4800,
                            "volume": 1,
                        }
                    ]
                )
            return _Resp(self._bars)
        self.stock_calls += 1
        return self._stock_answer(url, blob)

    def close(self):
        pass


def _run(monkeypatch, tmp_path, stock_answer):
    session = _Session(stock_answer)
    monkeypatch.setattr(fmp_client.requests, "Session", lambda: session)
    monkeypatch.setattr(fmp_client.time, "sleep", lambda _s: None)
    monkeypatch.setattr(
        "sys.argv",
        [
            "screen_canslim.py",
            "--api-key",
            "k",
            "--output-dir",
            str(tmp_path),
            "--max-candidates",
            str(len(SYMBOLS)),
            "--universe",
            *SYMBOLS,
        ],
    )
    try:
        screen_canslim.main()
    except SystemExit as exc:
        assert exc.code in (0, None), f"main() exited {exc.code}"
    (js,) = tmp_path.glob("*.json")
    (md,) = tmp_path.glob("*.md")
    return json.loads(js.read_text()), md.read_text(), session


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (lambda *_: _Resp(status=402, text="Restricted Endpoint"), "plan_gated"),
        (lambda *_: _Resp([]), "missing_data"),
        (lambda *_: _Resp(status=500, text="boom"), "provider_error"),
    ],
)
def test_all_stock_fetches_fail_is_not_evaluable(monkeypatch, tmp_path, answer, reason):
    payload, md, _ = _run(monkeypatch, tmp_path, answer)
    coverage = payload["evaluation_coverage"]
    assert _contract().validate_evaluation_coverage(coverage) == []
    assert coverage["verdict"] == "not_evaluable"
    assert coverage["universe_size"] == len(SYMBOLS)
    assert coverage["not_evaluated_reasons"] == {reason: len(SYMBOLS)}
    assert "**Evaluation coverage:** 0/20 evaluated (not_evaluable)" in md
    assert f"**Not evaluated:** {reason}: 20." in md
    assert "**Result undetermined**" in md


def test_daily_limit_stop_counts_every_unfetched_symbol_as_rate_limited(monkeypatch, tmp_path):
    payload, md, session = _run(monkeypatch, tmp_path, lambda *_: _Resp(status=429))
    coverage = payload["evaluation_coverage"]
    assert _contract().validate_evaluation_coverage(coverage) == []
    assert coverage["not_evaluated_reasons"] == {"rate_limited": len(SYMBOLS)}
    assert session.stock_calls < len(SYMBOLS)  # the client stopped asking
    assert "**Not evaluated:** rate_limited: 20." in md


def _analyze_first(n, monkeypatch):
    """The first n symbols reach a ranking; the rest go through the real analysis."""
    from test_canslim_coverage import make_result

    real = screen_canslim.analyze_stock

    def fake(symbol, *args, **kwargs):
        if symbol in SYMBOLS[:n]:
            return make_result(symbol)
        return real(symbol, *args, **kwargs)

    monkeypatch.setattr(screen_canslim, "analyze_stock", fake)


def test_some_stocks_plan_gated_is_partial_and_undetermined(monkeypatch, tmp_path):
    _analyze_first(5, monkeypatch)
    payload, md, _ = _run(monkeypatch, tmp_path, lambda *_: _Resp(status=402, text="Restricted"))
    coverage = payload["evaluation_coverage"]
    assert _contract().validate_evaluation_coverage(coverage) == []
    assert (coverage["evaluated"], coverage["verdict"]) == (5, "partial")
    assert coverage["not_evaluated_reasons"] == {"plan_gated": 15}
    assert "**Evaluation coverage:** 5/20 evaluated (partial)" in md
    assert "**Result undetermined**" in md


def test_every_stock_ranked_is_complete_with_no_caveat(monkeypatch, tmp_path):
    _analyze_first(len(SYMBOLS), monkeypatch)
    payload, md, _ = _run(monkeypatch, tmp_path, lambda *_: _Resp(status=402))
    coverage = payload["evaluation_coverage"]
    assert (coverage["evaluated"], coverage["verdict"]) == (20, "complete")
    assert coverage["not_evaluated_reasons"] == {}
    assert "**Evaluation coverage:** 20/20 evaluated (complete)" in md
    assert "Not evaluated" not in md and "undetermined" not in md


def test_a_reason_is_never_carried_over_from_the_previous_symbol(monkeypatch, tmp_path):
    """S001's empty profile must read missing_data, not S000's plan_gated."""

    def answer(url, blob):
        if '"S001"' in blob or "/S001" in url:
            return _Resp([])
        return _Resp(status=402, text="Restricted")

    payload, _, _ = _run(monkeypatch, tmp_path, answer)
    assert payload["evaluation_coverage"]["not_evaluated_reasons"] == {
        "missing_data": 1,
        "plan_gated": 19,
    }
