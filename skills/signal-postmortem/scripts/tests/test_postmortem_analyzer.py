"""
Tests for postmortem_analyzer.py
"""

import json
from datetime import datetime, timedelta, timezone

import pytest
from postmortem_analyzer import (
    analyze_regime_correlation,
    calculate_skill_metrics,
    generate_improvement_backlog,
    generate_summary,
    generate_weight_feedback,
    load_postmortems,
)


@pytest.fixture
def sample_postmortems():
    """Generate sample postmortem records for testing."""
    return [
        # True positives from vcp-screener
        {
            "postmortem_id": "pm_1",
            "signal_id": "sig_1",
            "ticker": "AAPL",
            "signal_date": "2026-03-01",
            "source_skill": "vcp-screener",
            "outcome_category": "TRUE_POSITIVE",
            "regime_at_signal": "RISK_ON",
            "realized_returns": {"5d": 0.032},
        },
        {
            "postmortem_id": "pm_2",
            "signal_id": "sig_2",
            "ticker": "MSFT",
            "signal_date": "2026-03-02",
            "source_skill": "vcp-screener",
            "outcome_category": "TRUE_POSITIVE",
            "regime_at_signal": "RISK_ON",
            "realized_returns": {"5d": 0.025},
        },
        # False positive from vcp-screener
        {
            "postmortem_id": "pm_3",
            "signal_id": "sig_3",
            "ticker": "NVDA",
            "signal_date": "2026-03-03",
            "source_skill": "vcp-screener",
            "outcome_category": "FALSE_POSITIVE",
            "regime_at_signal": "RISK_OFF",
            "realized_returns": {"5d": -0.018},
        },
        # True positive from canslim-screener
        {
            "postmortem_id": "pm_4",
            "signal_id": "sig_4",
            "ticker": "GOOGL",
            "signal_date": "2026-03-01",
            "source_skill": "canslim-screener",
            "outcome_category": "TRUE_POSITIVE",
            "regime_at_signal": "RISK_ON",
            "realized_returns": {"5d": 0.041},
        },
        # Regime mismatch from canslim-screener
        {
            "postmortem_id": "pm_5",
            "signal_id": "sig_5",
            "ticker": "TSLA",
            "signal_date": "2026-03-02",
            "source_skill": "canslim-screener",
            "outcome_category": "REGIME_MISMATCH",
            "regime_at_signal": "RISK_ON",
            "realized_returns": {"5d": -0.045},
        },
    ]


@pytest.fixture
def large_postmortem_set():
    """Generate a larger set for testing threshold behaviors."""
    postmortems = []
    base_date = datetime(2026, 2, 1)

    # 30 signals from vcp-screener: 20 TP, 8 FP, 2 neutral
    for i in range(30):
        if i < 20:
            outcome = "TRUE_POSITIVE"
            ret = 0.02 + (i * 0.001)
        elif i < 28:
            outcome = "FALSE_POSITIVE" if i < 26 else "FALSE_POSITIVE_SEVERE"
            ret = -0.015 - ((i - 20) * 0.005)
        else:
            outcome = "NEUTRAL"
            ret = 0.002

        postmortems.append(
            {
                "postmortem_id": f"pm_vcp_{i}",
                "signal_id": f"sig_vcp_{i}",
                "ticker": f"TICK{i}",
                "signal_date": (base_date + timedelta(days=i)).strftime("%Y-%m-%d"),
                "source_skill": "vcp-screener",
                "outcome_category": outcome,
                "regime_at_signal": "RISK_OFF" if i >= 20 and i < 28 else "RISK_ON",
                "realized_returns": {"5d": ret},
                "recorded_at": datetime.now(timezone.utc).replace(tzinfo=None).isoformat() + "Z",
            }
        )

    # 25 signals from canslim-screener: 18 TP, 5 FP, 2 regime mismatch
    for i in range(25):
        if i < 18:
            outcome = "TRUE_POSITIVE"
            ret = 0.025 + (i * 0.001)
        elif i < 23:
            outcome = "FALSE_POSITIVE"
            ret = -0.012 - ((i - 18) * 0.003)
        else:
            outcome = "REGIME_MISMATCH"
            ret = -0.035

        postmortems.append(
            {
                "postmortem_id": f"pm_canslim_{i}",
                "signal_id": f"sig_canslim_{i}",
                "ticker": f"CAN{i}",
                "signal_date": (base_date + timedelta(days=i)).strftime("%Y-%m-%d"),
                "source_skill": "canslim-screener",
                "outcome_category": outcome,
                "regime_at_signal": "RISK_ON",
                "realized_returns": {"5d": ret},
                "recorded_at": datetime.now(timezone.utc).replace(tzinfo=None).isoformat() + "Z",
            }
        )

    return postmortems


