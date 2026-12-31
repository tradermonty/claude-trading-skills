"""Tests for the weekly-performance-digest generator.

Fixtures are schema-faithful: every thesis built here is validated against the real
trader-memory-core validator (``thesis_store._validate_thesis``) so the consumer is
tested against the genuine producer contract, not a fabricated shape.
"""

from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path

import generate_weekly_digest as gwd
import pytest
import yaml

# --------------------------------------------------------------------------- #
# Real TMC validator (the exact validator the producer runs on every write)
# --------------------------------------------------------------------------- #
_REPO_ROOT = Path(__file__).resolve().parents[4]
_TMC_STORE = _REPO_ROOT / "skills" / "trader-memory-core" / "scripts" / "thesis_store.py"


def _load_tmc_validator():
    if not _TMC_STORE.exists():  # pragma: no cover - depends on checkout
        return None
    spec = importlib.util.spec_from_file_location("tmc_thesis_store", _TMC_STORE)
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)  # type: ignore[union-attr]
    except Exception:  # pragma: no cover - missing optional deps
        return None
    return getattr(module, "_validate_thesis", None)


_TMC_VALIDATE = _load_tmc_validator()


# --------------------------------------------------------------------------- #
# Schema-faithful thesis builder
# --------------------------------------------------------------------------- #
def make_thesis(**overrides) -> dict:
    """Build a minimal schema-valid CLOSED thesis; override any nested block."""
    thesis = {
        "thesis_id": "th_AAPL_div_20260613_a1b2",
        "ticker": "AAPL",
        "created_at": "2026-06-01T09:00:00+00:00",
        "updated_at": "2026-06-13T16:00:00+00:00",
        "thesis_type": "dividend_income",
        "status": "CLOSED",
        "status_history": [
            {"status": "IDEA", "at": "2026-06-01T09:00:00+00:00", "reason": "screened"},
            {"status": "CLOSED", "at": "2026-06-13T16:00:00+00:00", "reason": "target"},
        ],
        "thesis_statement": "Quality dividend payer at a 5y-high yield.",
        "mechanism_tag": "structure",
        "entry": {"actual_price": 150.0, "actual_date": "2026-06-04T09:00:00+00:00"},
        "exit": {
            "stop_loss": 140.0,
            "actual_price": 160.0,
            "actual_date": "2026-06-13T16:00:00+00:00",
            "exit_reason": "target_hit",
        },
        "position": {"shares": 10.0},
        "market_context": {"sector": "Technology"},
        "origin": {
            "skill": "kanchi-dividend-sop",
            "output_file": "reports/kanchi.json",
            "screening_grade": "A",
        },
        "outcome": {
            "pnl_dollars": 100.0,
            "pnl_pct": 6.67,
            "holding_days": 9,
            "mae_pct": -2.5,
            "mfe_pct": 8.0,
            "lessons_learned": "Held through the pullback; thesis intact.",
        },
    }
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(thesis.get(key), dict):
            merged = copy.deepcopy(thesis[key])
            merged.update(value)
            thesis[key] = merged
        else:
            thesis[key] = value
    return thesis


def _write_theses(state_dir: Path, theses: list[dict]) -> None:
    for i, thesis in enumerate(theses):
        path = state_dir / f"th_T{i:03d}_div_20260613_a1b2.yaml"
        path.write_text(yaml.dump(thesis, sort_keys=False), encoding="utf-8")


@pytest.fixture
def winner() -> dict:
    return make_thesis()


@pytest.fixture
def loser() -> dict:
    return make_thesis(
        thesis_id="th_MSFT_grw_20260612_b2c3",
        ticker="MSFT",
        thesis_type="growth_momentum",
        mechanism_tag="behavior",
        entry={"actual_price": 200.0, "actual_date": "2026-06-06T09:00:00+00:00"},
        exit={
            "stop_loss": 190.0,
            "actual_price": 195.0,
            "actual_date": "2026-06-12T16:00:00+00:00",
            "exit_reason": "stop_hit",
        },
        market_context={"sector": "Technology"},
        origin={
            "skill": "vcp-screener",
            "output_file": "reports/vcp.json",
            "screening_grade": "B",
        },
        outcome={
            "pnl_dollars": -50.0,
            "pnl_pct": -2.5,
            "holding_days": 6,
            "mae_pct": -5.0,
            "mfe_pct": 1.0,
            "lessons_learned": "Stopped out; entry too extended.",
        },
    )


