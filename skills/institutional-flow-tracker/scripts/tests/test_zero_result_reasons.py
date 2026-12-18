"""#969: ZERO_RESULT_REASON codes and exit codes for screening runs that end empty."""

import json
import sys

import pytest
import requests
import track_institutional_flow as flow

FMPClient = flow.FMPClient


def _stock(symbol, sector="Technology", **extra):
    return {
        "symbol": symbol,
        "companyName": f"{symbol} Corp",
        "marketCap": 2_000_000_000,
        "sector": sector,
        **extra,
    }


def _summary(shares=6_000_000, last_shares=5_000_000, investors=220, last_investors=200):
    return {
        "date": "2026-03-31",
        "investorsHolding": investors,
        "lastInvestorsHolding": last_investors,
        "investorsHoldingChange": investors - last_investors,
        "numberOf13Fshares": shares,
        "lastNumberOf13Fshares": last_shares,
        "numberOf13FsharesChange": shares - last_shares,
        "increasedPositions": 120,
        "reducedPositions": 50,
        "newPositions": 20,
        "closedPositions": 10,
        "ownershipPercent": 65.0,
        "ownershipPercentChange": 1.5,
    }


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("attempted a live HTTP request")

    monkeypatch.setattr(requests.sessions.Session, "request", forbidden)
    monkeypatch.delenv("FMP_API_KEY", raising=False)
    monkeypatch.setattr(flow, "current_quarter", lambda _: (2026, 1))
    monkeypatch.setattr(FMPClient, "RATE_LIMIT_DELAY", 0.0)


def run_cli(monkeypatch, tmp_path, provider, *extra):
    monkeypatch.setattr(FMPClient, "_institutional_get", provider)
    monkeypatch.setattr(
        sys,
        "argv",
        [flow.__file__, "--api-key", "synthetic-key", "--output-dir", str(tmp_path), *extra],
    )
    flow.main()


def provider_for(screener, summary=None):
    """Fake endpoint. A summary of "FAIL" mimics a provider failure (None + _last_error)."""

    def provider(self, path, **params):
        if path == "company-screener":
            return screener
        if path.endswith("symbol-positions-summary"):
            if summary == "FAIL":
                self._last_error = "HTTP 500 - busy"
                return None
            return [] if summary is None else [summary]
        return []

    return provider


def reason_lines(capsys):
    return [ln for ln in capsys.readouterr().err.splitlines() if ln.startswith("ZERO_RESULT")]


def expect_exit(monkeypatch, tmp_path, provider, capsys, code, reason, *extra):
    if code == 0:
        run_cli(monkeypatch, tmp_path, provider, *extra)
    else:
        with pytest.raises(SystemExit) as exc:
            run_cli(monkeypatch, tmp_path, provider, *extra)
        assert exc.value.code == code
    assert reason_lines(capsys) == [f"ZERO_RESULT_REASON={reason}"]


@pytest.mark.parametrize(
    ("screener", "reason"),
    [
        (None, "universe_fetch_failed"),
        ({"error": "plan"}, "universe_fetch_failed"),
        ([], "universe_empty"),
        (
            [{"companyName": "NoSymbol Corp", "sector": "Technology"}],
            "universe_missing_required_field:symbol",
        ),
        ([_stock(" ")], "universe_missing_required_field:symbol"),
    ],
)
def test_universe_codes_exit_1(monkeypatch, tmp_path, capsys, screener, reason):
    expect_exit(monkeypatch, tmp_path, provider_for(screener), capsys, 1, reason)


def test_sector_requested_but_no_row_has_a_sector(monkeypatch, tmp_path, capsys):
    rows = [_stock("AAA", sector=None), _stock("BBB", sector="")]
    expect_exit(
        monkeypatch,
        tmp_path,
        provider_for(rows),
        capsys,
        1,
        "universe_missing_required_field:sector",
        "--sector",
        "Technology",
    )


def test_missing_sector_is_irrelevant_without_a_sector_filter(monkeypatch, tmp_path, capsys):
    rows = [_stock("AAA", sector=None)]
    expect_exit(
        monkeypatch,
        tmp_path,
        provider_for(rows, _summary(shares=5_100_000)),
        capsys,
        0,
        "no_stocks_meeting_criteria",
    )


def test_sector_matches_nothing_is_a_quiet_result(monkeypatch, tmp_path, capsys):
    expect_exit(
        monkeypatch,
        tmp_path,
        provider_for([_stock("AAA", sector="Energy")], _summary()),
        capsys,
        0,
        "no_stocks_in_sector",
        "--sector",
        "Technology",
    )


def test_only_etfs_and_funds_is_a_quiet_result(monkeypatch, tmp_path, capsys):
    rows = [
        _stock("ETF1", isEtf=True),
        _stock("FND1", isFund=True),
        _stock("DEAD", isActivelyTrading=False),
    ]
    expect_exit(
        monkeypatch, tmp_path, provider_for(rows, _summary()), capsys, 0, "no_tradable_stocks"
    )


