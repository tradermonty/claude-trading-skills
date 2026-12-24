"""evaluation_coverage for the Step 1 / Step 5 pass (#923). Synthetic and offline."""

import csv
import json
import sys
import uuid
from datetime import date, timedelta

import build_entry_signals as cli
import pytest
import requests
from evaluation_coverage import validate_evaluation_coverage

AS_OF = "2026-11-20"
API_KEY = uuid.uuid4().hex  # must never reach an artifact


def dividends(amount=0.5, since=2020):
    return [
        {"date": f"{year}-{month:02d}-15", "dividend": amount, "frequency": "Quarterly"}
        for year in range(since, 2027)
        for month in (3, 6, 9, 12)
        if (year, month) <= (2026, 9)
    ]


def prices(since=date(2021, 9, 1)):
    days = (date.fromisoformat(AS_OF) - since).days + 1
    return [{"date": (since + timedelta(days=n)).isoformat(), "close": 45.0} for n in range(days)]


def prices_without(first, last):
    """Five years of closes with the days from first to last left out."""
    return [row for row in prices() if not first <= row["date"] <= last]


def dividends_without(first, last):
    """A payment history with the June and December rows from first to last missing."""
    return [
        row
        for row in dividends()
        if not (first <= row["date"] <= last and row["date"][5:7] in ("06", "12"))
    ]


def healthy(symbol):
    return {
        "quote": [{"symbol": symbol, "price": 50.0}],
        "profile": [{"symbol": symbol, "sector": "Consumer Defensive", "currency": "USD"}],
        "dividends": dividends(),
        "historical-price-eod/full": prices(),
        "splits": [],
    }


class Response:
    def __init__(self, body):
        self.status_code = body if isinstance(body, int) else 200
        self.text = f"provider text for {API_KEY}"
        self._body = body

    def json(self):
        if self._body is ValueError:
            raise ValueError("not JSON")
        return self._body


@pytest.fixture
def run(monkeypatch, tmp_path, capsys):
    """Run the CLI on {ticker: {endpoint: body}}; an int body is an HTTP status."""

    def _run(universe, *extra, floor="2.0"):
        def get(_session, url, params=None, timeout=None, **_kw):
            endpoint = url.split("/stable/", 1)[1]
            body = universe[params["symbol"]].get(endpoint, [])
            if body is requests.ConnectionError:
                raise requests.ConnectionError("offline")
            return Response(body)

        monkeypatch.setattr(requests.Session, "get", get)
        monkeypatch.setattr("time.sleep", lambda _seconds: None)
        monkeypatch.setenv("FMP_API_KEY", API_KEY)
        argv = ["x", "--tickers", ",".join(universe), "--as-of", AS_OF, "--sleep-seconds", "0"]
        argv += ["--output-dir", str(tmp_path), *(["--yield-floor", floor] if floor else [])]
        monkeypatch.setattr(sys, "argv", [*argv, *extra])
        assert cli.main() == 0
        out = capsys.readouterr().out
        payload = json.loads(next(tmp_path.glob("*.json")).read_text())
        markdown = next(tmp_path.glob("*.md")).read_text()
        assert validate_evaluation_coverage(payload["evaluation_coverage"]) == []
        assert API_KEY not in out + markdown + json.dumps(payload)
        return payload, markdown, out

    return _run


def reason_for(run, floor="2.0", **changes):
    """The single coverage reason (None = evaluated) for one ticker with changed inputs."""
    body = healthy("AAA") | {
        {"prices": "historical-price-eod/full"}.get(k, k): v for k, v in changes.items()
    }
    payload, _, _ = run({"AAA": body}, floor=floor)
    reasons = payload["evaluation_coverage"]["not_evaluated_reasons"]
    assert payload["rows"][0].get("not_evaluated_reason") == next(iter(reasons), None)
    return next(iter(reasons), None)