@pytest.fixture
def breakeven() -> dict:
    return make_thesis(
        thesis_id="th_GOOG_mvr_20260611_c3d4",
        ticker="GOOG",
        thesis_type="mean_reversion",
        outcome={
            "pnl_dollars": 0.0,
            "pnl_pct": 0.0,
            "holding_days": 4,
            "mae_pct": -1.0,
            "mfe_pct": 1.0,
            "lessons_learned": "Flat exit.",
        },
    )


# --------------------------------------------------------------------------- #
# Fixtures are genuinely schema-valid
# --------------------------------------------------------------------------- #
class TestFixturesAreSchemaValid:
    @pytest.mark.skipif(_TMC_VALIDATE is None, reason="TMC validator unavailable")
    def test_winner_loser_breakeven_validate(self, winner, loser, breakeven):
        for thesis in (winner, loser, breakeven):
            _TMC_VALIDATE(thesis)  # raises on invalid


# --------------------------------------------------------------------------- #
# Per-thesis calcs (incl. the three corrected field paths)
# --------------------------------------------------------------------------- #
class TestCalculatePnl:
    def test_valid_pnl(self, winner):
        assert gwd.calculate_pnl(winner) == (100.0, 6.67)

    def test_missing_outcome(self):
        assert gwd.calculate_pnl({"ticker": "X"}) == (None, None)

    def test_partial_outcome(self):
        assert gwd.calculate_pnl({"outcome": {"pnl_dollars": 12.0}}) == (12.0, None)


class TestCalculateHoldingDays:
    def test_from_outcome(self, winner):
        assert gwd.calculate_holding_days(winner) == 9

    def test_calculated_from_actual_dates(self, winner):
        # Corrected path: entry.actual_date (NOT entry.entry_date).
        t = make_thesis(outcome={"pnl_dollars": 1.0})  # drop holding_days
        t["outcome"].pop("holding_days", None)
        assert gwd.calculate_holding_days(t) == 9  # 2026-06-04 -> 2026-06-13

    def test_missing_dates(self):
        assert gwd.calculate_holding_days({"outcome": {}}) is None


class TestCalculateRMultiple:
    def test_uses_exit_stop_loss(self, winner):
        # Corrected path: exit.stop_loss. risk=(150-140)*10=100, pnl=100 -> R=1.0
        assert gwd.calculate_r_multiple(winner) == 1.0

    def test_losing_trade(self, loser):
        # risk=(200-190)*10=100, pnl=-50 -> R=-0.5
        assert gwd.calculate_r_multiple(loser) == -0.5

    @pytest.mark.parametrize("stop", [88.0, 90.0, 92.0])
    @pytest.mark.parametrize("exit_price, pnl", [(85.0, -30.0), (95.0, 70.0)])
    def test_nonpositive_risk_omits_r_without_dropping_trade(self, winner, stop, exit_price, pnl):
        trade = make_thesis(
            entry={"actual_price": 88.0},
            exit={"stop_loss": stop, "actual_price": exit_price},
            outcome={"pnl_dollars": pnl, "pnl_pct": round(pnl / 880 * 100, 4)},
        )
        assert gwd.calculate_r_multiple(trade) is None
        only_trade = gwd.calculate_metrics([trade])
        assert only_trade["metrics"]["r_multiple_avg"] is None
        assert only_trade["metrics"]["r_multiple_stdev"] is None
        combined = gwd.calculate_metrics([winner, trade])
        assert combined["metrics"]["r_multiple_avg"] == 1.0
        assert combined["summary"]["total_trades"] == 2
        assert combined["summary"]["total_realized_pnl"] == 100 + pnl
        assert combined["summary"]["winners"] == (2 if pnl > 0 else 1)
        assert combined["summary"]["losers"] == (1 if pnl < 0 else 0)
        lessons = gwd.extract_lessons([trade])
        rows = lessons["top_wins" if pnl > 0 else "top_losses"]
        assert len(rows) == 1
        assert rows[0]["pnl_dollars"] == pnl
        assert rows[0]["r_multiple"] is None

    def test_missing_stop_loss(self):
        t = make_thesis()
        t["exit"].pop("stop_loss")
        assert gwd.calculate_r_multiple(t) is None

    def test_entry_stop_loss_is_ignored(self):
        # The lost .pyc read entry.stop_loss; the real schema has no such field.
        # Putting a stop only under entry must yield None (proves the bug is fixed).
        t = make_thesis()
        t["exit"].pop("stop_loss")
        t["entry"]["stop_loss"] = 140.0
        assert gwd.calculate_r_multiple(t) is None


