"""ZERO_RESULT_REASON codes for screen_cot_crowding.py (Issue #969)."""

from argparse import Namespace
from datetime import date, timedelta

import pytest
import screen_cot_crowding as screener

AS_OF = date(2026, 7, 7)


def make_rows(count, long_start=1000, drop_fields=False, flat=False):
    rows = []
    for i in range(count):
        day = (AS_OF - timedelta(weeks=count - 1 - i)).strftime("%Y-%m-%d")
        row = {"date": day, "name": "S&P", "openInterestAll": 1000}
        if not drop_fields:
            row["noncommPositionsLongAll"] = long_start + (0 if flat else i * 10)
            row["noncommPositionsShortAll"] = 100
        rows.append(row)
    return rows


def crowded_rows():
    """Strictly rising net position: current is the lookback maximum -> CROWDED_LONG."""
    return make_rows(6)


def neutral_rows():
    """Last 4 weeks (the lookback) end at the window midpoint -> COT Index 50 -> NEUTRAL."""
    shaped = make_rows(6)
    for row, value in zip(shaped, [0, 0, 100, 400, 0, 200]):
        row["noncommPositionsLongAll"] = 100 + value
    return shaped


class FakeClient:
    api_calls_made = 0

    def __init__(self, reports=None, universe=None, list_error=None, **kwargs):
        self.reports = reports or {}
        self.universe = universe
        self.list_error = list_error

    def get_report(self, symbol, from_date, to_date):
        value = self.reports.get(symbol, ([], "HTTP 402 - plan restriction"))
        return value

    def get_market_list(self):
        if self.list_error:
            raise RuntimeError(self.list_error)
        return self.universe or []


def run(monkeypatch, capsys, tmp_path, reports, symbols="ES,NQ", **client_kwargs):
    args = Namespace(
        symbols=symbols,
        core=False,
        as_of=AS_OF.strftime("%Y-%m-%d"),
        lookback_weeks=4,
        short_lookback_weeks=2,
        threshold_high=90,
        threshold_low=10,
        api_key="fictional-key",  # pragma: allowlist secret
        sleep_seconds=0,
        output_dir=str(tmp_path),
        format="json",
    )
    monkeypatch.setattr(screener, "parse_arguments", lambda: args)
    monkeypatch.setattr(
        screener, "CotClient", lambda **kw: FakeClient(reports=reports, **client_kwargs)
    )
    code = 0
    try:
        screener.main()
    except SystemExit as exc:
        code = exc.code
    err = capsys.readouterr().err
    lines = [line for line in err.splitlines() if line.startswith("ZERO_RESULT_REASON=")]
    return code, lines, err


def test_universe_empty(monkeypatch, capsys, tmp_path):
    code, lines, _ = run(monkeypatch, capsys, tmp_path, {}, symbols=None, universe=[])
    assert code == 1
    assert lines == ["ZERO_RESULT_REASON=universe_empty"]


def test_universe_fetch_failed(monkeypatch, capsys, tmp_path):
    code, lines, _ = run(
        monkeypatch, capsys, tmp_path, {}, symbols=None, list_error="Failed to fetch: HTTP 402"
    )
    assert code == 1
    assert lines == ["ZERO_RESULT_REASON=universe_fetch_failed"]


def test_all_fetch_failed_keeps_plan_hint(monkeypatch, capsys, tmp_path):
    code, lines, err = run(monkeypatch, capsys, tmp_path, {})
    assert code == 1
    assert lines == ["ZERO_RESULT_REASON=all_fetch_failed"]
    assert "plan restriction" in err


def test_all_markets_returned_no_rows_is_fetch_failure(monkeypatch, capsys, tmp_path):
    reports = {"ES": ([], None), "NQ": ([], None)}
    code, lines, _ = run(monkeypatch, capsys, tmp_path, reports)
    assert code == 1
    assert lines == ["ZERO_RESULT_REASON=all_fetch_failed"]