def test_every_fetch_failing_is_not_evaluable(run):
    failing = dict.fromkeys(healthy("AAA"), 503)
    payload, markdown, out = run({"AAA": failing, "BBB": failing})
    assert payload["evaluation_coverage"] == {
        "schema_version": "1.0",
        "universe_size": 2,
        "evaluated": 0,
        "not_evaluated": 2,
        "not_evaluated_reasons": {"provider_error": 2},
        "verdict": "not_evaluable",
    }
    for text in (markdown, out):
        assert "- evaluation_coverage: `0/2` evaluated (`not_evaluable`)" in text
        assert "- not_evaluated: provider_error: 2" in text
        assert "**undetermined**" in text


def test_complete_run_counts_signals_and_a_floor_rejection(run):
    payload, markdown, out = run(
        {
            "WAITS": healthy("WAITS"),
            "HITS": healthy("HITS") | {"quote": [{"symbol": "HITS", "price": 20.0}]},
            "LOW": healthy("LOW") | {"dividends": dividends(0.1), "historical-price-eod/full": 503},
        }
    )
    rows = {row["ticker"]: row for row in payload["rows"]}
    assert [rows[t]["signal"] for t in ("WAITS", "HITS")] == ["WAIT", "TRIGGERED"]
    assert rows["LOW"]["step1_verdict"] == "FAIL"
    assert payload["evaluation_coverage"]["verdict"] == "complete"
    assert payload["evaluation_coverage"]["evaluated"] == 3
    for text in (markdown, out):
        assert "- evaluation_coverage: `3/3` evaluated (`complete`)" in text
        assert "not_evaluated" not in text
        assert "undetermined" not in text


@pytest.mark.parametrize("price, undetermined", [(50.0, True), (20.0, False)])
def test_partial_run_is_undetermined_only_without_a_trigger(run, price, undetermined):
    payload, markdown, out = run(
        {
            "AAA": healthy("AAA") | {"quote": [{"symbol": "AAA", "price": price}]},
            "BBB": healthy("BBB") | {"dividends": 402},
        }
    )
    assert payload["evaluation_coverage"]["verdict"] == "partial"
    assert payload["evaluation_coverage"]["not_evaluated_reasons"] == {"plan_gated": 1}
    assert ("**undetermined**" in markdown) is undetermined
    assert ("**undetermined**" in out) is undetermined


@pytest.mark.parametrize("endpoint", ["dividends", "quote", "prices"])
@pytest.mark.parametrize(
    "body, reason",
    [
        (402, "plan_gated"),
        (403, "provider_error"),
        (429, "rate_limited"),
        (500, "provider_error"),
        (requests.ConnectionError, "provider_error"),
        (ValueError, "invalid_data"),
        ({"Error Message": "x"}, "invalid_data"),
        (["row"], "invalid_data"),
    ],
)
def test_failed_input_names_its_reason(run, endpoint, body, reason):
    assert reason_for(run, **{endpoint: body}) == reason


@pytest.mark.parametrize(
    "changes, reason",
    [
        ({"quote": []}, "missing_data"),
        ({"quote": [{"symbol": "AAA"}]}, "missing_data"),
        ({"quote": [{"symbol": "OTHER", "price": 50.0}]}, "missing_data"),
        ({"quote": [{"symbol": "AAA", "price": 0}]}, "invalid_data"),
        ({"quote": [{"symbol": "AAA", "price": "n/a"}]}, "invalid_data"),
        ({"quote": [{"symbol": "AAA", "price": float("inf")}]}, "invalid_data"),
        ({"prices": []}, "missing_data"),
        ({"prices": prices(date(2025, 1, 1))}, "insufficient_history"),
        ({"dividends": dividends(since=2024)}, "insufficient_history"),
        ({"dividends": dividends()[-1:]}, "insufficient_history"),
        ({"prices": prices_without("2026-09-20", AS_OF)}, "insufficient_history"),
        ({"prices": prices_without("2023-01-01", "2024-02-28")}, "insufficient_history"),
        ({"dividends": dividends_without("2023-01-01", "2024-12-31")}, "analysis_failed"),
        ({"dividends": [{"date": "2026-09-15", "dividend": None}]}, "invalid_data"),
        ({"splits": 402}, "plan_gated"),
        ({"dividends": dividends()[:-1] + [dividends(0.8)[-1]]}, "latest_dividend_unconfirmed"),
    ],
)
def test_unusable_evidence_names_its_reason(run, changes, reason):
    assert reason_for(run, **changes) == reason


