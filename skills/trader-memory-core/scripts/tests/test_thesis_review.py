"""Tests for thesis_review.py — review, postmortem, and MAE/MFE."""

import json
from pathlib import Path

import pytest
import thesis_review
import thesis_store

# -- Helpers -------------------------------------------------------------------


def _make_thesis_data(**overrides):
    data = {
        "ticker": "AAPL",
        "thesis_type": "dividend_income",
        "thesis_statement": "AAPL dividend test thesis",
        "origin": {"skill": "test", "output_file": "test.json"},
    }
    data.update(overrides)
    return data


_ACTIVE_COUNTER = 0


def _create_active_thesis(
    state_dir: Path, entry_price=150.0, entry_date="2026-03-01T10:00:00+00:00"
):
    """Create a thesis in ACTIVE state with entry data."""
    global _ACTIVE_COUNTER
    _ACTIVE_COUNTER += 1
    data = _make_thesis_data(thesis_statement=f"test thesis #{_ACTIVE_COUNTER}")
    tid = thesis_store.register(state_dir, data)
    thesis_store.transition(state_dir, tid, "ENTRY_READY", "ok")
    thesis_store.open_position(state_dir, tid, entry_price, entry_date, shares=10)
    return tid


def _create_closed_thesis(state_dir: Path, entry_price=150.0, exit_price=165.0, pnl_pct=10.0):
    """Create a thesis in CLOSED state."""
    tid = _create_active_thesis(state_dir, entry_price)
    thesis_store.close(state_dir, tid, "target_hit", exit_price, "2026-04-01T10:00:00+00:00")
    return tid


class MockPriceAdapter:
    """Mock adapter returning fixed prices."""

    def __init__(self, prices):
        self.prices = prices

    def get_daily_closes(self, ticker, from_date, to_date):
        return self.prices


# -- Tests: list_review_due ---------------------------------------------------


def test_list_review_due_filters_correctly(tmp_path: Path):
    """list_review_due: in-range returned, out-of-range excluded."""
    state_dir = tmp_path / "theses"

    tid1 = thesis_store.register(state_dir, _make_thesis_data(ticker="AAPL"))
    tid2 = thesis_store.register(state_dir, _make_thesis_data(ticker="MSFT"))

    # Set tid1 as due, tid2 as not due
    thesis_store.update(state_dir, tid1, {"monitoring": {"next_review_date": "2026-03-01"}})
    thesis_store.update(state_dir, tid2, {"monitoring": {"next_review_date": "2026-06-01"}})

    due = thesis_store.list_review_due(state_dir, "2026-03-14")
    tids = [d["thesis_id"] for d in due]
    assert tid1 in tids
    assert tid2 not in tids


# -- Tests: compute_mae_mfe ---------------------------------------------------


def test_compute_mae_mfe_with_mock_adapter(tmp_path: Path):
    """compute_mae_mfe: mock adapter → correct MAE/MFE values."""
    state_dir = tmp_path / "theses"
    tid = _create_closed_thesis(state_dir, entry_price=150.0, exit_price=165.0)
    thesis = thesis_store.get(state_dir, tid)

    adapter = MockPriceAdapter(
        [
            {"date": "2026-03-01", "close": 150.0},
            {"date": "2026-03-05", "close": 145.0},  # MAE: -3.33%
            {"date": "2026-03-15", "close": 170.0},  # MFE: +13.33%
            {"date": "2026-04-01", "close": 165.0},
        ]
    )

    result = thesis_review.compute_mae_mfe(thesis, adapter)
    assert result["mae_pct"] == pytest.approx(-3.33, abs=0.01)
    assert result["mfe_pct"] == pytest.approx(13.33, abs=0.01)
    assert result["mae_mfe_source"] == "fmp_eod"


def test_compute_mae_mfe_no_adapter_returns_nulls(tmp_path: Path):
    """compute_mae_mfe: adapter=None → null values, no error."""
    state_dir = tmp_path / "theses"
    tid = _create_closed_thesis(state_dir)
    thesis = thesis_store.get(state_dir, tid)

    result = thesis_review.compute_mae_mfe(thesis, None)
    assert result["mae_pct"] is None
    assert result["mfe_pct"] is None
    assert result["mae_mfe_source"] is None


