"""Regression tests for the open security-review findings (issue #496).

Unusable provider data and unreadable state must not look like a clean answer,
and credentials must not follow a redirect to another host.
"""

from __future__ import annotations

import json
import sys
import threading
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

ADAPTERS_DIR = Path(__file__).resolve().parents[1] / "adapters"
if str(ADAPTERS_DIR) not in sys.path:
    sys.path.insert(0, str(ADAPTERS_DIR))

import alpaca_inventory_adapter
import alpaca_market_data_adapter
import bar_normalizer
import check_live_apis
import fmp_client
import generate_pre_market_plan
import intraday_state_store
import pytest
import screen_parabolic
from broker_short_inventory_adapter import UnexpectedResponseError
from parabolic_live_support import CALENDAR, RUN_DATE, frozen_datetime, shift_bars

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "dry_run_minimal.json"
ET = ZoneInfo("America/New_York")


def _bars(ticker: str, latest: date = date(2026, 4, 29)) -> list[dict]:
    symbols = json.loads(FIXTURE_PATH.read_text())["symbols"]
    [bars] = [s["bars"] for s in symbols if s["ticker"] == ticker]
    return shift_bars(bars, latest)


# ---------- redirects ----------


@pytest.fixture
def redirect_hosts():
    """Two loopback servers: the first redirects everything to the second."""
    leaked: list[str] = []

    class Target(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            leaked.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"[]")

        def log_message(self, *args):
            pass

    target = HTTPServer(("127.0.0.1", 0), Target)

    class Source(Target):
        def do_GET(self):  # noqa: N802
            self.send_response(302)
            self.send_header("Location", f"http://localhost:{target.server_port}/leak")
            self.end_headers()

    source = HTTPServer(("127.0.0.1", 0), Source)
    for server in (source, target):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    yield SimpleNamespace(url=f"http://127.0.0.1:{source.server_port}", leaked=leaked)
    for server in (source, target):
        server.shutdown()
        server.server_close()


def test_fmp_client_does_not_follow_redirects(redirect_hosts):
    client = fmp_client.FMPClient(api_key="fixture-key")
    client.session.trust_env = False
    assert client._rate_limited_get(redirect_hosts.url + "/x") is None
    assert redirect_hosts.leaked == []


def test_alpaca_inventory_does_not_follow_redirects(redirect_hosts):
    adapter = alpaca_inventory_adapter.AlpacaInventoryAdapter("k", "s")
    adapter.base_url = redirect_hosts.url
    with pytest.raises(UnexpectedResponseError, match="HTTP 302"):
        adapter.get_inventory_status("XYZ")
    assert redirect_hosts.leaked == []


def test_alpaca_bars_do_not_follow_redirects(redirect_hosts):
    adapter = alpaca_market_data_adapter.AlpacaMarketDataAdapter("k", "s")
    adapter.base_url = redirect_hosts.url
    with pytest.raises(UnexpectedResponseError, match="HTTP 302"):
        _get_bars(adapter)
    assert redirect_hosts.leaked == []


def test_live_check_probes_do_not_follow_redirects(redirect_hosts, monkeypatch, capsys):
    for name in ("ALPACA_PAPER", "FMP_STABLE_HIST", "FMP_STABLE", "FMP_V3"):
        monkeypatch.setattr(check_live_apis, name, redirect_hosts.url)
    assert check_live_apis.check_alpaca_assets_aapl("k", "s", True) is False
    assert check_live_apis.check_alpaca_404_graceful("k", "s", True) is False
    assert check_live_apis.check_fmp_historical("k") is False
    assert check_live_apis.check_fmp_profile("k") is False
    check_live_apis.check_fmp_sp500("k")
    assert redirect_hosts.leaked == []


# ---------- Alpaca paging ----------


def _get_bars(adapter):
    return adapter.get_bars_5min(
        "AAPL", session_date="2026-05-05", until_et=datetime(2026, 5, 5, 12, 0, tzinfo=ET)
    )


def _page(token):
    page = MagicMock(status_code=200)
    page.json.return_value = {"bars": [], "next_page_token": token}
    return page


def test_repeated_page_token_raises():
    adapter = alpaca_market_data_adapter.AlpacaMarketDataAdapter("k", "s")
    with patch("requests.get", side_effect=[_page("a"), _page("b"), _page("a")]):
        with pytest.raises(UnexpectedResponseError, match="repeated"):
            _get_bars(adapter)