class TestCalculateSkillMetrics:
    """Tests for calculate_skill_metrics function."""

    def test_basic_metrics(self, sample_postmortems):
        """Test basic metric calculation."""
        metrics = calculate_skill_metrics(sample_postmortems)

        assert "vcp-screener" in metrics
        assert "canslim-screener" in metrics

        vcp = metrics["vcp-screener"]
        assert vcp["sample_size"] == 3
        assert vcp["true_positive"] == 2
        assert vcp["false_positive"] == 1
        assert vcp["accuracy"] == pytest.approx(2 / 3, rel=1e-6)

        canslim = metrics["canslim-screener"]
        assert canslim["sample_size"] == 2
        assert canslim["true_positive"] == 1
        assert canslim["regime_mismatch"] == 1

    def test_average_return_calculation(self, sample_postmortems):
        """Test average return calculation."""
        metrics = calculate_skill_metrics(sample_postmortems)

        vcp = metrics["vcp-screener"]
        expected_avg = (0.032 + 0.025 - 0.018) / 3
        assert vcp["avg_return_5d"] == pytest.approx(expected_avg, rel=1e-6)


def direction_record(price_return, outcome="TRUE_POSITIVE", **fields):
    return {
        "source_skill": "fixture",
        "outcome_category": outcome,
        "realized_returns": {"5d": price_return},
        **fields,
    }


class TestSignalDirectionReturn:
    """The 5d average in the direction of the signal, next to the raw price change."""

    def test_correct_shorts_are_positive_and_raw_average_stays(self):
        records = [direction_record(-0.05, predicted_direction="SHORT") for _ in range(10)]
        data = calculate_skill_metrics(records)["fixture"]
        assert data["accuracy"] == 1.0
        assert data["avg_return_5d"] == pytest.approx(-0.05)
        assert data["return_samples_5d"] == 10
        assert data["avg_signal_return_5d"] == pytest.approx(0.05)
        assert data["signal_return_samples_5d"] == 10

    def test_long_and_short_gains_do_not_cancel(self):
        records = [
            direction_record(0.05, predicted_direction="LONG"),
            direction_record(-0.05, predicted_direction="SHORT"),
        ]
        data = calculate_skill_metrics(records)["fixture"]
        assert data["avg_return_5d"] == pytest.approx(0.0)
        assert data["avg_signal_return_5d"] == pytest.approx(0.05)

    def test_wrong_signals_are_negative(self):
        records = [
            direction_record(-0.01, "FALSE_POSITIVE", predicted_direction="LONG"),
            direction_record(0.03, "FALSE_POSITIVE_SEVERE", predicted_direction="SHORT"),
        ]
        data = calculate_skill_metrics(records)["fixture"]
        assert data["avg_return_5d"] == pytest.approx(0.01)
        assert data["avg_signal_return_5d"] == pytest.approx(-0.02)

    def test_neutral_and_regime_mismatch_outcomes_count(self):
        records = [
            direction_record(0.004, "NEUTRAL", predicted_direction="SHORT"),
            direction_record(0.036, "REGIME_MISMATCH", predicted_direction="SHORT"),
        ]
        data = calculate_skill_metrics(records)["fixture"]
        assert data["avg_signal_return_5d"] == pytest.approx(-0.02)
        assert data["signal_return_samples_5d"] == 2

    def test_long_only_matches_raw_average(self):
        records = [
            direction_record(0.04, predicted_direction="LONG"),
            direction_record(-0.01, "FALSE_POSITIVE", predicted_direction="LONG"),
        ]
        data = calculate_skill_metrics(records)["fixture"]
        assert data["avg_return_5d"] == pytest.approx(0.015)
        assert data["avg_signal_return_5d"] == data["avg_return_5d"]

    @pytest.mark.parametrize(
        "fields",
        [{}, *({"predicted_direction": value} for value in (None, "", "NEUTRAL", "short", 1))],
    )
    def test_unknown_direction_is_left_out(self, fields):
        records = [direction_record(-0.05, predicted_direction="SHORT")]
        records.append(direction_record(0.2, **fields))
        data = calculate_skill_metrics(records)["fixture"]
        assert (data["sample_size"], data["return_samples_5d"]) == (2, 2)
        assert data["avg_return_5d"] == pytest.approx(0.075)
        assert data["avg_signal_return_5d"] == pytest.approx(0.05)
        assert data["signal_return_samples_5d"] == 1

    def test_no_known_direction_is_not_a_zero(self):
        metrics = calculate_skill_metrics([direction_record(0.1)])
        assert metrics["fixture"]["avg_signal_return_5d"] is None
        assert metrics["fixture"]["signal_return_samples_5d"] == 0
        summary = generate_summary(metrics, [direction_record(0.1)], ["skill"])
        assert "| fixture | 1 | 100.0% | 0.0% | 10.00% | N/A |" in summary

    def test_direction_changes_neither_weights_nor_backlog(self):
        def outputs(direction):
            sign = -1 if direction == "SHORT" else 1
            records = [
                direction_record(sign * 0.05, predicted_direction=direction) for _ in range(12)
            ] + [
                direction_record(
                    sign * -0.03, "FALSE_POSITIVE_SEVERE", predicted_direction=direction
                )
                for _ in range(8)
            ]
            metrics = calculate_skill_metrics(records)
            backlog = generate_improvement_backlog(metrics, records)
            return (
                generate_weight_feedback(metrics, sensitivity=2.0)["skill_adjustments"],
                [(entry["issue_type"], entry["priority_score"]) for entry in backlog],
            )

        adjustments, backlog = outputs("SHORT")
        assert [item["suggested_weight"] for item in adjustments] == [1.1]
        assert backlog == [("overconfidence", 1200), ("false_positive_cluster", 800)]
        assert outputs("LONG") == (adjustments, backlog)


