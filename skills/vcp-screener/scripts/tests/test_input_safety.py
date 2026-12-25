"""Untrusted provider data, API keys and redirects must not corrupt a run (issue #496).

Offline: a fake session serves FMP responses, except the redirect test, which uses two
loopback HTTP servers.
"""

import http.server
import json
import sys
import threading
from datetime import date, timedelta
from types import SimpleNamespace

import eval_minervini_recall
import fmp_client
import pytest
import screen_vcp
import us_universe
from coverage_client import CoverageFMPClient, history_problem, quote_problem

NEWEST = date(2026, 11, 13)
KEY = "fictional-key"  # pragma: allowlist secret


def bars(count=260, newest=NEWEST, close=100.0, step=0.1):
    """Newest-first calendar-day bars in a steady advance."""
    return [
        {
            "date": (newest - timedelta(days=i)).isoformat(),
            "open": close - i * step,
            "high": close + 2 - i * step,
            "low": close - 2 - i * step,
            "close": close - i * step,
            "volume": 500000,
        }
        for i in range(count)
    ]


def quote(symbol, **extra):
    return {
        "symbol": symbol,
        "price": 100,
        "yearHigh": 105,
        "yearLow": 50,
        "volume": 500000,
        **extra,
    }


class FakeSession:
    """Serve stable endpoints from dictionaries; legacy endpoints return no rows."""

    def __init__(self, quotes=(), histories=None, sp500=None, screener=None):
        self.headers = {}
        self.quotes, self.histories = list(quotes), histories or {}
        self.sp500, self.screener = sp500, screener
        self.requested = []

    def get(self, url, params=None, timeout=None, allow_redirects=True):
        assert allow_redirects is False
        symbol = (params or {}).get("symbol", "")
        self.requested.append((url, symbol))
        if "/stable/" not in url:
            return SimpleNamespace(status_code=200, text="", json=list)
        if url.endswith("/quote"):
            payload = self.quotes
        elif "historical-price" in url:
            payload = self.histories.get(symbol, [])
        elif "sp500" in url:
            payload = self.sp500
        else:
            payload = self.screener
        return SimpleNamespace(status_code=200, text="", json=lambda: payload)

    def symbols(self):
        return {s for _, joined in self.requested for s in joined.split(",") if s}


@pytest.fixture
def screen(monkeypatch, tmp_path, capsys):
    """Run the real CLI on the real client; return (exit code, JSON, Markdown, stderr)."""
    monkeypatch.setattr(fmp_client.FMPClient, "RATE_LIMIT_DELAY", 0)

    def run(session, *argv, main=None):
        real_init = CoverageFMPClient.__init__

        def init(self, *args, **kwargs):
            real_init(self, *args, **kwargs)
            self.session = session

        with monkeypatch.context() as patch:
            patch.setattr(CoverageFMPClient, "__init__", init)
            args = ["--api-key", KEY, "--output-dir", str(tmp_path), *argv]
            patch.setattr(sys, "argv", ["screen_vcp.py", *args])
            try:
                code = (main(args) if main else screen_vcp.main()) or 0
            except SystemExit as exc:
                code = exc.code
        err = capsys.readouterr().err
        reports = sorted(tmp_path.glob("vcp_*.json"))
        texts = sorted(tmp_path.glob("vcp_*.md"))

        def refuse(token):
            raise AssertionError(f"invalid JSON constant {token}")

        report = json.loads(reports[0].read_text(), parse_constant=refuse) if reports else None
        return code, report, texts[0].read_text() if texts else "", err

    return run


# --- API key and redirects ------------------------------------------------------------------


@pytest.mark.parametrize(
    "key", ["SECRET\nVALUE", "SECRET VALUE", "SECR\u00c9T\u2603", "SEC\x7fRET"]
)
def test_key_with_unsafe_characters_is_refused_without_echo(key):
    with pytest.raises(ValueError) as exc:
        CoverageFMPClient(api_key=key)
    assert "SEC" not in str(exc.value)
    assert "FMP_API_KEY" in str(exc.value)