def test_endless_page_tokens_raise():
    adapter = alpaca_market_data_adapter.AlpacaMarketDataAdapter("k", "s")
    pages = (_page(str(n)) for n in range(1000))
    with patch("requests.get", side_effect=pages) as get:
        with pytest.raises(UnexpectedResponseError, match="exceeded"):
            _get_bars(adapter)
    assert get.call_count == alpaca_market_data_adapter.MAX_PAGES


# ---------- live screen: shared fake ----------


class FakeClient:
    universe = ["XYZ"]
    calendar = staticmethod(lambda first, last: CALENDAR)
    prices: dict = {}
    profile_requests: list = []

    def __init__(self, api_key=None):
        self.api_calls_made = 0
        self._last_error = None

    def get_sp500_constituents(self):
        return [{"symbol": s} for s in self.universe]

    def get_earnings_calendar(self, first, last):
        self.api_calls_made += 1
        return self.calendar(first, last)

    def get_historical_prices(self, symbol, days=365):
        self.api_calls_made += 1
        bars = self.prices.get(symbol)
        return None if bars is None else {"symbol": symbol, "historical": bars}

    def get_company_profile(self, symbol):
        self.profile_requests.append(symbol)
        return {"mktCap": 5_000_000_000}


@pytest.fixture
def live(monkeypatch):
    class Client(FakeClient):
        prices = {"XYZ": _bars("XYZ")}
        profile_requests = []

    monkeypatch.setattr(fmp_client, "FMPClient", Client)
    monkeypatch.setenv("FMP_API_KEY", "fixture-key")
    monkeypatch.setattr(screen_parabolic, "datetime", frozen_datetime())
    return Client


def _run(tmp_path, capsys, *extra):
    """Return (exit value, ZERO_RESULT_REASON codes, report or None)."""
    out_dir = tmp_path / "out"
    try:
        rc = screen_parabolic.main(["--output-dir", str(out_dir), *extra])
    except SystemExit as exc:
        rc = exc.code
    err = capsys.readouterr().err
    codes = [ln.split("=", 1)[1] for ln in err.splitlines() if ln.startswith("ZERO_RESULT_REASON")]
    reports = list(out_dir.glob("*.json"))
    return rc, codes, json.loads(reports[0].read_text()) if reports else None


# ---------- malformed history ----------


def _undated(rows):
    return [{**rows[0], "date": None}, *rows[1:]]


def _compact(rows):
    return [{**rows[0], "date": rows[0]["date"].replace("-", "")}, *rows[1:]]


MALFORMED = {
    "first_not_mapping": lambda rows: ["x", *rows],
    "middle_not_mapping": lambda rows: [*rows[:5], None, *rows[5:]],
    "past_truncation": lambda rows: [*rows, *rows, *rows, "x"],
    "undated": _undated,
    "compact_date": _compact,
    "bad_symbol": lambda rows: [{**rows[0], "symbol": 5}, *rows[1:]],
}


@pytest.fixture
def real_client(monkeypatch):
    """The real FMPClient over a scripted session; ``rows`` is the EOD body."""
    state = SimpleNamespace(rows=[], urls=[])

    def get(url, params=None, timeout=None, allow_redirects=True):
        state.urls.append(url)
        if "earning" in url:
            body = CALENDAR
        elif "profile" in url:
            body = [{"symbol": "XYZ", "marketCap": 5_000_000_000}]
        else:
            body = state.rows
        return SimpleNamespace(status_code=200, text="", headers={}, json=lambda: body)

    real_init = fmp_client.FMPClient.__init__

    def init(self, *args, **kwargs):
        real_init(self, *args, **kwargs)
        self.session = SimpleNamespace(get=get, headers={})

    monkeypatch.setattr(fmp_client.FMPClient, "__init__", init)
    monkeypatch.setattr(fmp_client.time, "sleep", lambda *_: None)
    monkeypatch.setenv("FMP_API_KEY", "fixture-key")
    monkeypatch.setattr(screen_parabolic, "datetime", frozen_datetime())
    return state


def _csv_universe(tmp_path, *symbols):
    path = tmp_path / "universe.csv"
    path.write_text("\n".join(symbols) + "\n")
    return ["--universe", "finviz-csv", "--universe-csv", str(path)]