# --------------------------------------------------------------------------- #
# Aggregation
# --------------------------------------------------------------------------- #
class TestCalculateMetrics:
    def test_mixed_trades(self, winner, loser, breakeven):
        out = gwd.calculate_metrics([winner, loser, breakeven])
        s, m = out["summary"], out["metrics"]
        assert s["total_trades"] == 3
        assert s["winners"] == 1 and s["losers"] == 1 and s["breakeven"] == 1
        assert s["win_rate"] == round(1 / 3, 4)
        assert s["total_realized_pnl"] == 50.0
        assert s["profit_factor"] == 2.0  # 100 / 50
        assert m["largest_winner"] == 100.0 and m["largest_loser"] == -50.0
        assert m["avg_mae_pct"] == round((-2.5 - 5.0 - 1.0) / 3, 4)
        assert m["avg_mfe_pct"] == round((8.0 + 1.0 + 1.0) / 3, 4)

    def test_empty_trades(self):
        out = gwd.calculate_metrics([])
        assert out["summary"]["total_trades"] == 0
        assert out["summary"]["profit_factor"] is None
        assert out["metrics"]["r_multiple_avg"] is None

    def test_all_winners_profit_factor_none(self, winner):
        out = gwd.calculate_metrics([winner, make_thesis(outcome={"pnl_dollars": 20.0})])
        assert out["summary"]["losers"] == 0
        assert out["summary"]["profit_factor"] is None

    def test_mae_mfe_sign_normalized(self):
        # MAE must be <= 0, MFE must be >= 0. TMC does not clamp, so an
        # out-of-convention mae_pct > 0 / mfe_pct < 0 must be clamped to 0 on read.
        t = make_thesis(outcome={"pnl_dollars": 10.0, "mae_pct": 2.0, "mfe_pct": -3.0})
        out = gwd.calculate_metrics([t])
        assert out["metrics"]["avg_mae_pct"] == 0.0
        assert out["metrics"]["avg_mfe_pct"] == 0.0

    def test_mae_mfe_within_convention_unchanged(self, winner, loser):
        # In-convention values (mae<=0, mfe>=0) pass through to the average.
        out = gwd.calculate_metrics([winner, loser])
        assert out["metrics"]["avg_mae_pct"] == round((-2.5 - 5.0) / 2, 4)
        assert out["metrics"]["avg_mfe_pct"] == round((8.0 + 1.0) / 2, 4)