def test_ordinary_key_is_accepted_and_trimmed():
    assert CoverageFMPClient(api_key=f" {KEY}\n").api_key == KEY


def test_redirect_never_carries_the_key_to_another_host(monkeypatch, capsys):
    seen = []

    class Target(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.headers.get("apikey"))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"[]")

        def log_message(self, *args):
            pass

    target = http.server.HTTPServer(("127.0.0.1", 0), Target)

    class Redirect(Target):
        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", f"http://localhost:{target.server_port}/")
            self.end_headers()

    source = http.server.HTTPServer(("127.0.0.1", 0), Redirect)
    for server in (target, source):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        client = CoverageFMPClient(api_key=KEY)
        client.session.trust_env = False
        assert client._rate_limited_get(f"http://127.0.0.1:{source.server_port}/") is None
    finally:
        for server in (target, source):
            server.shutdown()
            server.server_close()
    assert seen == []
    assert "HTTP 302" in client._last_error
    assert KEY not in capsys.readouterr().err


# --- Malformed provider responses -----------------------------------------------------------


@pytest.mark.parametrize("bad", [{"price": 1}, None, "text", {"symbol": None}, {"symbol": 5}])
def test_malformed_quote_row_leaves_its_symbol_unevaluated(screen, bad):
    session = FakeSession([quote("AAA"), bad], {"SPY": bars(), "AAA": bars()})
    code, report, _, _ = screen(session, "--universe", "AAA", "BBB")
    assert code == 0
    assert report["evaluation_coverage"]["not_evaluated_reasons"] == {"missing_data": 1}
    assert [r["symbol"] for r in report["results"]] == ["AAA"]


@pytest.mark.parametrize(
    "payload",
    [
        [None],
        ["text"],
        [{"symbol": 5, "date": "2026-11-13"}],
        {"symbol": 5, "historical": bars()},
        {"symbol": "AAA", "historical": None},
        {"symbol": "AAA", "historical": [None]},
        {"historicalStockList": None},
        {"historicalStockList": [None]},
        {"historicalStockList": [{"symbol": None, "historical": []}]},
        {"historicalStockList": [{"symbol": "AAA", "historical": "text"}]},
        [{**b, "symbol": "ZZZ" if i == 0 else "AAA"} for i, b in enumerate(bars(3))],
        "text",
        5,
    ],
)
def test_malformed_history_is_invalid_data_not_a_traceback(screen, payload):
    session = FakeSession([quote("AAA")], {"SPY": bars(), "AAA": payload})
    code, report, _, _ = screen(session, "--universe", "AAA")
    assert code == 0
    assert report["evaluation_coverage"]["not_evaluated_reasons"] == {"invalid_data": 1}


def test_one_malformed_bar_is_not_silently_dropped(screen):
    history = bars(261)
    history[100] = None
    session = FakeSession([quote("AAA")], {"SPY": bars(), "AAA": history})
    _, report, _, _ = screen(session, "--universe", "AAA")
    assert report["evaluation_coverage"]["not_evaluated_reasons"] == {"invalid_data": 1}


def test_supported_history_shapes_still_work():
    client = CoverageFMPClient(api_key=KEY)
    client.RATE_LIMIT_DELAY = 0
    null_flat = [{**b, "symbol": "AAA"} for b in bars(3)]
    null_flat[1]["symbol"] = None
    null_flat[2]["symbol"] = ""
    for payload in (
        bars(3),
        null_flat,
        {"symbol": "AAA", "historical": bars(3)},
        {"historicalStockList": [{"symbol": "AAA", "historical": bars(3)}]},
    ):
        client.cache.clear()
        client.session = FakeSession(histories={"AAA": payload})
        assert client.get_historical_prices("AAA", days=3)["historical"] == bars(3)