# -- Tests: generate_postmortem ------------------------------------------------


def test_generate_postmortem_rejects_active(tmp_path: Path):
    """generate_postmortem should reject non-CLOSED/INVALIDATED theses."""
    state_dir = tmp_path / "theses"
    tid = _create_active_thesis(state_dir)

    with pytest.raises(ValueError, match="CLOSED or INVALIDATED"):
        thesis_review.generate_postmortem(tid, str(state_dir))


def test_generate_postmortem_allows_invalidated(tmp_path: Path):
    """generate_postmortem should work for INVALIDATED theses."""
    state_dir = tmp_path / "theses"
    journal_dir = tmp_path / "journal"
    tid = thesis_store.register(state_dir, _make_thesis_data())
    thesis_store.terminate(state_dir, tid, "INVALIDATED", "kill criteria")

    pm_path = thesis_review.generate_postmortem(tid, str(state_dir), journal_dir=str(journal_dir))
    content = Path(pm_path).read_text()
    assert "INVALIDATED" in content


def test_generate_postmortem_contains_pnl(tmp_path: Path):
    """generate_postmortem: output contains pnl and holding_days."""
    state_dir = tmp_path / "theses"
    journal_dir = tmp_path / "journal"

    tid = _create_closed_thesis(state_dir, entry_price=150.0, exit_price=165.0)

    pm_path = thesis_review.generate_postmortem(tid, str(state_dir), journal_dir=str(journal_dir))

    content = Path(pm_path).read_text()
    assert "Postmortem:" in content
    assert "AAPL" in content
    assert "10.0%" in content  # pnl_pct
    assert "target_hit" in content
    assert "31" in content  # holding_days


def test_generate_postmortem_with_adapter(tmp_path: Path):
    """generate_postmortem: with price adapter updates MAE/MFE."""
    state_dir = tmp_path / "theses"
    journal_dir = tmp_path / "journal"

    tid = _create_closed_thesis(state_dir, entry_price=150.0, exit_price=165.0)
    outcome_before = thesis_store.get(state_dir, tid)["outcome"]
    lifecycle_before = {
        key: outcome_before[key] for key in ("pnl_dollars", "pnl_pct", "holding_days")
    }

    adapter = MockPriceAdapter(
        [
            {"date": "2026-03-01", "close": 150.0},
            {"date": "2026-03-10", "close": 140.0},
            {"date": "2026-03-20", "close": 172.0},
        ]
    )

    thesis_review.generate_postmortem(
        tid, str(state_dir), price_adapter=adapter, journal_dir=str(journal_dir)
    )

    # Verify thesis was updated
    thesis = thesis_store.get(state_dir, tid)
    assert thesis["outcome"]["mae_pct"] is not None
    assert thesis["outcome"]["mfe_pct"] is not None
    assert {
        key: thesis["outcome"][key] for key in ("pnl_dollars", "pnl_pct", "holding_days")
    } == lifecycle_before


# -- Tests: summary_stats -----------------------------------------------------


def test_summary_stats_three_theses(tmp_path: Path):
    """summary_stats: 3 closed theses → correct win rate."""
    state_dir = tmp_path / "theses"

    # Win (10%)
    _create_closed_thesis(state_dir, entry_price=100.0, exit_price=110.0)
    # Win (5%)
    _create_closed_thesis(state_dir, entry_price=100.0, exit_price=105.0)
    # Loss (-10%)
    tid3 = _create_active_thesis(state_dir, entry_price=100.0)
    thesis_store.close(state_dir, tid3, "stop_hit", 90.0, "2026-04-01T10:00:00+00:00")

    stats = thesis_review.summary_stats(str(state_dir))
    assert stats["count"] == 3
    assert stats["win_rate"] == pytest.approx(0.6667, abs=0.001)
    assert stats["avg_pnl_pct"] == pytest.approx(1.67, abs=0.01)


