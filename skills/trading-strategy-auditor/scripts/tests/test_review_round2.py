"""Second independent review: strategy-side ruin, authorization redaction, income windows."""

from datetime import date

import auditor_redact as rd
import auditor_stats as st
import test_income_measure as tim

P = 252


# --- 1. break-even: strategy-side ruin is a non-positive improvement, not "undefined" ----------


def _breakeven(turnover):
    n = 260
    return st.breakeven_cost(
        [0.001] * n, [0.0005] * n, [turnover] * n, [0.0] * n, "cagr", "higher_is_better", P
    )


def test_strategy_side_ruin_during_bisection_still_gives_the_break_even():
    c_star, note = _breakeven(25.0)
    assert c_star is not None, note
    assert abs(c_star - 0.2) < 1e-6  # 0.0005 / (1e-4 * 25) bps, analytic


def test_a_milder_turnover_keeps_its_break_even():
    c_star, _ = _breakeven(20.0)
    assert abs(c_star - 0.25) < 1e-6


def test_comparator_side_ruin_is_still_undefined():
    n = 260
    c_star, note = st.breakeven_cost(
        [0.001] * n, [0.0005] * n, [0.0] * n, [25.0] * n, "cagr", "higher_is_better", P
    )
    assert c_star is None
    assert "no break-even" in note


def test_strategy_already_ruined_at_zero_cost_is_undefined():
    n = 40
    c_star, note = st.breakeven_cost(
        [-1.5] * n, [0.0005] * n, [1.0] * n, [0.0] * n, "cagr", "higher_is_better", P
    )
    assert c_star is None
    assert "undefined" in note


# --- 2. authorization header redaction --------------------------------------------------------


def test_authorization_basic_credential_is_redacted_in_both_forms():
    for text in (
        "Authorization: Basic dXNlcjpwYXNz",
        "authorization=Basic dXNlcjpwYXNz",
        "AUTHORIZATION : basic dXNlcjpwYXNz",
    ):
        clean, count = rd.redact(text)
        assert "dXNlcjpwYXNz" not in clean, text
        assert count >= 1


def test_authorization_other_schemes_and_plain_values_are_redacted():
    for text in (
        "Authorization: Bearer abcdef",
        "authorization: Token qwerty",
        "authorization=abc",
    ):
        clean, _ = rd.redact(text)
        for secret in ("abcdef", "qwerty", "=abc"):
            assert secret not in clean, text


def test_ordinary_prose_with_basic_is_untouched():
    for text in (
        "basic momentum strategy",
        "Basic idea of the test",
        "A basic momentum strategy with a basic idea",
    ):
        clean, count = rd.redact(text)
        assert clean == text
        assert count == 0


# --- 3. income measure: window slack and the two-window requirement ---------------------------


def _weekday_case(tmp_path, start, end, dists):
    case = tim._income_case(tmp_path, dists, start, end)
    return case


def test_two_year_history_on_a_non_trading_window_start_has_two_full_windows(tmp_path):
    start, end = date(2023, 1, 3), date(2024, 12, 31)
    dists = [date(2023, 6, 15), date(2023, 12, 15), date(2024, 6, 15), date(2024, 12, 15)]
    probe = tim._measure(tmp_path, _weekday_case(tmp_path, start, end, dists))
    assert probe["status"] == "PASS"
    obs = probe["observed"]
    assert obs["full_windows"] == 2
    assert obs["window_start_slack_days"] == 7
    assert obs["trailing_12m_totals"] == [0.5, 0.5]


def test_window_starting_more_than_the_slack_before_the_series_is_partial(tmp_path):
    start, end = date(2023, 1, 12), date(2024, 12, 31)
    probe = tim._measure(tmp_path, _weekday_case(tmp_path, start, end, [date(2024, 6, 15)]))
    assert probe["status"] == "NOT_TESTED"
    assert "fewer than two full trailing 12-month windows" in probe["reason"]


def test_history_under_twelve_months_is_not_tested_with_the_window_reason(tmp_path):
    start, end = date(2024, 1, 2), date(2024, 9, 30)
    probe = tim._measure(tmp_path, _weekday_case(tmp_path, start, end, [date(2024, 6, 15)]))
    assert probe["status"] == "NOT_TESTED"
    assert "fewer than two full trailing 12-month windows" in probe["reason"]


def test_one_full_window_is_not_enough_to_judge_a_cut(tmp_path):
    probe = tim._measure(tmp_path, tim._income_case(tmp_path, tim.QUARTERLY))
    assert probe["status"] == "NOT_TESTED"
    assert "fewer than two full trailing 12-month windows" in probe["reason"]