@pytest.mark.parametrize("field,index", [("high", 150), ("close", 240)])
def test_huge_integer_bar_does_not_stop_other_symbols(screen, field, index):
    history = bars(260)
    history[index][field] = 10**400
    histories = {"SPY": bars(), "AAA": history, "BBB": bars()}
    _, report, _, _ = screen(
        FakeSession([quote("AAA"), quote("BBB")], histories), "--universe", "AAA", "BBB"
    )
    assert {r["symbol"] for r in report["results"]} == {"AAA", "BBB"}
    assert report["evaluation_coverage"]["verdict"] == "complete"


def test_extreme_finite_volumes_do_not_stop_other_symbols(screen):
    history = bars(260)
    for i in range(3):
        history[i]["volume"] = 1e308
    histories = {"SPY": bars(), "AAA": history, "BBB": bars()}
    _, report, _, _ = screen(
        FakeSession([quote("AAA"), quote("BBB")], histories), "--universe", "AAA", "BBB"
    )
    assert [r["symbol"] for r in report["results"]] == ["BBB"]
    assert report["evaluation_coverage"]["not_evaluated_reasons"] == {"price_bar_gap": 1}


def test_integer_too_large_for_float_is_invalid():
    assert quote_problem(quote("AAA", price=10**400)) == "invalid_data"
    history = bars(253)
    history[0]["close"] = 10**400
    assert history_problem(history) == "invalid_data"


@pytest.mark.parametrize("text", ["2026-W46-5", "2026-1-013", "20261113  "])
def test_only_calendar_iso_dates_are_sessions(text):
    history = bars(253)
    history[0]["date"] = text
    assert history_problem(history) == "invalid_data"


# --- Universe rows --------------------------------------------------------------------------


@pytest.mark.parametrize("symbol", ["AAA/../quote", "AAA?x=1", "<b>", "AAA\x1b[2J", "A" * 21])
def test_unsafe_symbol_is_never_requested(screen, symbol):
    session = FakeSession([quote("BRK-B")], {"SPY": bars(), "BRK-B": bars()})
    _, report, _, _ = screen(session, "--universe", "BRK-B", symbol)
    assert session.symbols() == {"BRK-B", "SPY"}
    coverage = report["evaluation_coverage"]
    assert coverage["not_evaluated_reasons"] == {"invalid_data": 1}
    assert coverage["evaluated"] == 1


def test_unidentified_sp500_rows_keep_coverage_partial(screen, tmp_path):
    rows = [
        {"symbol": "AAA", "name": "Alpha", "sector": "Tech"},
        None,
        {"symbol": 7},
        {"name": "x"},
    ]
    session = FakeSession([quote("AAA")], {"SPY": bars(), "AAA": bars()}, sp500=rows)
    code, report, _, _ = screen(session, "--observations-dir", str(tmp_path / "obs"))
    assert code == 0
    coverage = report["evaluation_coverage"]
    assert coverage["verdict"] == "partial"
    assert coverage["universe_size"] == report["metadata"]["funnel"]["universe"] == 4
    assert coverage["not_evaluated_reasons"] == {"invalid_data": 3}
    assert report["results"][0]["company_name"] == "Alpha"
    archive = json.loads(next((tmp_path / "obs").iterdir()).read_text())
    assert {r["symbol"]: r["reason"] for r in archive["rows"] if not r["evaluated"]} == {
        f"<unidentified row {n}>": "invalid_data" for n in (2, 3, 4)
    }


@pytest.mark.parametrize("rows", [{"error": "x"}, "text", [None], [{"symbol": 5}]])
def test_unusable_sp500_list_exits_1(screen, rows):
    code, report, _, err = screen(FakeSession(sp500=rows))
    assert code == 1
    assert report is None
    assert "S&P 500 constituents" in err


def us_row(symbol, **extra):
    return {
        "symbol": symbol,
        "companyName": f"{symbol} Inc",
        "exchangeShortName": "NYSE",
        "price": 50,
        "volume": 900000,
        **extra,
    }