def test_summary_stats_includes_invalidated_with_pnl(tmp_path: Path):
    """summary_stats should include INVALIDATED theses that have P&L."""
    state_dir = tmp_path / "theses"

    # 1 closed win (+10%)
    _create_closed_thesis(state_dir, entry_price=100.0, exit_price=110.0)

    # 1 invalidated with P&L (-5%)
    tid2 = _create_active_thesis(state_dir, entry_price=100.0)
    thesis_store.terminate(
        state_dir,
        tid2,
        "INVALIDATED",
        "kill criteria",
        actual_price=95.0,
        actual_date="2026-04-01T10:00:00+00:00",
    )

    # 1 invalidated without P&L (IDEA → INVALIDATED, no position)
    data = _make_thesis_data(thesis_statement="no position thesis")
    tid3 = thesis_store.register(state_dir, data)
    thesis_store.terminate(state_dir, tid3, "INVALIDATED", "not interested")

    stats = thesis_review.summary_stats(str(state_dir))
    assert stats["count"] == 2  # only those with P&L
    assert stats["win_rate"] == 0.5  # 1 win, 1 loss
    assert stats["avg_pnl_pct"] == pytest.approx(2.5, abs=0.01)  # (10 + -5) / 2


def _close_trades(state_dir: Path, trades, exit_date="2026-04-01T10:00:00+00:00"):
    """Open and close one long equity thesis per (entry, exit, shares) tuple."""
    outcomes = []
    for number, (entry_price, exit_price, shares) in enumerate(trades):
        tid = thesis_store.register(
            state_dir, _make_thesis_data(thesis_statement=f"win-rate trade {number}")
        )
        thesis_store.transition(state_dir, tid, "ENTRY_READY", "ok")
        thesis_store.open_position(
            state_dir, tid, entry_price, "2026-03-01T10:00:00+00:00", shares=shares
        )
        closed = thesis_store.close(state_dir, tid, "manual", exit_price, exit_date)
        outcomes.append(closed["outcome"])
    return outcomes


def _reported_win_rates(state_dir: Path, month="2026-04"):
    """Return win rates from the summary, its per-type row and the monthly report."""
    stats = thesis_review.summary_stats(str(state_dir))
    by_type = stats["by_type"]["dividend_income"]
    report = Path(thesis_review.monthly_report(str(state_dir), month)).read_text(encoding="utf-8")
    monthly = next(line for line in report.splitlines() if line.startswith("- Win rate: "))
    return stats["win_rate"], by_type["win_rate"], monthly.removeprefix("- Win rate: ")


@pytest.mark.parametrize(
    ("trades", "expected"),
    [
        # +$100, $0, -$50: one win in three trades
        ([(100.0, 110.0, 10), (100.0, 100.0, 10), (100.0, 95.0, 10)], 0.3333),
        # +$100, -$1 on a $50,000 position (pnl_pct rounds to -0.0): one win in two
        ([(100.0, 110.0, 10), (500.0, 499.99, 100)], 0.5),
        # +$1 on a $50,000 position (pnl_pct rounds to 0.0), -$50: one win in two
        ([(500.0, 500.01, 100), (100.0, 95.0, 10)], 0.5),
        # every trade breakeven: no wins, and no division by zero
        ([(100.0, 100.0, 10), (50.0, 50.0, 4)], 0.0),
    ],
    ids=["breakeven", "tiny-loss", "tiny-gain", "all-breakeven"],
)
def test_win_rate_counts_only_positive_pnl(tmp_path: Path, trades, expected):
    """A win is P&L above zero in the summary, by type and in the monthly report."""
    state_dir = tmp_path / "theses"
    _close_trades(state_dir, trades)

    assert _reported_win_rates(state_dir) == (expected, expected, str(expected))


def test_tiny_pnl_is_rounded_to_zero_percent(tmp_path: Path):
    """Real closes store a zero pnl_pct next to a nonzero pnl_dollars."""
    loss, gain = _close_trades(tmp_path / "theses", [(500.0, 499.99, 100), (500.0, 500.01, 100)])

    assert (loss["pnl_dollars"], loss["pnl_pct"]) == (-1.0, 0.0)
    assert (gain["pnl_dollars"], gain["pnl_pct"]) == (1.0, 0.0)