class TestTradesWithoutShareCount:
    """trader-memory-core stores the P&L of one share when no share count is recorded."""

    @pytest.fixture
    def per_share_loser(self) -> dict:
        return make_thesis(
            thesis_id="th_NVDA_grw_20260612_d4e5",
            ticker="NVDA",
            position=None,
            outcome={"pnl_dollars": -12.0, "pnl_pct": -12.0, "holding_days": 8},
        )

    @pytest.mark.skipif(_TMC_VALIDATE is None, reason="TMC validator unavailable")
    def test_such_a_thesis_is_schema_valid(self, per_share_loser):
        _TMC_VALIDATE(per_share_loser)

    def test_dollar_metrics_use_known_amounts_only(self, winner, loser, per_share_loser):
        result = gwd.calculate_metrics([winner, loser, per_share_loser])
        summary, metrics = result["summary"], result["metrics"]
        assert summary["total_realized_pnl"] == 50.0
        assert summary["expectancy"] == 25.0
        assert summary["profit_factor"] == 2.0
        assert (metrics["avg_loser"], metrics["largest_loser"]) == (-50.0, -50.0)
        assert summary["trades_without_dollar_pnl"] == 1

    def test_trade_still_counts_as_a_loss(self, winner, loser, per_share_loser):
        result = gwd.calculate_metrics([winner, loser, per_share_loser])
        summary = result["summary"]
        assert (summary["winners"], summary["losers"], summary["win_rate"]) == (1, 2, 0.3333)
        assert summary["total_realized_pnl_pct"] == pytest.approx(6.67 - 2.5 - 12.0)
        assert result["metrics"]["avg_holding_days_losers"] == 7.0

    def test_per_share_gain_is_not_a_dollar_winner(self, winner):
        gain = make_thesis(position=None, outcome={"pnl_dollars": 900.0, "pnl_pct": 90.0})
        result = gwd.calculate_metrics([winner, gain])
        assert result["summary"]["winners"] == 2
        assert result["metrics"]["avg_winner"] == 100.0
        assert result["metrics"]["largest_winner"] == 100.0

    def test_percent_is_never_used_as_an_amount(self, loser):
        pct_only = make_thesis(outcome={"pnl_dollars": None, "pnl_pct": 6.67})
        result = gwd.calculate_metrics([pct_only, loser])
        assert result["summary"]["winners"] == 1
        assert result["summary"]["profit_factor"] == 0.0
        assert result["summary"]["expectancy"] == -50.0
        assert result["metrics"]["avg_winner"] is None

    def test_no_known_amount_is_null_not_zero(self, per_share_loser):
        summary = gwd.calculate_metrics([per_share_loser])["summary"]
        assert summary["total_realized_pnl"] is None
        assert summary["expectancy"] is None

    def test_futures_quantity_counts_as_a_known_amount(self):
        futures = make_thesis(position={"shares": None, "quantity": 2})
        summary = gwd.calculate_metrics([futures])["summary"]
        assert summary["total_realized_pnl"] == 100.0
        assert summary["trades_without_dollar_pnl"] == 0

    def test_top_losses_put_known_amounts_first(self, loser, per_share_loser):
        small = make_thesis(ticker="KO", outcome={"pnl_dollars": -5.0, "pnl_pct": -0.3})
        minor = make_thesis(
            ticker="AMD", position=None, outcome={"pnl_dollars": -60.0, "pnl_pct": -3.0}
        )
        rows = gwd.extract_lessons([minor, per_share_loser, small, loser])["top_losses"]
        assert [(r["ticker"], r["pnl_dollars"]) for r in rows] == [
            ("MSFT", -50.0),
            ("KO", -5.0),
            ("NVDA", None),
        ]

    def test_report_names_the_trade_and_shows_percent(self, tmp_path, winner, per_share_loser):
        _write_theses(tmp_path, [winner, per_share_loser])
        gwd.generate_digest(tmp_path, "2026-06-08", "2026-06-14", tmp_path / "out")
        report = (tmp_path / "out" / "weekly_digest_2026-06-14.md").read_text(encoding="utf-8")
        assert "Trades without a dollar P&L (no share count or outcome recorded): **1**" in report
        assert "-12.00% — " in report
        assert "$100.00 — " in report
        assert "$-12.00" not in report

    def test_report_is_silent_when_every_amount_is_known(self, tmp_path, winner):
        _write_theses(tmp_path, [winner])
        gwd.generate_digest(tmp_path, "2026-06-08", "2026-06-14", tmp_path / "out")
        report = (tmp_path / "out" / "weekly_digest_2026-06-14.md").read_text(encoding="utf-8")
        assert "without a dollar P&L" not in report


class TestAnalyzePatterns:
    def test_dimensions(self, winner, loser, breakeven):
        out = gwd.analyze_patterns([winner, loser, breakeven])
        assert set(out) == {
            "by_source_skill",
            "by_exit_reason",
            "by_thesis_type",
            "by_sector",
            "by_mechanism_tag",
            "by_screening_grade",
        }
        assert out["by_source_skill"]["vcp-screener"]["losses"] == 1
        assert out["by_exit_reason"]["target_hit"]["wins"] == 1
        assert out["by_mechanism_tag"]["behavior"]["losses"] == 1
        assert out["by_screening_grade"]["A"]["wins"] == 1

    def test_unknown_bucket(self):
        t = make_thesis(market_context={"sector": None})
        out = gwd.analyze_patterns([t])
        assert "unknown" in out["by_sector"]

    def test_empty(self):
        out = gwd.analyze_patterns([])
        assert out["by_source_skill"] == {}