def test_us_universe_counts_malformed_rows_but_not_ordinary_rejections(screen):
    rows = [
        us_row("AAA"),
        us_row("BBB", price=None),
        us_row("CCC", volume="n/a"),
        us_row(5),
        None,
        # Ordinary rejections, even with an unreadable price, are outside the universe.
        us_row("OTC", exchangeShortName="PNK", price=None),
        us_row("ETF", isEtf=True, price=None),
        us_row("FND", isFund=True, volume=None),
        us_row("OLD", isActivelyTrading=False, price=None),
        us_row("LOW", price=5, volume=None),
        us_row("THIN", volume=10, price=None),
        us_row("AAA", price=None),
        us_row("EXL", exchangeShortName=["NYSE"]),
    ]
    assert [r["symbol"] for r in us_universe.select_us_universe(rows)] == ["AAA"]
    assert us_universe.unusable_us_rows(rows) == [
        "BBB",
        "CCC",
        "<unidentified row 4>",
        "<unidentified row 5>",
        "EXL",
    ]
    session = FakeSession([quote("AAA")], {"SPY": bars(), "AAA": bars()}, screener=rows)
    code, report, _, _ = screen(session, "--universe-us")
    assert code == 0
    assert session.symbols() == {"AAA", "SPY"}
    coverage = report["evaluation_coverage"]
    assert coverage["universe_size"] == 6
    assert coverage["not_evaluated_reasons"] == {"invalid_data": 5}


def test_us_universe_without_results_reports_the_malformed_rows(screen):
    rows = [us_row("AAA"), None]
    session = FakeSession([quote("AAA", price=5)], screener=rows)
    code, _, _, err = screen(session, "--universe-us")
    assert code == 1
    assert "ZERO_RESULT_REASON=incomplete_evaluation" in err


# --- Session alignment ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "days, reasons",
    [
        (0, {}),
        (7, {}),
        (8, {"stale_price_data": 1}),
        (180, {"stale_price_data": 1}),
        (-7, {}),
        (-8, {"benchmark_unavailable": 1}),
        (-180, {"benchmark_unavailable": 1}),
    ],
)
def test_candidate_and_benchmark_must_share_recent_sessions(screen, days, reasons):
    histories = {"SPY": bars(), "AAA": bars(newest=NEWEST - timedelta(days=days))}
    _, report, _, _ = screen(FakeSession([quote("AAA")], histories), "--universe", "AAA")
    assert report["evaluation_coverage"]["not_evaluated_reasons"] == reasons
    assert len(report["results"]) == (0 if reasons else 1)


HISTORY = ("--history", "100", "--lookback-days", "30", "--outcome-days", "5", "--ticker", "AAA")


def spy_dates_seen(monkeypatch):
    """Record (ticker date, SPY date) for each bar pair the analyser receives."""
    pairs = []

    def analyze(symbol, historical, quote, spy, as_of_offset=0, **kwargs):
        pairs.extend((a["date"], b["date"]) for a, b in zip(historical, spy))
        assert len(spy) == len(historical)
        return None

    monkeypatch.setattr(screen_vcp, "analyze_stock", analyze)
    return pairs


@pytest.mark.parametrize(
    "ticker, spy, dropped",
    [
        (bars(195), bars(195), 0),
        (bars(195, newest=NEWEST - timedelta(days=30)), bars(300), 0),
        (bars(100) + bars(100, newest=NEWEST - timedelta(days=140)), bars(300), 0),
        (bars(195), bars(195, newest=NEWEST - timedelta(days=2)), 2),
        (bars(195), bars(195, newest=NEWEST - timedelta(days=7)), 7),
        (bars(195), bars(150), 45),
        (bars(63), bars(63), 0),
    ],
    ids=["normal", "ticker-ended", "middle-gap", "spy-lags", "spy-lags-7", "spy-short", "minimum"],
)
def test_history_compares_equal_dates(screen, monkeypatch, ticker, spy, dropped):
    pairs = spy_dates_seen(monkeypatch)
    code, report, _, err = screen(FakeSession(histories={"AAA": ticker, "SPY": spy}), *HISTORY)
    assert code == 0
    assert pairs and all(a == b for a, b in pairs)
    assert report["summary"]["total"] == 0
    assert (f"dropped {dropped} AAA" in err) is bool(dropped)