@pytest.mark.parametrize(
    ("final_price", "expected"),
    [
        (90.0, 0.0),  # trim +$50, final leg -$50: breakeven overall
        (89.0, 0.0),  # trim +$50, final leg -$55: -$5 overall
        (91.0, 1.0),  # trim +$50, final leg -$45: +$5 overall
    ],
)
def test_win_rate_uses_cumulative_pnl_after_trim(tmp_path: Path, final_price, expected):
    """A trimmed trade is classified on all its legs, not on the last one."""
    state_dir = tmp_path / "theses"
    opened = "2026-03-01T10:00:00+00:00"
    tid = thesis_store.register(state_dir, _make_thesis_data(_source_date="2026-03-01"))
    thesis_store.transition(state_dir, tid, "ENTRY_READY", "ok", event_date=opened)
    thesis_store.open_position(state_dir, tid, 100.0, opened, shares=10, event_date=opened)
    thesis_store.trim(state_dir, tid, 5, 110.0, "2026-03-15T10:00:00+00:00")
    thesis_store.close(state_dir, tid, "manual", final_price, "2026-04-01T10:00:00+00:00")

    assert _reported_win_rates(state_dir) == (expected, expected, str(expected))


@pytest.mark.parametrize(
    ("outcome", "expected"),
    [
        ({"pnl_dollars": 1.0, "pnl_pct": 0.0}, True),
        ({"pnl_dollars": -1.0, "pnl_pct": -0.0}, False),
        ({"pnl_dollars": 0.0, "pnl_pct": 0.0}, False),
        ({"pnl_dollars": None, "pnl_pct": 2.0}, True),
        ({"pnl_pct": 2.0}, True),
        ({"pnl_pct": 0.0}, False),
        ({"pnl_pct": -2.0}, False),
        ({"pnl_dollars": None, "pnl_pct": None}, False),
    ],
)
def test_is_win_prefers_dollars_and_falls_back_to_percent(outcome, expected):
    assert thesis_review._is_win(outcome) is expected


def _close_without_position(state_dir: Path, trades):
    """Close one pre-share-count record (position is null) per (entry, exit) pair."""
    outcomes = []
    for entry_price, exit_price in trades:
        tid = _create_active_thesis(state_dir, entry_price)
        thesis = thesis_store.get(state_dir, tid)
        thesis["position"] = None
        thesis_store._save_thesis(state_dir, thesis)
        closed = thesis_store.close(
            state_dir, tid, "manual", exit_price, "2026-04-01T10:00:00+00:00"
        )
        outcomes.append((closed["outcome"]["pnl_dollars"], closed["outcome"]["pnl_pct"]))
    return outcomes


@pytest.mark.parametrize(
    ("entry_price", "exit_price", "stored", "expected"),
    [
        (0.05, 0.054, (0.0, 8.0), 1.0),  # +0.4 cents a share
        (100.0, 100.004, (0.0, 0.0), 1.0),  # the percentage rounds to zero as well
        (0.054, 0.05, (0.0, -7.41), 0.0),  # -0.4 cents a share
        (100.0, 100.0, (0.0, 0.0), 0.0),  # exact breakeven
        (100.0, 110.0, (10.0, 10.0), 1.0),
        (100.0, 95.0, (-5.0, -5.0), 0.0),
    ],
)
def test_win_rate_without_position_uses_unrounded_prices(
    tmp_path: Path, entry_price, exit_price, stored, expected
):
    """A per-share gain that rounds to zero dollars is still a win."""
    state_dir = tmp_path / "theses"

    assert _close_without_position(state_dir, [(entry_price, exit_price)]) == [stored]
    assert _reported_win_rates(state_dir) == (expected, expected, str(expected))


@pytest.mark.parametrize(
    ("thesis", "expected"),
    [
        # a missing price falls back to the percentage
        ({"outcome": {"pnl_dollars": 0.0, "pnl_pct": 8.0}, "entry": {"actual_price": 0.05}}, True),
        ({"outcome": {"pnl_dollars": 0.0, "pnl_pct": -7.41}}, False),
        # nothing in the record shows a gain
        ({"outcome": {"pnl_dollars": 0.0, "pnl_pct": 0.0}}, False),
        ({"outcome": {"pnl_dollars": 0.0, "pnl_pct": None}}, False),
    ],
)
def test_zero_dollars_without_prices_never_guesses_a_win(thesis, expected):
    assert thesis_review._is_winning_trade(thesis) is expected