@pytest.mark.parametrize("damage", MALFORMED.values(), ids=MALFORMED)
def test_malformed_rows_survive_the_real_client(real_client, tmp_path, capsys, damage):
    real_client.rows = damage([{"symbol": "XYZ", **bar} for bar in _bars("XYZ")])
    seen = {}
    real = screen_parabolic._record_attempt

    def record(outcomes, coverage, symbol, outcome, *args, **kwargs):
        seen[symbol] = outcome
        real(outcomes, coverage, symbol, outcome, *args, **kwargs)

    with patch.object(screen_parabolic, "_record_attempt", record):
        rc, codes, report = _run(tmp_path, capsys, *_csv_universe(tmp_path, "XYZ"))
    assert isinstance(rc, str)
    assert codes == ["price_fetch_failed_all"]
    assert report is None
    assert seen == {"XYZ": "invalid_data"}
    assert not any("v3/historical" in url for url in real_client.urls)


def test_ascending_history_keeps_the_newest_bars(real_client, tmp_path, capsys):
    newest_first = [{"symbol": "XYZ", **bar} for bar in _bars("XYZ")]
    real_client.rows = newest_first[::-1]
    rc, codes, report = _run(
        tmp_path, capsys, "--lookback-days", "30", *_csv_universe(tmp_path, "XYZ")
    )
    assert (rc, codes) == (0, [])
    [candidate] = report["candidates"]
    assert candidate["market_data_as_of"] == "2026-04-29"
    assert candidate["key_levels"]["prior_close"] == newest_first[0]["close"]


def test_datetime_rows_are_accepted_and_deduplicated(live, tmp_path, capsys):
    rows = _bars("XYZ")
    live.prices = {"XYZ": [{**r, "date": r["date"] + "T00:00:00"} for r in rows] + rows}
    rc, codes, report = _run(tmp_path, capsys)
    assert (rc, codes) == (0, [])
    assert report["candidates"][0]["market_data_as_of"] == "2026-04-29"


def test_malformed_dry_run_history_is_invalid_data(tmp_path, capsys):
    fixture = json.loads(FIXTURE_PATH.read_text())
    fixture["symbols"] = [s for s in fixture["symbols"] if s["ticker"] == "XYZ"]
    fixture["symbols"][0]["bars"].insert(0, {"close": 1.0})
    path = tmp_path / "fx.json"
    path.write_text(json.dumps(fixture))
    rc, codes, report = _run(
        tmp_path, capsys, "--dry-run", "--fixture", str(path), "--as-of", "2026-04-30"
    )
    assert (rc, codes) == (1, ["price_fetch_incomplete"])
    assert report["evaluation_coverage"]["not_evaluated_reasons"] == {"invalid_data": 1}


@pytest.mark.parametrize(
    "value,expected",
    [
        ("2026-04-30", "2026-04-30"),
        ("2026-04-30T16:00:00Z", "2026-04-30"),
        ("2026-04-30 16:00", "2026-04-30"),
        ("20260430", None),
        ("2026-W18-4", None),
        ("2026-04-30junk", None),
        ("2026-04-31", None),
        ("2026-04-30\n", None),
        ("", None),
        (None, None),
        (20260430, None),
    ],
)
def test_client_and_screener_agree_on_usable_dates(value, expected):
    assert bar_normalizer.row_date(value) == expected
    assert fmp_client._history_row_date({"date": value}) == expected


# ---------- stale history ----------


@pytest.mark.parametrize(
    "today,latest,fresh",
    [
        (RUN_DATE, date(2026, 4, 30), True),  # today's bar already published
        (RUN_DATE, date(2026, 4, 29), True),
        (RUN_DATE, date(2026, 4, 28), False),
        (date(2026, 5, 2), date(2026, 5, 1), True),  # Saturday run, Friday bar
        (date(2026, 5, 2), date(2026, 4, 30), False),
        (date(2026, 5, 4), date(2026, 5, 1), True),  # Monday before the close
        (date(2026, 4, 6), date(2026, 4, 2), True),  # Monday after Good Friday
        (date(2026, 4, 6), date(2026, 4, 1), False),
    ],
)
def test_freshness_uses_exchange_sessions(
    live, monkeypatch, tmp_path, capsys, today, latest, fresh
):
    monkeypatch.setattr(screen_parabolic, "datetime", frozen_datetime(today))
    live.prices = {"XYZ": _bars("XYZ", latest)}
    rc, codes, report = _run(tmp_path, capsys)
    if fresh:
        assert (rc, codes) == (0, [])
        assert report["data_quality"]["stale_symbols"] == []
    else:
        assert isinstance(rc, str) and "1 stale" in rc
        assert codes == ["price_fetch_failed_all"]
        assert report is None
        assert live.profile_requests == []