class TestExtractLessons:
    def test_top_trades(self, winner, loser, breakeven):
        out = gwd.extract_lessons([winner, loser, breakeven], top_n=2)
        assert out["top_wins"][0]["ticker"] == "AAPL"
        assert out["top_wins"][0]["lessons_learned"]  # outcome.lessons_learned surfaced
        assert out["top_losses"][0]["ticker"] == "MSFT"

    def test_empty(self):
        out = gwd.extract_lessons([])
        assert out["top_wins"] == [] and out["top_losses"] == []


class TestGatherClosedTheses:
    def test_within_range(self, tmp_path, winner, loser):
        _write_theses(tmp_path, [winner, loser])
        got = gwd.gather_closed_theses(tmp_path, "2026-06-01", "2026-06-15")
        assert len(got) == 2

    def test_excludes_out_of_range(self, tmp_path, winner):
        _write_theses(tmp_path, [winner])
        got = gwd.gather_closed_theses(tmp_path, "2026-07-01", "2026-07-15")
        assert got == []

    def test_excludes_non_closed(self, tmp_path):
        t = make_thesis(status="ACTIVE")
        _write_theses(tmp_path, [t])
        assert gwd.gather_closed_theses(tmp_path, "2026-06-01", "2026-06-15") == []


class TestGatherPartialTrims:
    def test_partially_closed_only(self, tmp_path):
        partial = make_thesis(
            thesis_id="th_NVDA_grw_20260610_d4e5",
            ticker="NVDA",
            status="PARTIALLY_CLOSED",
            status_history=[
                {"status": "ACTIVE", "at": "2026-06-05T09:00:00+00:00", "reason": "open"},
                {
                    "status": "PARTIALLY_CLOSED",
                    "at": "2026-06-10T15:00:00+00:00",
                    "reason": "trim",
                    "shares_sold": 4.0,
                    "price": 120.0,
                    "realized_pnl": 80.0,
                },
            ],
        )
        _write_theses(tmp_path, [partial])
        trims = gwd.gather_partial_trims(tmp_path, "2026-06-08", "2026-06-14")
        assert len(trims) == 1 and trims[0]["realized_pnl"] == 80.0

    def test_closed_trims_excluded_no_double_count(self, tmp_path, winner):
        # CLOSED thesis with a trim in status_history must NOT appear in partial_trims.
        winner["status_history"].insert(
            1,
            {
                "status": "PARTIALLY_CLOSED",
                "at": "2026-06-09T15:00:00+00:00",
                "reason": "trim",
                "shares_sold": 5.0,
                "price": 158.0,
                "realized_pnl": 40.0,
            },
        )
        _write_theses(tmp_path, [winner])
        assert gwd.gather_partial_trims(tmp_path, "2026-06-01", "2026-06-15") == []


class TestGenerateMarkdownReport:
    def test_sections(self, winner, loser):
        digest = gwd.calculate_metrics([winner, loser])
        full = {
            "generated_at": "2026-06-20T00:00:00Z",
            "summary": digest["summary"],
            "metrics": digest["metrics"],
            "pattern_analysis": gwd.analyze_patterns([winner, loser]),
            "lessons": gwd.extract_lessons([winner, loser]),
            "partial_trims": {"count": 0, "total_realized_pnl": 0.0, "trims": []},
        }
        md = gwd.generate_markdown_report(full, "2026-06-13", "2026-06-20")
        for section in (
            "# Weekly Performance Digest",
            "## Executive Summary",
            "## Performance Metrics",
            "## Pattern Analysis",
            "## Lessons Learned",
            "### Top Winners",
            "### Top Losers",
            "### Process Improvements",
        ):
            assert section in md


class TestGenerateDigest:
    def test_full_digest(self, tmp_path, winner, loser, breakeven):
        state = tmp_path / "theses"
        state.mkdir()
        out = tmp_path / "reports"
        _write_theses(state, [winner, loser, breakeven])
        digest = gwd.generate_digest(state, "2026-06-01", "2026-06-15", out)
        assert digest["schema_version"] == "1.0"
        assert digest["report_type"] == "weekly_performance_digest"
        json_path = out / "weekly_digest_2026-06-15.json"
        md_path = out / "weekly_digest_2026-06-15.md"
        assert json_path.exists() and md_path.exists()
        loaded = json.loads(json_path.read_text())
        assert loaded["summary"]["total_trades"] == 3

    def test_empty_state_dir(self, tmp_path):
        state = tmp_path / "theses"
        state.mkdir()
        out = tmp_path / "reports"
        digest = gwd.generate_digest(state, "2026-06-01", "2026-06-15", out)
        assert digest["summary"]["total_trades"] == 0
        assert (out / "weekly_digest_2026-06-15.json").exists()


