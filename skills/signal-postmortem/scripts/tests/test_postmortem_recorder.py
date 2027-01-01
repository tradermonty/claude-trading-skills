"""
Tests for postmortem_recorder.py
"""

import json

import pytest
from postmortem_recorder import calculate_return, classify_outcome, create_postmortem_record


class TestCalculateReturn:
    """Tests for calculate_return function."""

    def test_positive_return(self):
        """Test positive return calculation."""
        result = calculate_return(100.0, 110.0)
        assert result == pytest.approx(0.10, rel=1e-6)

    def test_negative_return(self):
        """Test negative return calculation."""
        result = calculate_return(100.0, 95.0)
        assert result == pytest.approx(-0.05, rel=1e-6)

    def test_zero_entry_price(self):
        """Test handling of zero entry price."""
        result = calculate_return(0.0, 100.0)
        assert result == 0.0

    def test_no_change(self):
        """Test flat return."""
        result = calculate_return(100.0, 100.0)
        assert result == 0.0


class TestClassifyOutcome:
    """Tests for classify_outcome function."""

    @pytest.mark.parametrize("change", [0.0, 0.1, -0.1])
    def test_invalid_direction_cannot_be_scored_even_as_neutral(self, change):
        with pytest.raises(ValueError, match="predicted_direction must be LONG or SHORT"):
            classify_outcome("OTHER", change, "RISK_ON", "RISK_OFF")

    def test_true_positive_long(self):
        """Test TRUE_POSITIVE classification for LONG signal with positive return."""
        result = classify_outcome(
            predicted_direction="LONG",
            return_pct=0.05,
            regime_at_signal="RISK_ON",
            regime_at_exit="RISK_ON",
        )
        assert result == "TRUE_POSITIVE"

    def test_true_positive_short(self):
        """Test TRUE_POSITIVE classification for SHORT signal with negative return."""
        result = classify_outcome(
            predicted_direction="SHORT",
            return_pct=-0.03,
            regime_at_signal="RISK_OFF",
            regime_at_exit="RISK_OFF",
        )
        assert result == "TRUE_POSITIVE"

    def test_false_positive_long(self):
        """Test FALSE_POSITIVE classification for LONG signal with negative return."""
        result = classify_outcome(
            predicted_direction="LONG",
            return_pct=-0.015,
            regime_at_signal="RISK_ON",
            regime_at_exit="RISK_ON",
        )
        assert result == "FALSE_POSITIVE"

    def test_false_positive_severe(self):
        """Test FALSE_POSITIVE_SEVERE classification for large loss."""
        result = classify_outcome(
            predicted_direction="LONG",
            return_pct=-0.05,
            regime_at_signal="RISK_ON",
            regime_at_exit="RISK_ON",
        )
        assert result == "FALSE_POSITIVE_SEVERE"

    def test_neutral_flat_return(self):
        """Test NEUTRAL classification for flat return."""
        result = classify_outcome(
            predicted_direction="LONG",
            return_pct=0.002,
            regime_at_signal="RISK_ON",
            regime_at_exit="RISK_ON",
        )
        assert result == "NEUTRAL"

    def test_regime_mismatch(self):
        """Test REGIME_MISMATCH classification when regime changed."""
        result = classify_outcome(
            predicted_direction="LONG",
            return_pct=-0.03,
            regime_at_signal="RISK_ON",
            regime_at_exit="RISK_OFF",
        )
        assert result == "REGIME_MISMATCH"

    def test_regime_change_but_small_loss(self):
        """Test that small loss with regime change is not REGIME_MISMATCH."""
        result = classify_outcome(
            predicted_direction="LONG",
            return_pct=-0.01,
            regime_at_signal="RISK_ON",
            regime_at_exit="RISK_OFF",
        )
        # Should be FALSE_POSITIVE since loss is < 2%
        assert result == "FALSE_POSITIVE"