def test_halted_symbol_is_listed_and_does_not_hide_a_candidate(live, tmp_path, capsys):
    live.universe = ["XYZ", "HALT"]
    live.prices = {"XYZ": _bars("XYZ"), "HALT": _bars("XYZ", date(2026, 3, 2))}
    rc, codes, report = _run(tmp_path, capsys)
    assert (rc, codes) == (0, [])
    assert [c["ticker"] for c in report["candidates"]] == ["XYZ"]
    quality = report["data_quality"]
    assert quality["stale_symbols"] == [{"symbol": "HALT", "latest_bar": "2026-03-02"}]
    assert quality["price_fetch_failures"] == ["HALT"]
    assert report["evaluation_coverage"]["not_evaluated_reasons"] == {"stale_price_data": 1}


def test_halted_symbol_makes_an_empty_screen_incomplete(live, tmp_path, capsys):
    live.universe = ["CALM", "HALT"]
    live.prices = {"CALM": _bars("CALM"), "HALT": _bars("XYZ", date(2026, 3, 2))}
    rc, codes, report = _run(tmp_path, capsys)
    assert (rc, codes) == (1, ["price_fetch_incomplete"])
    assert report["evaluation_coverage"]["verdict"] == "partial"


# ---------- earnings calendar ----------


def _capped_calendar(per_day, cap):
    """Provider behaviour: at most ``cap`` rows, dropping the oldest days."""

    def calendar(first, last):
        day, end, rows = date.fromisoformat(first), date.fromisoformat(last), []
        while day <= end:
            rows += [{"symbol": s, "date": day.isoformat()} for s in per_day(day)]
            day += timedelta(days=1)
        return rows[-cap:]

    return staticmethod(calendar)