class TestMain:
    def test_missing_state_dir(self, tmp_path, capsys):
        rc = gwd.main(["--state-dir", str(tmp_path / "nope")])
        assert rc == 1

    def test_inverted_date_range_exits_nonzero(self, tmp_path, capsys):
        state = tmp_path / "theses"
        state.mkdir()
        out = tmp_path / "reports"
        rc = gwd.main(
            [
                "--state-dir",
                str(state),
                "--from-date",
                "2026-11-10",
                "--to-date",
                "2026-11-01",
                "--output-dir",
                str(out),
            ]
        )
        assert rc == 1
        err = capsys.readouterr().err
        assert "--from-date 2026-11-10 is later than --to-date 2026-11-01" in err
        assert not out.exists()

    def test_from_date_after_default_to_date_exits_nonzero(self, tmp_path, monkeypatch):
        state = tmp_path / "theses"
        state.mkdir()
        monkeypatch.setattr(gwd, "_today_str", lambda: "2026-11-01")
        rc = gwd.main(
            [
                "--state-dir",
                str(state),
                "--from-date",
                "2026-11-02",
                "--output-dir",
                str(tmp_path / "reports"),
            ]
        )
        assert rc == 1

    @pytest.mark.parametrize(
        "date_args",
        [
            ["--from-date", "2026-13-01", "--to-date", "2026-11-01"],
            ["--to-date", "not-a-date"],
        ],
    )
    def test_invalid_date_exits_nonzero(self, tmp_path, capsys, date_args):
        state = tmp_path / "theses"
        state.mkdir()
        out = tmp_path / "reports"
        rc = gwd.main(["--state-dir", str(state), "--output-dir", str(out), *date_args])
        assert rc == 1
        assert "error: invalid date" in capsys.readouterr().err
        assert not out.exists()

    def test_same_day_range_is_accepted(self, tmp_path, winner):
        state = tmp_path / "theses"
        state.mkdir()
        _write_theses(state, [winner])
        exit_date = winner["exit"]["actual_date"][:10]
        rc = gwd.main(
            [
                "--state-dir",
                str(state),
                "--from-date",
                exit_date,
                "--to-date",
                exit_date,
                "--output-dir",
                str(tmp_path / "reports"),
            ]
        )
        assert rc == 0
        digest = json.loads(
            (tmp_path / "reports" / f"weekly_digest_{exit_date}.json").read_text(encoding="utf-8")
        )
        assert digest["summary"]["total_trades"] == 1

    def test_end_to_end(self, tmp_path, winner):
        state = tmp_path / "theses"
        state.mkdir()
        _write_theses(state, [winner])
        rc = gwd.main(
            [
                "--state-dir",
                str(state),
                "--from-date",
                "2026-06-01",
                "--to-date",
                "2026-06-15",
                "--output-dir",
                str(tmp_path / "reports"),
            ]
        )
        assert rc == 0
        assert (tmp_path / "reports" / "weekly_digest_2026-06-15.json").exists()


def _closed(day_time: str, pnl: float) -> dict:
    return make_thesis(
        exit={"actual_date": f"{day_time}+00:00"},
        outcome={"pnl_dollars": pnl, "pnl_pct": pnl / 100},
    )


def _trimmed(day_time: str, realized: float) -> dict:
    trim = {"status": "PARTIALLY_CLOSED", "at": f"{day_time}+00:00", "realized_pnl": realized}
    return make_thesis(status="PARTIALLY_CLOSED", status_history=[trim])