class TestCreatePostmortemRecord:
    """Tests for create_postmortem_record function."""

    @pytest.mark.parametrize(
        "fields",
        [
            {},
            {"predicted_direction": None},
            {"predicted_direction": "OTHER"},
            {"direction": "SHORT"},
        ],
    )
    def test_direct_record_creation_requires_an_explicit_prediction(self, fields):
        with pytest.raises(ValueError, match="predicted_direction must be LONG or SHORT"):
            create_postmortem_record(fields, {"5d": 0.1}, 110.0, "2026-01-06")

    @pytest.mark.parametrize("date", [20260101, "2026-01- 1", "2026-1-1", "2026-02-29"])
    def test_direct_record_rejects_malformed_signal_date(self, date):
        signal = {"predicted_direction": "LONG", "signal_date": date}
        with pytest.raises(ValueError, match="YYYY-MM-DD"):
            create_postmortem_record(signal, {"5d": 0.1}, 110.0, "2026-01-06")

    def test_basic_postmortem_creation(self):
        """Test basic postmortem record creation."""
        signal = {
            "signal_id": "sig_aapl_20260310_abc",
            "ticker": "AAPL",
            "signal_date": "2026-03-10",
            "predicted_direction": "LONG",
            "source_skill": "vcp-screener",
            "entry_price": 170.0,
            "regime": "RISK_ON",
        }

        realized_returns = {"5d": 0.032, "20d": 0.058}

        result = create_postmortem_record(
            signal=signal,
            realized_returns=realized_returns,
            exit_price=175.44,
            exit_date="2026-03-15",
        )

        assert result["schema_version"] == "1.0"
        assert result["postmortem_id"] == "pm_sig_aapl_20260310_abc"
        assert result["signal_id"] == "sig_aapl_20260310_abc"
        assert result["ticker"] == "AAPL"
        assert result["signal_date"] == "2026-03-10"
        assert result["source_skill"] == "vcp-screener"
        assert result["predicted_direction"] == "LONG"
        assert result["entry_price"] == 170.0
        assert result["realized_returns"]["5d"] == 0.032
        assert result["exit_price"] == 175.44
        assert result["exit_date"] == "2026-03-15"
        assert result["holding_days"] == 5
        assert result["outcome_category"] == "TRUE_POSITIVE"
        assert result["regime_at_signal"] == "RISK_ON"
        assert "recorded_at" in result

    def test_postmortem_with_false_positive(self):
        """Test postmortem record with false positive outcome."""
        signal = {
            "signal_id": "sig_nvda_20260305_xyz",
            "ticker": "NVDA",
            "signal_date": "2026-03-05",
            "predicted_direction": "LONG",
            "source_skill": "canslim-screener",
            "entry_price": 900.0,
            "regime": "RISK_ON",
        }

        realized_returns = {"5d": -0.033}

        result = create_postmortem_record(
            signal=signal,
            realized_returns=realized_returns,
            exit_price=870.3,
            exit_date="2026-03-10",
        )

        assert result["outcome_category"] == "FALSE_POSITIVE_SEVERE"
        assert result["holding_days"] == 5

    def test_postmortem_missing_dates(self):
        """Test postmortem with missing dates."""
        signal = {
            "signal_id": "sig_test_abc",
            "ticker": "TEST",
            "signal_date": "",
            "predicted_direction": "LONG",
            "source_skill": "test",
            "entry_price": 100.0,
        }

        result = create_postmortem_record(
            signal=signal, realized_returns={}, exit_price=105.0, exit_date=""
        )

        assert result["holding_days"] == 0
        assert result["outcome_category"] == "NEUTRAL"  # No returns data


class TestIntegration:
    """Integration tests for postmortem recording flow."""

    def test_full_postmortem_flow(self, tmp_path):
        """Test complete postmortem recording to file."""

        signal = {
            "signal_id": "sig_msft_20260301_test",
            "ticker": "MSFT",
            "signal_date": "2026-03-01",
            "predicted_direction": "LONG",
            "source_skill": "earnings-trade-analyzer",
            "entry_price": 420.0,
            "regime": "RISK_ON",
        }

        realized_returns = {"5d": 0.024, "20d": 0.045}

        postmortem = create_postmortem_record(
            signal=signal,
            realized_returns=realized_returns,
            exit_price=430.08,
            exit_date="2026-03-06",
        )

        # Write to file
        output_file = tmp_path / "pm_sig_msft_20260301_test.json"
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(postmortem, f, indent=2)

        # Read back and verify
        with open(output_file) as f:
            loaded = json.load(f)

        assert loaded["ticker"] == "MSFT"
        assert loaded["outcome_category"] == "TRUE_POSITIVE"
        assert loaded["realized_returns"]["5d"] == 0.024


@pytest.mark.parametrize(
    "dates",
    [
        ("2026-01-01", 20260101),
        (20260101, "2026-01-01"),
        (20260101,),
    ],
)
def test_batch_skips_non_string_dates(tmp_path, monkeypatch, capsys, dates):
    import sys

    import postmortem_recorder as recorder

    signals = [
        {
            "signal_id": f"sig-{i}",
            "ticker": "FICTION",
            "signal_date": date,
            "entry_price": 100.0,
            "predicted_direction": "LONG",
        }
        for i, date in enumerate(dates)
    ]
    source = tmp_path / "signals.json"
    source.write_text(json.dumps(signals), encoding="utf-8")
    out = tmp_path / "out"
    monkeypatch.setattr(
        recorder, "fetch_price_data", lambda *_: {"2026-01-01": 100.0, "2026-01-06": 100.0}
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            recorder.__file__,
            "--signals-file",
            str(source),
            "--output-dir",
            str(out),
            "--holding-periods",
            "5",
            "--api-key",
            "fictional-key",
        ],
    )

    expected = [f"pm_sig-{i}" for i, date in enumerate(dates) if isinstance(date, str)]
    if expected:
        assert recorder.main() is None
    else:
        with pytest.raises(SystemExit) as stopped:
            recorder.main()
        assert stopped.value.code == 1
    assert "signal_date must be a date string" in capsys.readouterr().err
    summaries = list(out.glob("postmortem_batch_*.json"))
    assert len(summaries) == 1
    summary = json.loads(summaries[0].read_text(encoding="utf-8"))
    assert (summary["total_signals"], summary["processed"], summary["skipped"]) == (
        len(dates),
        len(expected),
        len(dates) - len(expected),
    )
    assert [row["postmortem_id"] for row in summary["postmortems"]] == expected
    assert sorted(p.stem for p in (out / "postmortems").glob("*.json")) == expected