class TestGenerateWeightFeedback:
    """Tests for generate_weight_feedback function."""

    def test_no_feedback_below_threshold(self, sample_postmortems):
        """Test that no adjustments are made with small sample size."""
        metrics = calculate_skill_metrics(sample_postmortems)
        feedback = generate_weight_feedback(metrics, min_sample_size=20)

        assert feedback["skill_adjustments"] == []
        assert feedback["confidence"] == "LOW"

    def test_feedback_with_sufficient_samples(self, large_postmortem_set):
        """Test weight feedback generation with sufficient samples."""
        metrics = calculate_skill_metrics(large_postmortem_set)
        feedback = generate_weight_feedback(metrics, min_sample_size=20)

        assert len(feedback["skill_adjustments"]) > 0
        assert feedback["confidence"] in ("MEDIUM", "HIGH")

        # Check structure
        for adj in feedback["skill_adjustments"]:
            assert "skill" in adj
            assert "current_weight" in adj
            assert "suggested_weight" in adj
            assert "reason" in adj
            assert 0.3 <= adj["suggested_weight"] <= 2.0

    def test_schema_version(self, large_postmortem_set):
        """Test that output includes schema version."""
        metrics = calculate_skill_metrics(large_postmortem_set)
        feedback = generate_weight_feedback(metrics)

        assert feedback["schema_version"] == "1.0"
        assert "generated_at" in feedback


class TestGenerateImprovementBacklog:
    """Tests for generate_improvement_backlog function."""

    def test_backlog_with_high_fp_rate(self, large_postmortem_set):
        """Test backlog generation for high false positive rate."""
        metrics = calculate_skill_metrics(large_postmortem_set)
        backlog = generate_improvement_backlog(metrics, large_postmortem_set, min_sample_size=15)

        # Should have at least one entry for vcp-screener FP cluster
        assert len(backlog) > 0

        # Check structure
        for entry in backlog:
            assert "skill" in entry
            assert "issue_type" in entry
            assert "severity" in entry
            assert "evidence" in entry
            assert "suggested_action" in entry
            assert "priority_score" in entry
            assert "generated_by" in entry
            assert entry["generated_by"] == "signal-postmortem"

    def test_backlog_sorted_by_priority(self, large_postmortem_set):
        """Test that backlog is sorted by priority score descending."""
        metrics = calculate_skill_metrics(large_postmortem_set)
        backlog = generate_improvement_backlog(metrics, large_postmortem_set, min_sample_size=15)

        if len(backlog) > 1:
            for i in range(len(backlog) - 1):
                assert backlog[i]["priority_score"] >= backlog[i + 1]["priority_score"]


class TestAnalyzeRegimeCorrelation:
    """Tests for analyze_regime_correlation function."""

    def test_finds_risk_off_correlation(self, large_postmortem_set):
        """Test that RISK_OFF correlation is detected for vcp-screener."""
        result = analyze_regime_correlation(large_postmortem_set, "vcp-screener")

        # VCP-screener has FPs concentrated in RISK_OFF regime
        assert result == "RISK_OFF"

    def test_no_correlation_for_clean_skill(self, sample_postmortems):
        """Test no correlation for skill with too few samples per regime."""
        result = analyze_regime_correlation(sample_postmortems, "canslim-screener")

        # Not enough samples to establish correlation
        assert result == "NONE"