def _swap(rows):
    rows[3], rows[4] = rows[4], rows[3]
    return rows


@pytest.mark.parametrize(
    "ticker, spy",
    [
        (bars(195), []),
        (bars(195), bars(62)),
        (bars(62), bars(195)),
        (bars(195), bars(195, newest=NEWEST - timedelta(days=8))),
        (bars(195), bars(195, newest=NEWEST - timedelta(days=400))),
        (bars(195, newest=NEWEST - timedelta(days=400)), bars(195)),
        (bars(195, newest=NEWEST - timedelta(days=150)), bars(195)),
        (bars(195), bars(100) + bars(195)[101:]),
        (_swap(bars(195)), bars(195)),
        (bars(195), _swap(bars(195))),
        ([bars(1)[0], *bars(195)], bars(195)),
        ([{**b, "date": None} for b in bars(195)], bars(195)),
        ([{**bars(1)[0], "date": "2026\n\n## Injected"}, *bars(195)[1:]], bars(195)),
    ],
    ids=[
        "no-spy",
        "spy-too-short",
        "ticker-too-short",
        "spy-8-days-old",
        "spy-ends-before-ticker",
        "ticker-ends-before-spy",
        "shared-too-few",
        "spy-misses-a-ticker-session",
        "ticker-unordered",
        "spy-unordered",
        "ticker-duplicate",
        "ticker-undated",
        "ticker-date-text",
    ],
)
def test_unusable_history_exits_1_without_reports(screen, tmp_path, ticker, spy):
    code, _, _, err = screen(FakeSession(histories={"AAA": ticker, "SPY": spy}), *HISTORY)
    assert code == 1
    assert "ERROR:" in err
    assert "Injected" not in err
    assert not list(tmp_path.iterdir())


# --- Provider text and numbers in reports ---------------------------------------------------


def test_provider_text_cannot_inject_markup(screen):
    name = "A | <img src=x>\n## Injected [x](http://e.test) *b* `c`\u202e https://evil.test www.evil.test _www.evil.test a@evil.test"
    session = FakeSession(
        [quote("AAA", name=name, sector="Tech | <b>")], {"SPY": bars(), "AAA": bars()}
    )
    _, report, markdown, _ = screen(session, "--universe", "AAA")
    assert "\n## Injected" not in markdown
    assert "<img" not in markdown and "<b>" not in markdown
    assert "[x](" not in markdown
    assert "https://evil.test" not in markdown
    assert "www.evil.test" not in markdown and r"www\.evil" in markdown
    assert r"\_www\.evil" in markdown
    assert "a@evil.test" not in markdown and r"a\@evil" in markdown
    assert r"Tech \| &lt;b&gt;" in markdown
    stored = report["results"][0]["company_name"]
    assert "\n" not in stored and "\u202e" not in stored
    assert stored.startswith("A | <img src=x> ## Injected")


def test_ordinary_company_name_is_unchanged_in_json(screen):
    session = FakeSession(
        [quote("AAA", name="Moody's & Co. (Class A)", sector="Financials")],
        {"SPY": bars(), "AAA": bars()},
    )
    _, report, markdown, _ = screen(session, "--universe", "AAA")
    assert report["results"][0]["company_name"] == "Moody's & Co. (Class A)"
    assert "AAA - Moody's &amp; Co. (Class A)" in markdown