def test_missing_required_field(monkeypatch, capsys, tmp_path):
    reports = {s: (make_rows(6, drop_fields=True), None) for s in ("ES", "NQ")}
    code, lines, _ = run(monkeypatch, capsys, tmp_path, reports)
    assert code == 1
    assert lines == ["ZERO_RESULT_REASON=missing_required_field:noncommPositions"]


def test_null_required_field_values_count_as_missing(monkeypatch, capsys, tmp_path):
    rows = make_rows(6)
    for row in rows:
        row["noncommPositionsLongAll"] = None
    reports = {s: (list(rows), None) for s in ("ES", "NQ")}
    code, lines, _ = run(monkeypatch, capsys, tmp_path, reports)
    assert code == 1
    assert lines == ["ZERO_RESULT_REASON=missing_required_field:noncommPositions"]


def test_insufficient_history_every_market(monkeypatch, capsys, tmp_path):
    reports = {s: (make_rows(3), None) for s in ("ES", "NQ")}
    code, lines, _ = run(monkeypatch, capsys, tmp_path, reports)
    assert code == 1
    assert lines == [
        "ZERO_RESULT_REASON=insufficient_history_all_markets"  # pragma: allowlist secret
    ]


def test_flat_window_is_not_a_quiet_day(monkeypatch, capsys, tmp_path):
    reports = {s: (make_rows(6, flat=True), None) for s in ("ES", "NQ")}
    code, lines, _ = run(monkeypatch, capsys, tmp_path, reports)
    assert code == 1
    assert lines == ["ZERO_RESULT_REASON=incomplete_evaluation"]


def test_mixed_skips_and_nothing_analyzed_is_incomplete(monkeypatch, capsys, tmp_path):
    reports = {"ES": (make_rows(3), None)}
    code, lines, _ = run(monkeypatch, capsys, tmp_path, reports)
    assert code == 1
    assert lines == ["ZERO_RESULT_REASON=incomplete_evaluation"]


def test_all_neutral_is_quiet(monkeypatch, capsys, tmp_path):
    reports = {s: (neutral_rows(), None) for s in ("ES", "NQ")}
    code, lines, _ = run(monkeypatch, capsys, tmp_path, reports)
    assert code == 0
    assert lines == ["ZERO_RESULT_REASON=no_crowded_markets"]


def test_neutral_with_skipped_market_is_incomplete(monkeypatch, capsys, tmp_path):
    reports = {"ES": (neutral_rows(), None)}  # NQ falls through to a fetch failure
    code, lines, _ = run(monkeypatch, capsys, tmp_path, reports)
    assert code == 1
    assert lines == ["ZERO_RESULT_REASON=incomplete_evaluation"]


def test_crowded_market_emits_no_reason_even_with_skips(monkeypatch, capsys, tmp_path):
    reports = {"ES": (crowded_rows(), None)}
    code, lines, _ = run(monkeypatch, capsys, tmp_path, reports)
    assert code == 0
    assert lines == []


def test_reports_still_written_on_failure_exit(monkeypatch, capsys, tmp_path):
    code, _, _ = run(monkeypatch, capsys, tmp_path, {})
    assert code == 1
    assert (tmp_path / "cot_crowding_2026-07-07.json").exists()


def test_compute_semantics_unchanged_for_present_data():
    from cot_index import compute_net_position

    assert compute_net_position({"noncommPositionsLongAll": 10, "noncommPositionsShortAll": 4}) == 6
    assert compute_net_position({}) == 0


def test_unknown_reason_falls_back_to_exit_1():
    assert screener._emit_zero_result("something_new") == 1


def test_emit_writes_single_line(capsys):
    assert screener._emit_zero_result("no_crowded_markets") == 0
    assert capsys.readouterr().err == "ZERO_RESULT_REASON=no_crowded_markets\n"


@pytest.mark.parametrize(
    "code",
    [
        "universe_empty",
        "universe_fetch_failed",
        "all_fetch_failed",
        "missing_required_field:noncommPositions",
        "insufficient_history_all_markets",
        "incomplete_evaluation",
    ],
)
def test_failure_codes_exit_1(code):
    assert screener._ZERO_RESULT_REASONS[code] == 1