def test_a_short_price_gap_does_not_hide_an_unusable_payment_history(run):
    gap = {"prices": prices_without("2023-01-01", "2023-02-28")}
    assert reason_for(run, **gap) is None  # two months alone do not stop the signal
    payments = dividends_without("2023-01-01", "2024-12-31")
    assert reason_for(run, dividends=payments, **gap) == "analysis_failed"


def test_the_csv_names_the_reason_and_the_run_verdict(run, tmp_path):
    payload, _, _ = run({"AAA": healthy("AAA"), "BBB": healthy("BBB") | {"dividends": 402}})
    with next(tmp_path.glob("*.csv")).open(encoding="utf-8", newline="") as stream:
        rows = {row["ticker"]: row for row in csv.DictReader(stream)}
    assert payload["evaluation_coverage"]["verdict"] == "partial"
    assert {row["coverage_verdict"] for row in rows.values()} == {"partial"}
    assert rows["AAA"]["not_evaluated_reason"] == ""
    assert rows["BBB"]["not_evaluated_reason"] == "plan_gated"


def test_a_price_from_another_day_still_counts_as_evaluated(run):
    stale = healthy("AAA") | {"quote": [{"symbol": "AAA", "price": 50.0, "timestamp": 1790000000}]}
    payload, _, _ = run({"AAA": stale})
    assert payload["rows"][0]["price_date_mismatch"] is True
    assert payload["evaluation_coverage"]["verdict"] == "complete"


def test_the_first_missing_input_gives_the_reason(run):
    assert reason_for(run, dividends=402, quote=503, prices=[]) == "plan_gated"
    assert reason_for(run, quote=402, prices=503) == "plan_gated"


def test_an_empty_dividend_list_is_a_rejection_only_for_a_known_symbol(run):
    assert reason_for(run, dividends=[]) is None
    assert reason_for(run, dividends=[], floor=None) is None
    assert reason_for(run, dividends=[], quote=[]) is None  # the profile knows it
    assert reason_for(run, dividends=[], quote=[], profile=[]) == "missing_data"
    assert reason_for(run, dividends=[], quote=402, profile=402) == "plan_gated"


def test_a_dividend_cut_is_a_rejection_without_a_price(run):
    cut = dividends()[:-2] + dividends(0.2)[-2:]
    assert reason_for(run, dividends=cut, quote=503) is None
    assert reason_for(run, floor=None, dividends=cut, quote=503) == "provider_error"


def test_without_a_floor_only_the_signal_decides(run):
    assert reason_for(run, floor=None) is None
    low = {"dividends": dividends(0.1), "prices": 503}
    assert reason_for(run, floor=None, **low) == "provider_error"
    assert reason_for(run, **low) is None


def test_verified_history_replaces_the_fetched_reason(run, tmp_path):
    supplied = tmp_path / "input" / "history.json"
    supplied.parent.mkdir()
    entry = {"source": "issuer statements", "price_basis": "split_adjusted", "splits": []}
    entry |= {"dividends": dividends(), "prices": prices()}
    supplied.write_text(json.dumps({"AAA": entry}))
    blocked = healthy("AAA") | {"dividends": 402, "historical-price-eod/full": 402, "splits": 402}
    payload, _, _ = run({"AAA": blocked}, "--yield-history-json", str(supplied))
    assert payload["evaluation_coverage"]["verdict"] == "complete"
