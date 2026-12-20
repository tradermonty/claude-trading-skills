"""Offline end-to-end checks of pair decisions and unavailable comparisons (#923)."""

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


def run_screen(monkeypatch, tmp_path, capsys, *args, exit_code=0):
    output = tmp_path / "screen.json"
    monkeypatch.setattr(
        sys, "argv", ["find_pairs.py", "--api-key", "demo", "--output", str(output), *args]
    )
    if exit_code:
        with pytest.raises(SystemExit) as exc:
            find_pairs.main()
        assert exc.value.code == exit_code
    else:
        find_pairs.main()
    captured = capsys.readouterr()
    if output.exists():
        payload = json.loads(output.read_text(encoding="utf-8"))
    else:
        payload = json.loads(
            next(line for line in captured.out.splitlines() if line.startswith("{"))
        )
    return payload, captured


def assert_coverage(payload, size, evaluated, reasons, verdict):
    from evaluation_coverage import validate_evaluation_coverage

    block = payload["evaluation_coverage"]
    assert validate_evaluation_coverage(block) == []
    assert block["universe_size"] == size
    assert block["evaluated"] == evaluated
    assert block["not_evaluated_reasons"] == reasons
    assert block["verdict"] == verdict


@pytest.mark.parametrize(
    ("status", "reasons"),
    [
        (500, {"provider_error": 3}),
        (429, {"rate_limited": 2, "not_requested": 1}),
    ],
)
def test_all_fetches_fail_preserves_no_file_exit_and_exposes_coverage(
    monkeypatch, tmp_path, capsys, status, reasons
):
    calls = install_http(monkeypatch, find_pairs, lambda *_a, **_k: FakeResponse(status))
    payload, output = run_screen(
        monkeypatch, tmp_path, capsys, "--symbols", "AAA,BBB,CCC", exit_code=1
    )
    assert not (tmp_path / "screen.json").exists()
    assert_coverage(payload, 3, 0, reasons, "not_evaluable")
    assert "0 / 3" in output.out and "undetermined" in output.out
    assert "ZERO_RESULT_REASON=incomplete_evaluation" in output.err
    if status == 429:
        assert len(calls) == 2  # one symbol and its retry, no further HTTP


def test_sector_counts_all_distinct_pairs_even_when_two_legs_are_unavailable(
    monkeypatch, tmp_path, capsys
):
    a, b = cointegrated_prices()
    data = {"AAA": a, "BBB": b, "SHORT": a.iloc[:249], "LOST": None}
    fetched = []

    def fetch(symbol, *args, **kwargs):
        fetched.append(symbol)
        return data[symbol]

    stocks = [{"symbol": s} for s in ["AAA", "BBB", "LOST", "SHORT", "AAA"]]
    monkeypatch.setattr(find_pairs, "fetch_sector_stocks", lambda *_: stocks)
    monkeypatch.setattr(find_pairs, "fetch_historical_prices", fetch)
    monkeypatch.setattr(find_pairs.time, "sleep", lambda _: None)
    payload, output = run_screen(monkeypatch, tmp_path, capsys, "--sector", "Technology")
    assert fetched == ["AAA", "BBB", "LOST", "SHORT"]
    assert_coverage(payload, 6, 1, {"provider_error": 3, "insufficient_history": 2}, "partial")
    assert [pair["pair"] for pair in payload["pairs"]] == ["AAA/BBB"]
    assert payload["metadata"]["total_pairs"] == 1
    assert "data_provenance" in payload
    assert "1 / 6" in output.out and "partial" in output.out
    assert "ZERO_RESULT_REASON=" not in output.err


@pytest.mark.parametrize("threshold", ["1", "0"])
def test_threshold_rejection_and_negative_adf_are_both_evaluated(
    monkeypatch, tmp_path, capsys, threshold
):
    a, b = independent_walks()
    monkeypatch.setattr(find_pairs, "fetch_price_data_batch", lambda *_: {"AAA": a, "BBB": b})
    payload, output = run_screen(
        monkeypatch, tmp_path, capsys, "--symbols", "AAA,bbb,AAA", "--min-correlation", threshold
    )
    assert_coverage(payload, 1, 1, {}, "complete")
    assert payload["pairs"] == []
    assert "1 / 1" in output.out and "undetermined" not in output.out
    assert "ZERO_RESULT_REASON=no_cointegrated_pairs" in output.err


def test_short_history_makes_zero_result_undetermined(monkeypatch, tmp_path, capsys):
    a, b = independent_walks()
    data = {"AAA": a, "BBB": b, "SHORT": a.iloc[:249]}
    monkeypatch.setattr(find_pairs, "fetch_historical_prices", lambda s, *a, **k: data[s])
    monkeypatch.setattr(find_pairs.time, "sleep", lambda _: None)
    payload, output = run_screen(
        monkeypatch, tmp_path, capsys, "--symbols", "AAA,BBB,SHORT", exit_code=1
    )
    assert_coverage(payload, 3, 1, {"insufficient_history": 2}, "partial")
    assert payload["pairs"] == []
    assert "undetermined" in output.out and "No cointegrated pairs found" not in output.out
    assert "ZERO_RESULT_REASON=incomplete_evaluation" in output.err


@pytest.mark.parametrize("stage", ["alignment", "beta", "adf", "nonfinite_adf", "exception"])
def test_failed_pair_analysis_never_becomes_a_clean_rejection(monkeypatch, tmp_path, capsys, stage):
    a, b = cointegrated_prices()
    if stage == "alignment":
        b.index = b.index.shift(300)
    elif stage == "beta":
        monkeypatch.setattr(find_pairs, "calculate_beta", lambda *_: {"beta": float("inf")})
    elif stage == "adf":
        monkeypatch.setattr(find_pairs, "test_cointegration", lambda *_: None)
    elif stage == "nonfinite_adf":
        monkeypatch.setattr(find_pairs, "test_cointegration", lambda *_: {"p_value": float("nan")})
    else:

        def failed(*args):
            raise ValueError("internal detail")

        monkeypatch.setattr(find_pairs, "calculate_correlation", failed)
    monkeypatch.setattr(find_pairs, "fetch_price_data_batch", lambda *_: {"AAA": a, "BBB": b})
    payload, output = run_screen(monkeypatch, tmp_path, capsys, "--symbols", "AAA,BBB", exit_code=1)
    assert_coverage(payload, 1, 0, {"analysis_failed": 1}, "not_evaluable")
    assert payload["pairs"] == []
    assert "internal detail" not in json.dumps(payload)
    assert "undetermined" in output.out and "Lowering --min-correlation" not in output.out
    assert "ZERO_RESULT_REASON=incomplete_evaluation" in output.err