def test_summary_fetch_failures_make_the_run_incomplete(monkeypatch, tmp_path, capsys):
    expect_exit(
        monkeypatch,
        tmp_path,
        provider_for([_stock("AAA"), _stock("BBB")], "FAIL"),
        capsys,
        1,
        "incomplete_evaluation",
    )


def test_no_13f_data_for_any_stock_is_a_data_failure(monkeypatch, tmp_path, capsys):
    expect_exit(
        monkeypatch,
        tmp_path,
        provider_for([_stock("AAA"), _stock("BBB")], None),
        capsys,
        1,
        "no_ownership_data",
    )


def test_every_stock_rejected_by_thresholds_is_a_quiet_result(monkeypatch, tmp_path, capsys):
    # +2% share change against the default 10% threshold: evaluated, then rejected.
    summary = _summary(shares=5_100_000)
    expect_exit(
        monkeypatch,
        tmp_path,
        provider_for([_stock("AAA"), _stock("BBB")], summary),
        capsys,
        0,
        "no_stocks_meeting_criteria",
    )


def test_one_failure_among_rejections_is_still_incomplete(monkeypatch, tmp_path, capsys):
    def provider(self, path, **params):
        if path == "company-screener":
            return [_stock("AAA"), _stock("BBB")]
        if params.get("symbol") == "BBB":
            self._last_error = "HTTP 503 - busy"
            return None
        return [_summary(shares=5_100_000)]

    expect_exit(monkeypatch, tmp_path, provider, capsys, 1, "incomplete_evaluation")


def test_non_empty_run_emits_no_code(monkeypatch, tmp_path, capsys):
    run_cli(monkeypatch, tmp_path, provider_for([_stock("AAA")], _summary()))
    assert reason_lines(capsys) == []


def test_unknown_reason_falls_back_to_exit_1(capsys):
    assert flow._emit_zero_result("something_new") == 1
    assert reason_lines(capsys) == ["ZERO_RESULT_REASON=something_new"]


def test_reports_are_still_written_before_a_failing_exit(monkeypatch, tmp_path, capsys):
    with pytest.raises(SystemExit):
        run_cli(monkeypatch, tmp_path, provider_for([], None), "--output", "out.json")
    assert json.loads((tmp_path / "out.json").read_text())["results"] == []


def test_error_body_without_client_error_flag_is_not_clean_missing_data(
    monkeypatch, tmp_path, capsys
):
    def provider(self, path, **params):
        if path == "company-screener":
            return [_stock("AAA"), _stock("BBB")]
        if params.get("symbol") == "BBB":
            return {"Error Message": "Exclusive Endpoint"}
        return [{"investorsHolding": 1, "lastInvestorsHolding": 1}]

    expect_exit(monkeypatch, tmp_path, provider, capsys, 1, "incomplete_evaluation")


def test_failed_newer_quarter_probe_is_not_hidden_by_an_older_summary(
    monkeypatch, tmp_path, capsys
):
    def provider(self, path, **params):
        if path == "company-screener":
            return [_stock("AAA")]
        quarter = (params["year"], params["quarter"])
        if quarter == (2026, 1):
            return []
        if quarter == (2025, 4):
            self._last_error = "HTTP 503 - busy"
            return None
        return [_summary(shares=5_100_000)]

    expect_exit(monkeypatch, tmp_path, provider, capsys, 1, "incomplete_evaluation")


def test_retry_that_recovers_clears_an_earlier_probe_failure(monkeypatch, tmp_path, capsys):
    seen = {"BBB": 0}

    def provider(self, path, **params):
        if path == "company-screener":
            return [_stock("AAA"), _stock("BBB")]
        if params["symbol"] == "BBB" and (params["year"], params["quarter"]) == (2026, 1):
            seen["BBB"] += 1
            if seen["BBB"] == 1:
                self._last_error = "HTTP 503 - busy"
                return None
        return [_summary(shares=5_100_000)]

    expect_exit(monkeypatch, tmp_path, provider, capsys, 0, "no_stocks_meeting_criteria")


@pytest.mark.parametrize(
    "bad_row",
    [None, "AAA", 42, {"symbol": "B", "sector": 42}, {"symbol": 42, "sector": "Energy"}],
)
def test_malformed_rows_are_skipped_not_a_crash(monkeypatch, tmp_path, capsys, bad_row):
    # One malformed screener row must not crash the whole screen.
    expect_exit(
        monkeypatch,
        tmp_path,
        provider_for([_stock("AAA"), bad_row], _summary()),
        capsys,
        0,
        "no_stocks_in_sector",
        "--sector",
        "Energy",
    )


@pytest.mark.parametrize("bad_row", [None, 42, {"symbol": 42, "sector": "Technology"}])
def test_valid_rows_are_still_screened_next_to_malformed_ones(
    monkeypatch, tmp_path, capsys, bad_row
):
    seen = []

    def provider(self, path, **params):
        if path == "company-screener":
            return [_stock("AAA"), bad_row]
        seen.append(params.get("symbol"))
        return [_summary()]

    run_cli(monkeypatch, tmp_path, provider, "--sector", "Technology")
    assert reason_lines(capsys) == []
    assert set(seen) == {"AAA"}