@pytest.mark.parametrize("position", [{"shares": 10}, {"quantity": 1}])
def test_zero_dollars_with_a_position_stays_breakeven(position):
    """With a quantity pnl_dollars covers the whole trade, trims included."""
    thesis = {
        "outcome": {"pnl_dollars": 0.0, "pnl_pct": 0.0},
        "position": position,
        "entry": {"actual_price": 100.0},
        "exit": {"actual_price": 110.0},
    }

    assert thesis_review._is_winning_trade(thesis) is False


def test_trades_without_pnl_pct_are_left_out_and_counted(tmp_path: Path):
    """An entry at price 0 has dollars but no percentage; the reports say so."""
    state_dir = tmp_path / "theses"
    free_shares, _ = _close_trades(state_dir, [(0.0, 1.0, 10), (100.0, 95.0, 10)])
    tid = thesis_store.register(state_dir, _make_thesis_data(_source_date="2026-03-01"))
    thesis_store.terminate(
        state_dir, tid, "INVALIDATED", "never opened", event_date="2026-04-01T10:00:00+00:00"
    )

    assert (free_shares["pnl_dollars"], free_shares["pnl_pct"]) == (10.0, None)
    stats = thesis_review.summary_stats(str(state_dir))
    assert (stats["count"], stats["win_rate"], stats["avg_pnl_pct"]) == (1, 0.0, -5.0)
    assert stats["excluded_missing_pnl_pct"] == 1
    report = Path(thesis_review.monthly_report(str(state_dir), "2026-04")).read_text(
        encoding="utf-8"
    )
    assert "- Theses with P&L: 1\n" in report
    assert "\nExcluded from win rate and average (no pnl_pct): 1\n" in report


def test_invalidated_total_loss_without_position_is_counted(tmp_path: Path):
    """An invalidation at price 0 must lower the win rate, not disappear."""
    state_dir = tmp_path / "theses"
    _close_trades(state_dir, [(100.0, 110.0, 10)])
    tid = _create_active_thesis(state_dir, 100.0)
    thesis = thesis_store.get(state_dir, tid)
    thesis["position"] = None
    thesis_store._save_thesis(state_dir, thesis)
    thesis_store.terminate(
        state_dir,
        tid,
        "INVALIDATED",
        "worthless",
        actual_price=0.0,
        actual_date="2026-04-01T10:00:00+00:00",
    )

    stats = thesis_review.summary_stats(str(state_dir))
    assert (stats["count"], stats["win_rate"], stats["avg_pnl_pct"]) == (2, 0.5, -45.0)


def test_missing_pnl_pct_count_is_omitted_when_zero(tmp_path: Path):
    state_dir = tmp_path / "theses"
    _close_trades(state_dir, [(100.0, 110.0, 10)])

    assert "excluded_missing_pnl_pct" not in thesis_review.summary_stats(str(state_dir))
    report = Path(thesis_review.monthly_report(str(state_dir), "2026-04")).read_text(
        encoding="utf-8"
    )
    assert "no pnl_pct" not in report


def test_win_rate_is_none_without_recorded_pnl(tmp_path: Path):
    """No closed trade with P&L leaves the win rate empty."""
    state_dir = tmp_path / "theses"
    tid = thesis_store.register(state_dir, _make_thesis_data(_source_date="2026-03-01"))
    thesis_store.terminate(
        state_dir, tid, "INVALIDATED", "not interested", event_date="2026-04-01T10:00:00+00:00"
    )

    stats = thesis_review.summary_stats(str(state_dir))
    assert (stats["count"], stats["win_rate"], stats["by_type"]) == (0, None, {})
    report = Path(thesis_review.monthly_report(str(state_dir), "2026-04")).read_text(
        encoding="utf-8"
    )
    assert "- Win rate: None" in report


