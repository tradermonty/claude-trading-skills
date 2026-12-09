"""#969: ZERO_RESULT_REASON codes and exit codes for runs that end with no result."""

from __future__ import annotations

import json
import sys

import find_pairs
import pytest
from test_pair_trade_coverage import (
    FakeResponse,
    cointegrated_prices,
    independent_walks,
    install_http,
)


def run_main(monkeypatch, tmp_path, *argv):
    out = tmp_path / "pairs.json"
    monkeypatch.setattr(
        sys, "argv", ["find_pairs.py", "--api-key", "k", "--output", str(out), *argv]
    )
    find_pairs.main()
    return out


def reason_lines(capsys):
    return [ln for ln in capsys.readouterr().err.splitlines() if ln.startswith("ZERO_RESULT")]


def batch_of(series, failures=()):
    batch = find_pairs.PriceBatch()
    batch.update(series)
    batch.provider_failures.extend(failures)
    return batch


@pytest.mark.parametrize(
    ("response", "reason"),
    [
        (FakeResponse(500, None), "universe_fetch_failed"),
        (FakeResponse(200, {"unexpected": "shape"}), "universe_fetch_failed"),
        (FakeResponse(200, []), "universe_empty"),
        (
            FakeResponse(200, [{"companyName": "NoSymbol"}, {"symbol": " "}]),
            "universe_missing_required_field:symbol",
        ),
    ],
)
def test_sector_universe_codes_exit_1(monkeypatch, tmp_path, capsys, response, reason):
    install_http(monkeypatch, find_pairs, lambda url, **kw: response)
    with pytest.raises(SystemExit) as exc:
        run_main(monkeypatch, tmp_path, "--sector", "Energy")
    assert exc.value.code == 1
    assert reason_lines(capsys) == [f"ZERO_RESULT_REASON={reason}"]
    assert not (tmp_path / "pairs.json").exists()


def test_too_few_series_without_provider_failure(monkeypatch, tmp_path, capsys):
    a, _ = cointegrated_prices()
    monkeypatch.setattr(find_pairs, "fetch_price_data_batch", lambda *_a: batch_of({"AAA": a}))
    with pytest.raises(SystemExit) as exc:
        run_main(monkeypatch, tmp_path, "--symbols", "AAA,BBB")
    assert exc.value.code == 1
    assert reason_lines(capsys) == ["ZERO_RESULT_REASON=insufficient_price_history"]


def test_too_few_series_after_provider_failure(monkeypatch, tmp_path, capsys):
    a, _ = cointegrated_prices()
    monkeypatch.setattr(
        find_pairs, "fetch_price_data_batch", lambda *_a: batch_of({"AAA": a}, ["BBB"])
    )
    with pytest.raises(SystemExit) as exc:
        run_main(monkeypatch, tmp_path, "--symbols", "AAA,BBB")
    assert exc.value.code == 1
    assert reason_lines(capsys) == ["ZERO_RESULT_REASON=incomplete_evaluation"]


def test_no_pairs_with_provider_failure_is_incomplete_but_writes_the_report(
    monkeypatch, tmp_path, capsys
):
    a, b = independent_walks()
    monkeypatch.setattr(
        find_pairs, "fetch_price_data_batch", lambda *_a: batch_of({"AAA": a, "BBB": b}, ["CCC"])
    )
    with pytest.raises(SystemExit) as exc:
        run_main(monkeypatch, tmp_path, "--symbols", "AAA,BBB,CCC", "--min-correlation", "0")
    assert exc.value.code == 1
    assert reason_lines(capsys) == ["ZERO_RESULT_REASON=incomplete_evaluation"]
    assert json.loads((tmp_path / "pairs.json").read_text())["pairs"] == []


def test_no_pairs_with_complete_evaluation_is_a_quiet_result(monkeypatch, tmp_path, capsys):
    a, b = independent_walks()
    monkeypatch.setattr(
        find_pairs, "fetch_price_data_batch", lambda *_a: batch_of({"AAA": a, "BBB": b})
    )
    out = run_main(monkeypatch, tmp_path, "--symbols", "AAA,BBB", "--min-correlation", "0")
    assert reason_lines(capsys) == ["ZERO_RESULT_REASON=no_cointegrated_pairs"]
    assert json.loads(out.read_text())["pairs"] == []


def test_plain_dict_batch_from_older_callers_is_treated_as_complete(monkeypatch, tmp_path, capsys):
    a, b = independent_walks()
    monkeypatch.setattr(find_pairs, "fetch_price_data_batch", lambda *_a: {"AAA": a, "BBB": b})
    run_main(monkeypatch, tmp_path, "--symbols", "AAA,BBB", "--min-correlation", "0")
    assert reason_lines(capsys) == ["ZERO_RESULT_REASON=no_cointegrated_pairs"]


def test_non_empty_run_emits_no_code(monkeypatch, tmp_path, capsys):
    a, b = cointegrated_prices()
    monkeypatch.setattr(
        find_pairs, "fetch_price_data_batch", lambda *_a: batch_of({"AAA": a, "BBB": b})
    )
    run_main(monkeypatch, tmp_path, "--symbols", "AAA,BBB", "--min-correlation", "0.5")
    assert reason_lines(capsys) == []


def test_batch_separates_provider_failure_from_short_history(monkeypatch):
    short = [
        {"symbol": "SHORT", "date": f"2025-01-{d:02d}", "adjClose": 10.0 + d} for d in range(1, 6)
    ]

    def handler(url, **kwargs):
        if "DOWN" in url + str(kwargs.get("params")):
            return FakeResponse(500, None)
        return FakeResponse(200, short)

    install_http(monkeypatch, find_pairs, handler)
    monkeypatch.setattr(find_pairs.time, "sleep", lambda _: None)
    batch = find_pairs.fetch_price_data_batch(["DOWN", "SHORT"], "k", 730)
    assert dict(batch) == {}
    assert batch.provider_failures == ["DOWN"]


def test_unknown_reason_falls_back_to_exit_1(capsys):
    assert find_pairs._emit_zero_result("something_new") == 1
    assert reason_lines(capsys) == ["ZERO_RESULT_REASON=something_new"]


def test_fallback_that_clears_client_error_flags_still_counts_as_failure(
    monkeypatch, tmp_path, capsys
):
    a, b = independent_walks()
    series = {"AAA": a, "BBB": b}
    monkeypatch.setattr(
        find_pairs, "fetch_historical_prices", lambda symbol, *args, **kw: series.get(symbol)
    )
    monkeypatch.setattr(find_pairs.time, "sleep", lambda _: None)
    with pytest.raises(SystemExit) as exc:
        run_main(monkeypatch, tmp_path, "--symbols", "AAA,BBB,CCC", "--min-correlation", "0")
    assert exc.value.code == 1
    assert reason_lines(capsys) == ["ZERO_RESULT_REASON=incomplete_evaluation"]