class TestDefaultWindow:
    """Digests run 7 days apart with the default start share no day and miss no day."""

    @pytest.fixture
    def run(self, tmp_path, monkeypatch):
        state = tmp_path / "theses"
        state.mkdir()
        out = tmp_path / "reports"

        def _run(last_day: str, theses: list[dict], *date_args: str) -> dict:
            _write_theses(state, theses)
            # Without date flags the digest ends today; with them, today must not matter.
            monkeypatch.setattr(gwd, "_today_str", lambda: "2027-06-30" if date_args else last_day)
            args = ["--state-dir", str(state), "--output-dir", str(out), *date_args]
            assert gwd.main(args) == 0
            return json.loads((out / f"weekly_digest_{last_day}.json").read_text("utf-8"))

        return _run

    def test_trade_closed_on_the_run_day_is_in_one_digest(self, run):
        # Run every Friday. +500 closed on Friday 12-18, -200 on Tuesday 12-22.
        trades = [_closed("2026-12-18T20:00:00", 500.0), _closed("2026-12-22T20:00:00", -200.0)]
        summaries = [run(day, trades)["summary"] for day in ("2026-12-18", "2026-12-25")]
        assert sum(s["total_realized_pnl"] for s in summaries) == 300.0
        assert [s["total_realized_pnl"] for s in summaries] == [500.0, -200.0]
        assert [s["total_trades"] for s in summaries] == [1, 1]
        assert [s["win_rate"] for s in summaries] == [1.0, 0.0]

    def test_three_digests_cover_every_day_once(self, run):
        # One trade a day for 21 days; the trade on day n made n dollars.
        trades = [_closed(f"2026-06-{n:02d}T16:00:00", float(n)) for n in range(1, 22)]
        summaries = [
            run(day, trades)["summary"] for day in ("2026-06-07", "2026-06-14", "2026-06-21")
        ]
        # 1+...+7, 8+...+14 and 15+...+21; together 21 * 22 / 2 = 231.
        assert [s["total_realized_pnl"] for s in summaries] == [28.0, 77.0, 126.0]
        assert [s["total_trades"] for s in summaries] == [7, 7, 7]

    @pytest.mark.parametrize(
        "before, first, last, after",
        [
            ("2026-12-18", "2026-12-19", "2026-12-25", "2026-12-26"),
            ("2026-06-25", "2026-06-26", "2026-07-02", "2026-07-03"),  # month end
            ("2026-12-26", "2026-12-27", "2027-01-02", "2027-01-03"),  # year end
            ("2028-02-25", "2028-02-26", "2028-03-03", "2028-03-04"),  # leap day
        ],
    )
    def test_first_and_last_day_are_counted_in_full(
        self, run, tmp_path, before, first, last, after
    ):
        trades = [
            _closed(f"{before}T23:59:59", 1.0),
            _closed(f"{first}T00:00:00", 10.0),
            _closed(f"{last}T23:59:59", 100.0),
            _closed(f"{after}T00:00:00", 1000.0),
        ]
        digest = run(last, trades)
        assert digest["period"] == {"from": first, "to": last}
        assert digest["summary"]["total_trades"] == 2
        assert digest["summary"]["total_realized_pnl"] == 110.0
        report = (tmp_path / "reports" / f"weekly_digest_{last}.md").read_text(encoding="utf-8")
        assert f"**Period:** {first} to {last}" in report

    def test_partial_trim_on_the_run_day_is_in_one_digest(self, run):
        trims = [_trimmed("2026-12-18T23:59:59", 80.0), _trimmed("2026-12-19T00:00:00", 30.0)]
        blocks = [run(day, trims)["partial_trims"] for day in ("2026-12-18", "2026-12-25")]
        assert [b["total_realized_pnl"] for b in blocks] == [80.0, 30.0]
        assert [b["count"] for b in blocks] == [1, 1]

    def test_week_without_trades_does_not_repeat_the_last_run_day(self, run):
        summary = run("2026-12-25", [_closed("2026-12-18T20:00:00", 500.0)])["summary"]
        assert summary["total_trades"] == 0
        assert summary["win_rate"] == 0.0
        assert summary["total_realized_pnl"] == 0.0

    def test_start_follows_a_given_to_date(self, run):
        digest = run("2026-12-25", [], "--to-date", "2026-12-25")
        assert digest["period"] == {"from": "2026-12-19", "to": "2026-12-25"}

    def test_explicit_dates_still_include_both_ends(self, run):
        trades = [_closed("2026-12-18T00:00:00", 500.0), _closed("2026-12-25T23:59:59", -200.0)]
        digest = run("2026-12-25", trades, "--from-date", "2026-12-18", "--to-date", "2026-12-25")
        assert digest["period"] == {"from": "2026-12-18", "to": "2026-12-25"}
        assert digest["summary"]["total_trades"] == 2
        assert digest["summary"]["total_realized_pnl"] == 300.0