def test_summary_entries_filters_and_groups(tmp_path: Path):
    """Filtered summary should reuse index-backed query fields."""
    state_dir = tmp_path / "theses"
    thesis_store.register(
        state_dir,
        _make_thesis_data(
            ticker="AAPL",
            thesis_type="dividend_income",
            thesis_statement="old AAPL thesis",
            _source_date="2026-03-01",
        ),
    )
    tid = thesis_store.register(
        state_dir,
        _make_thesis_data(
            ticker="MSFT",
            thesis_type="growth_momentum",
            thesis_statement="new MSFT thesis",
            _source_date="2026-05-01",
        ),
    )
    thesis_store.transition(state_dir, tid, "ENTRY_READY", "ready")

    summary = thesis_review.summary_entries(
        str(state_dir),
        status="ENTRY_READY",
        since="2026-04-01",
        by="thesis_type",
    )

    assert summary["count"] == 1
    assert summary["entries"][0]["ticker"] == "MSFT"
    assert summary["groups"] == {"growth_momentum": 1}


def test_summary_entries_as_of_filters_not_yet_due_active(tmp_path: Path):
    """--as-of should act as a review-due snapshot for non-terminal theses."""
    state_dir = tmp_path / "theses"
    due = thesis_store.register(
        state_dir,
        _make_thesis_data(ticker="DUE", thesis_statement="due thesis"),
    )
    later = thesis_store.register(
        state_dir,
        _make_thesis_data(ticker="LATE", thesis_statement="later thesis"),
    )
    thesis_store.update(state_dir, due, {"monitoring": {"next_review_date": "2026-04-01"}})
    thesis_store.update(state_dir, later, {"monitoring": {"next_review_date": "2026-06-01"}})

    summary = thesis_review.summary_entries(str(state_dir), as_of="2026-05-01")

    assert summary["count"] == 1
    assert summary["entries"][0]["ticker"] == "DUE"


def test_format_compact_summary_one_line_per_thesis(tmp_path: Path):
    state_dir = tmp_path / "theses"
    thesis_store.register(state_dir, _make_thesis_data(ticker="AAPL"))

    summary = thesis_review.summary_entries(str(state_dir), ticker="AAPL")
    compact = thesis_review.format_compact_summary(summary)

    assert "AAPL" in compact
    assert "IDEA" in compact
    assert compact.count("\n") == 0


def test_main_summary_preserves_default_json(tmp_path: Path, capsys):
    state_dir = tmp_path / "theses"
    _create_closed_thesis(state_dir, entry_price=100.0, exit_price=110.0)

    assert thesis_review.main(["--state-dir", str(state_dir), "summary"]) == 0
    out = capsys.readouterr().out
    data = json.loads(out)
    assert data["count"] == 1
    assert "by_type" in data


def test_monthly_report_uses_exit_date_not_created_at(tmp_path: Path):
    """Monthly report membership should use exit/status-history dates."""
    state_dir = tmp_path / "theses"
    journal_dir = tmp_path / "journal"

    tid_apr = _create_active_thesis(state_dir, entry_price=100.0)
    thesis_store.close(state_dir, tid_apr, "target_hit", 110.0, "2026-04-15T10:00:00+00:00")
    thesis_store.update(
        state_dir,
        tid_apr,
        {"outcome": {"lessons_learned": "Let winners work"}},
    )

    tid_may = _create_active_thesis(state_dir, entry_price=100.0)
    thesis_store.close(state_dir, tid_may, "stop_hit", 90.0, "2026-05-02T10:00:00+00:00")

    report_path = thesis_review.monthly_report(
        str(state_dir),
        "2026-04",
        journal_dir=str(journal_dir),
    )

    assert report_path == str(journal_dir / "monthly-review-2026-04.md")
    content = Path(report_path).read_text()
    assert "# Monthly Review: 2026-04" in content
    assert "Closed/invalidated theses: 1" in content
    assert "target_hit: 1" in content
    assert "Let winners work" in content
    assert "stop_hit" not in content


def test_main_monthly_report_output_override(tmp_path: Path, capsys):
    state_dir = tmp_path / "theses"
    out_path = tmp_path / "custom.md"
    _create_closed_thesis(state_dir, entry_price=100.0, exit_price=110.0)

    assert (
        thesis_review.main(
            [
                "--state-dir",
                str(state_dir),
                "monthly-report",
                "--month",
                "2026-04",
                "--output",
                str(out_path),
            ]
        )
        == 0
    )
    assert out_path.exists()
    assert "Monthly report generated" in capsys.readouterr().out