@pytest.mark.parametrize(
    "fields, key, expected",
    [
        ({"marketCap": "1e10"}, "market_cap", None),
        ({"marketCap": float("nan")}, "market_cap", None),
        ({"marketCap": 10**400}, "market_cap", None),
        ({"marketCap": -5}, "market_cap", None),
        ({"marketCap": True}, "market_cap", None),
        ({"marketCap": 5_000_000_000}, "market_cap", 5_000_000_000),
        ({"sector": ["x"]}, "sector", "Unknown"),
        ({"name": {"x": 1}}, "company_name", "AAA"),
        ({"name": "x" * 500}, "company_name", "x" * 120),
    ],
)
def test_odd_quote_fields_do_not_break_the_reports(screen, fields, key, expected):
    session = FakeSession([quote("AAA", **fields)], {"SPY": bars(), "AAA": bars()})
    code, report, markdown, _ = screen(session, "--universe", "AAA")
    assert code == 0
    assert report["results"][0][key] == expected
    assert "## Section" in markdown


def test_quote_date_text_does_not_reach_the_report(screen):
    bad = quote("AAA", volume="x", date="2026\n## Injected <b>\x1b[2J")
    _, report, markdown, err = screen(FakeSession([bad]), "--universe", "AAA")
    assert report["evaluation_coverage"]["not_evaluated_reasons"] == {"price_bar_gap": 1}
    assert "\n## Injected" not in markdown and "<b>" not in markdown
    assert "\x1b" not in err and "\n## Injected" not in err


# --- Recall benchmark -----------------------------------------------------------------------


def recall(screen, tmp_path, ticker, spy):
    entries = tmp_path / "entries.csv"
    entries.write_text(f"symbol,entry_date\nAAA,{NEWEST.isoformat()}\n")
    session = FakeSession(histories={"AAA": ticker, "SPY": spy})
    return screen(session, "--entries", str(entries), main=eval_minervini_recall.main)


@pytest.mark.parametrize(
    "spy",
    [[], bars(59), _swap(bars(260)), [{"close": 1.0}] * 260],
    ids=["empty", "short", "unordered", "undated"],
)
def test_recall_needs_a_usable_benchmark(screen, tmp_path, spy):
    code, report, _, err = recall(screen, tmp_path, bars(260), spy)
    assert code == 1
    assert report is None
    assert "SPY" in err


@pytest.mark.parametrize(
    "ticker, status",
    [
        (bars(260), {"candidate", "no_signal"}),
        (bars(20), {"insufficient_data"}),
        ([], {"no_data"}),
        ([{"close": 1.0}, *bars(260)[1:]], {"no_data"}),
        (_swap(bars(260)), {"no_data"}),
    ],
    ids=["normal", "short", "empty", "undated", "unordered"],
)
def test_recall_counts_unusable_dates_as_no_data(screen, tmp_path, ticker, status):
    code, report, _, _ = recall(screen, tmp_path, ticker, bars(260))
    assert code == 0
    assert report["results"][0]["status"] in status


def test_recall_uses_the_guarded_client(screen, tmp_path):
    code, _, _, err = screen(FakeSession(), "--api-key", "SEC RET", main=eval_minervini_recall.main)
    assert code == 1
    assert "SEC RET" not in err


# --- Observation export ---------------------------------------------------------------------


def test_observation_config_fields_are_unchanged(screen, tmp_path):
    session = FakeSession([quote("AAA")], {"SPY": bars(), "AAA": bars()})
    screen(session, "--universe", "AAA", "--observations-dir", str(tmp_path / "obs"))
    config = json.loads(next((tmp_path / "obs").iterdir()).read_text())["config"]
    assert list(config) == [
        "universe_description",
        "max_candidates",
        "ext_threshold",
        "tuning_params",
        "mode",
        "min_atr_pct",
        "max_above_pivot",
        "max_risk",
        "no_require_valid_vcp",
    ]
    assert (config["mode"], config["min_atr_pct"], config["max_above_pivot"]) == ("all", 1.0, 3.0)
    assert (config["max_risk"], config["no_require_valid_vcp"]) == (15.0, False)