class TestGenerateSummary:
    """Tests for generate_summary function."""

    def test_summary_contains_required_sections(self, large_postmortem_set):
        """Test that summary contains all required sections."""
        metrics = calculate_skill_metrics(large_postmortem_set)
        summary = generate_summary(metrics, large_postmortem_set, ["skill", "month"])

        assert "# Signal Postmortem Summary" in summary
        assert "## Overall Statistics" in summary
        assert "## By Skill" in summary
        assert "## By Month" in summary
        assert "## Outcome Distribution" in summary

    def test_summary_markdown_table_format(self, large_postmortem_set):
        """Test that summary uses proper markdown table format."""
        metrics = calculate_skill_metrics(large_postmortem_set)
        summary = generate_summary(metrics, large_postmortem_set, ["skill"])

        # Check for table headers
        assert "| Skill | Samples |" in summary
        assert "|-------|---------|" in summary


class TestIntegration:
    """Integration tests for analyzer flow."""

    def test_full_analysis_flow(self, tmp_path, large_postmortem_set):
        """Test complete analysis flow with file output."""
        # Write postmortems to temp directory
        pm_dir = tmp_path / "postmortems"
        pm_dir.mkdir()

        for pm in large_postmortem_set:
            with open(pm_dir / f"{pm['postmortem_id']}.json", "w", encoding="utf-8") as f:
                json.dump(pm, f)

        # Calculate metrics
        metrics = calculate_skill_metrics(large_postmortem_set)

        # Generate all outputs
        feedback = generate_weight_feedback(metrics, min_sample_size=20)
        backlog = generate_improvement_backlog(metrics, large_postmortem_set, min_sample_size=15)
        summary = generate_summary(metrics, large_postmortem_set, ["skill", "month"])

        # Verify outputs are non-empty and well-formed
        assert len(feedback["skill_adjustments"]) >= 0  # May or may not have adjustments
        assert len(backlog) >= 0  # May or may not have issues
        assert len(summary) > 100  # Should have substantial content


class TestLoadPostmortems:
    """Tests for load_postmortems defensive handling of malformed inputs."""

    @pytest.mark.parametrize("payload", [[], "not-an-object", 42, None, True])
    def test_skips_non_object_json_files_with_warning(self, tmp_path, capsys, payload):
        """A non-object JSON file warns and is skipped without aborting valid loads."""
        fixed_now = datetime(2026, 4, 1, 12, 0, 0)
        valid = {
            "postmortem_id": "pm_valid",
            "source_skill": "vcp-screener",
            "outcome_category": "TRUE_POSITIVE",
            "recorded_at": "2026-03-20T10:00:00Z",
        }
        (tmp_path / "pm_bad.json").write_text(json.dumps(payload), encoding="utf-8")
        (tmp_path / "pm_valid.json").write_text(json.dumps(valid), encoding="utf-8")

        loaded = load_postmortems(str(tmp_path), days_back=90, now=fixed_now)
        stderr = capsys.readouterr().err

        assert loaded == [valid]
        assert "Warning:" in stderr
        assert "pm_bad.json" in stderr

    @pytest.mark.parametrize(
        "recorded_at", [12345, ["2026-03-20T10:00:00Z"], True, {"ts": "2026-03-20"}]
    )
    def test_non_string_recorded_at_does_not_abort_loading(self, tmp_path, recorded_at):
        """A truthy non-string recorded_at is ignored for cutoff without raising AttributeError."""
        fixed_now = datetime(2026, 4, 1, 12, 0, 0)
        non_string_rec = {
            "postmortem_id": "pm_nonstr",
            "source_skill": "vcp-screener",
            "outcome_category": "TRUE_POSITIVE",
            "recorded_at": recorded_at,
        }
        stale_rec = {
            "postmortem_id": "pm_stale",
            "source_skill": "vcp-screener",
            "outcome_category": "TRUE_POSITIVE",
            "recorded_at": "2025-01-01T00:00:00Z",
        }
        (tmp_path / "pm_nonstr.json").write_text(json.dumps(non_string_rec), encoding="utf-8")
        (tmp_path / "pm_stale.json").write_text(json.dumps(stale_rec), encoding="utf-8")

        loaded = load_postmortems(str(tmp_path), days_back=90, now=fixed_now)

        assert loaded == [non_string_rec]

    def test_malformed_json_file_still_warns_and_loads_valid(self, tmp_path, capsys):
        """A syntax-invalid JSON file warns and does not block valid records."""
        fixed_now = datetime(2026, 4, 1, 12, 0, 0)
        valid = {
            "postmortem_id": "pm_ok",
            "source_skill": "vcp-screener",
            "outcome_category": "TRUE_POSITIVE",
            "recorded_at": "2026-03-25T10:00:00Z",
        }
        (tmp_path / "pm_broken.json").write_text("{invalid json", encoding="utf-8")
        (tmp_path / "pm_ok.json").write_text(json.dumps(valid), encoding="utf-8")

        loaded = load_postmortems(str(tmp_path), days_back=90, now=fixed_now)
        stderr = capsys.readouterr().err

        assert loaded == [valid]
        assert "Warning:" in stderr
        assert "pm_broken.json" in stderr