def test_truncated_calendar_is_split_until_complete(live, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(screen_parabolic, "EARNINGS_CALENDAR_ROW_CAP", 10)
    oldest = RUN_DATE - timedelta(days=17)
    live.calendar = _capped_calendar(
        lambda day: ["XYZ"] if day == oldest else ["AAA", "BBB"] if day > oldest else [], 10
    )
    rc, codes, report = _run(tmp_path, capsys)
    assert (rc, codes) == (0, [])
    # The oldest day is the one the provider drops from a single request.
    assert report["candidates"][0]["last_earnings_date"] == oldest.isoformat()


def test_split_keeps_the_blackout(live, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(screen_parabolic, "EARNINGS_CALENDAR_ROW_CAP", 10)
    tomorrow = RUN_DATE + timedelta(days=1)
    # Every row is before or on tomorrow, so the second half of a split is empty.
    live.calendar = _capped_calendar(
        lambda day: ["XYZ"] if day == tomorrow else ["AAA"] if day < tomorrow else [], 10
    )
    rc, codes, _report = _run(tmp_path, capsys)
    assert (rc, codes) == (0, ["all_rejected_by_thresholds"])


def test_single_day_at_the_cap_fails_closed(live, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(screen_parabolic, "EARNINGS_CALENDAR_ROW_CAP", 1)
    live.calendar = _capped_calendar(lambda day: ["AAA"], 1)
    rc, codes, report = _run(tmp_path, capsys)
    assert "row cap" in rc
    assert (codes, report) == (["earnings_calendar_incomplete"], None)


@pytest.mark.parametrize("bad", [None, {"Error Message": "x"}])
def test_failed_half_discards_the_other_half(live, monkeypatch, tmp_path, capsys, bad):
    monkeypatch.setattr(screen_parabolic, "EARNINGS_CALENDAR_ROW_CAP", 2)
    answers = iter([CALENDAR * 2, CALENDAR, bad])
    live.calendar = staticmethod(lambda first, last: next(answers))
    rc, codes, report = _run(tmp_path, capsys)
    assert isinstance(rc, str)
    assert (codes, report) == (["earnings_calendar_fetch_failed"], None)


def test_budget_stops_calendar_splitting(live, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(screen_parabolic, "EARNINGS_CALENDAR_ROW_CAP", 1)
    requests = []

    def calendar(first, last):
        requests.append((first, last))
        return CALENDAR

    live.calendar = staticmethod(calendar)
    rc, codes, report = _run(tmp_path, capsys, "--max-api-calls", "3")
    assert "--max-api-calls" in rc
    assert (codes, report) == (["max_api_calls_exhausted"], None)
    assert len(requests) == 3


@pytest.mark.parametrize("value", ["-1", "x"])
def test_exclude_earnings_days_rejects_invalid_values(value, capsys):
    with pytest.raises(SystemExit) as exc:
        screen_parabolic.build_arg_parser().parse_args([f"--exclude-earnings-within-days={value}"])
    assert exc.value.code == 2


def test_negative_catalyst_window_disables_warning_without_shrinking_fetch(live, tmp_path, capsys):
    # Documented in smoke_test_runbook.md: negative value disables the catalyst warning.
    requested: list[tuple[str, str]] = []

    def calendar(first, last):
        requested.append((first, last))
        return [{"symbol": "XYZ", "date": "2026-04-29"}]

    live.calendar = staticmethod(calendar)
    rc, codes, report = _run(tmp_path, capsys, "--earnings-catalyst-window-days=-1")
    assert (rc, codes) == (0, [])
    assert requested == [("2026-04-23", "2026-05-09")]
    assert "recent_earnings_catalyst" not in report["candidates"][0]["warnings"]


def test_split_retains_parent_rows_when_half_returns_empty(live, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(screen_parabolic, "EARNINGS_CALENDAR_ROW_CAP", 2)
    tomorrow = (RUN_DATE + timedelta(days=1)).isoformat()
    parent_rows = [{"symbol": "AAA", "date": "2026-04-20"}, {"symbol": "XYZ", "date": tomorrow}]
    answers = iter([parent_rows, [{"symbol": "AAA", "date": "2026-04-20"}], []])
    live.calendar = staticmethod(lambda first, last: next(answers))
    rc, codes, _report = _run(tmp_path, capsys)
    # XYZ's blackout row from the parent response must not be lost when the second half is empty.
    assert (rc, codes) == (0, ["all_rejected_by_thresholds"])


def test_non_string_page_token_raises():
    adapter = alpaca_market_data_adapter.AlpacaMarketDataAdapter("k", "s")
    with patch("requests.get", side_effect=[_page(["bad"])]):
        with pytest.raises(UnexpectedResponseError, match="non-string"):
            _get_bars(adapter)


# ---------- SSR prior state ----------


def _plan(tmp_path, state: bytes | None):
    phase1 = tmp_path / "phase1.json"
    phase1.write_text(
        json.dumps(
            {
                "as_of": "2026-05-01",
                "candidates": [
                    {
                        "ticker": "XYZ",
                        "rank": "A",
                        "score": 90,
                        "metrics": {"atr_14": 2.0},
                        "key_levels": {"prior_close": 80.0},
                    }
                ],
            }
        )
    )
    ssr_dir = tmp_path / "ssr"
    ssr_dir.mkdir()
    if state is not None:
        (ssr_dir / "ssr_state_XYZ_2026-04-30.json").write_bytes(state)
    argv = ["--candidates-json", str(phase1), "--broker", "none"]
    argv += ["--ssr-state-dir", str(ssr_dir), "--output-dir", str(tmp_path / "out")]
    assert generate_pre_market_plan.main(argv) == 0
    [plan_path] = (tmp_path / "out").glob("*.json")
    [plan] = json.loads(plan_path.read_text())["plans"]
    return plan


@pytest.mark.parametrize(
    "state", [b"{", b"", b"\xff\xfe", b"[1]", b"{}", b'{"ssr_triggered_today": "false"}']
)
def test_unreadable_ssr_state_is_a_manual_gate(tmp_path, state):
    plan = _plan(tmp_path, state)
    assert "ssr_prior_state_unreadable" in plan["blocking_manual_reasons"]
    assert "ssr_carryover" not in plan["blocking_manual_reasons"]
    assert plan["trade_allowed_without_manual"] is False
    assert plan["ssr_state"]["ssr_carryover_from_prior_day"] is None
    assert plan["ssr_state"]["uptick_rule_active"] is None


@pytest.mark.parametrize(
    "state,carryover",
    [
        (None, False),
        (b'{"ssr_triggered_today": false}', False),
        (b'{"ssr_triggered_today": true}', True),
    ],
)
def test_readable_or_missing_ssr_state_is_unchanged(tmp_path, state, carryover):
    plan = _plan(tmp_path, state)
    assert "ssr_prior_state_unreadable" not in plan["blocking_manual_reasons"]
    assert plan["ssr_state"]["ssr_carryover_from_prior_day"] is carryover
    assert plan["ssr_state"]["uptick_rule_active"] is carryover


@pytest.mark.parametrize("content", [b"{", b"\xff\xfe", b"[1]"])
def test_unreadable_intraday_state_is_no_prior_state(tmp_path, content):
    intraday_state_store.state_path(tmp_path, "P1", "2026-04-30").write_bytes(content)
    assert intraday_state_store.load_state(tmp_path, "P1", "2026-04-30") is None
