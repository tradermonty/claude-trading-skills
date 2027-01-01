"""Unit tests for build_review_queue.py trigger logic."""

import json
import sys

import pytest
from build_review_queue import (
    build_report,
    evaluate_holding,
    float_history,
    main,
    render_markdown,
    t1_dividend_cut_or_suspension,
    t2_coverage_deterioration,
    t3_credit_stress_proxy,
    t4_governance_or_filing_alert,
    t5_structural_decline,
    t6_dividend_policy_change,
)


def test_t6_variable_policy_flag_reviews() -> None:
    finding = t6_dividend_policy_change(
        {"ticker": "CALM", "dividend": {"flags": {"variable_policy_flag": True}}}
    )
    assert finding is not None
    assert finding.trigger == "T6" and finding.status == "REVIEW"


def test_t6_freeze_flag_warns_via_inline_flags() -> None:
    # Flags read directly off `dividend` (convenience path) also work.
    finding = t6_dividend_policy_change({"ticker": "CMCSA", "dividend": {"freeze_flag": True}})
    assert finding is not None
    assert finding.trigger == "T6" and finding.status == "WARN"


def test_t6_special_flag_warns() -> None:
    finding = t6_dividend_policy_change(
        {"ticker": "ORI", "dividend": {"flags": {"special_dividend_flag": True}}}
    )
    assert finding is not None and finding.status == "WARN"


def test_t6_missing_flags_is_not_evaluated() -> None:
    finding = t6_dividend_policy_change({"ticker": "JNJ", "dividend": {}})
    assert finding is not None
    assert finding.status == "NOT_EVALUATED"
    assert "missing boolean dividend flags" in finding.reason


def test_t6_all_false_flags_is_evaluated() -> None:
    holding = {
        "ticker": "JNJ",
        "dividend": {
            "flags": {
                "cut_flag": False,
                "variable_policy_flag": False,
                "freeze_flag": False,
                "special_dividend_flag": False,
            }
        },
    }
    assert t6_dividend_policy_change(holding) is None


def test_unknown_schema_version_is_tolerated() -> None:
    # A newer upstream schema_version + unknown fields must not break eval.
    holding = {
        "ticker": "CALM",
        "schema_version": 999,
        "future_field": {"x": 1},
        "dividend": {"flags": {"variable_policy_flag": True}, "new_subfield": 42},
    }
    result = evaluate_holding(holding)
    assert result["status"] == "REVIEW"


def test_t1_detects_dividend_cut() -> None:
    holding = {
        "ticker": "AAA",
        "dividend": {"latest_regular": 0.20, "prior_regular": 0.25, "is_missing": False},
    }
    finding = t1_dividend_cut_or_suspension(holding)
    assert finding is not None
    assert finding.status == "REVIEW"
    assert finding.trigger == "T1"


def test_t1_detects_missing_dividend_data() -> None:
    holding = {
        "ticker": "BBB",
        "dividend": {"latest_regular": None, "prior_regular": 0.50, "is_missing": True},
    }
    finding = t1_dividend_cut_or_suspension(holding)
    assert finding is not None
    assert finding.status == "REVIEW"
    assert finding.trigger == "T1"
    assert "missing" in finding.reason.lower()


def test_t2_returns_review_when_history_shows_two_consecutive_breaches() -> None:
    holding = {
        "instrument_type": "stock",
        "cashflow": {
            "fcf": 100.0,
            "dividends_paid": 130.0,
            "coverage_ratio_history": [1.05, 1.10],
        },
    }
    finding = t2_coverage_deterioration(holding)
    assert finding is not None
    assert finding.status == "REVIEW"
    assert finding.trigger == "T2"


def test_t2_returns_warn_for_single_period_breach_only() -> None:
    holding = {
        "instrument_type": "stock",
        "cashflow": {
            "fcf": 100.0,
            "dividends_paid": 110.0,
            "coverage_ratio_history": [0.75, 0.90],
        },
    }
    finding = t2_coverage_deterioration(holding)
    assert finding is not None
    assert finding.status == "WARN"
    assert finding.trigger == "T2"


def test_t2_returns_review_when_denominator_non_positive_with_distribution() -> None:
    holding = {
        "instrument_type": "stock",
        "cashflow": {
            "fcf": -5.0,
            "dividends_paid": 120.0,
            "coverage_ratio_history": [],
        },
    }
    finding = t2_coverage_deterioration(holding)
    assert finding is not None
    assert finding.status == "REVIEW"


def test_t2_warns_when_ratio_above_point8_and_rising() -> None:
    holding = {
        "instrument_type": "stock",
        "cashflow": {
            "fcf": 100.0,
            "dividends_paid": 80.0,
            "coverage_ratio_history": [0.70, 0.85],
        },
    }
    finding = t2_coverage_deterioration(holding)
    assert finding is not None
    assert finding.status == "WARN"


def test_t3_returns_review_on_debt_up_and_coverage_weakening() -> None:
    holding = {
        "balance_sheet": {
            "net_debt_history": [1000, 1200, 1400],
            "interest_coverage_history": [4.0, 3.0, 2.3],
        },
        "capital_returns": {"buybacks": 10.0, "dividends_paid": 60.0, "fcf": 100.0},
    }
    finding = t3_credit_stress_proxy(holding)
    assert finding is not None
    assert finding.status == "REVIEW"
    assert finding.trigger == "T3"


def test_t3_returns_warn_on_debt_up_only() -> None:
    holding = {
        "balance_sheet": {
            "net_debt_history": [1000, 1200, 1400],
            "interest_coverage_history": [6.0, 6.1, 6.2],
        },
        "capital_returns": {"buybacks": 10.0, "dividends_paid": 60.0, "fcf": 1000.0},
    }
    finding = t3_credit_stress_proxy(holding)
    assert finding is not None
    assert finding.status == "WARN"
    assert finding.trigger == "T3"


def test_t4_detects_item_402_keyword() -> None:
    holding = {
        "filings": {"recent_text": "The company filed 8-K Item 4.02 non-reliance disclosure."}
    }
    finding = t4_governance_or_filing_alert(holding)
    assert finding is not None
    assert finding.status == "REVIEW"
    assert finding.trigger == "T4"


def test_t5_warns_on_two_structural_decline_signals() -> None:
    holding = {
        "operations": {
            "revenue_cagr_5y": -1.0,
            "margin_trend": "down",
            "guidance_trend": "flat",
            "dividend_growth_stalled": False,
        }
    }
    finding = t5_structural_decline(holding)
    assert finding is not None
    assert finding.status == "WARN"
    assert finding.trigger == "T5"


def test_t5_returns_review_on_three_or_more_signals() -> None:
    holding = {
        "operations": {
            "revenue_cagr_5y": -2.5,
            "margin_trend": "down",
            "guidance_trend": "down",
            "dividend_growth_stalled": False,
        }
    }
    finding = t5_structural_decline(holding)
    assert finding is not None
    assert finding.status == "REVIEW"
    assert finding.trigger == "T5"
    assert finding.evidence["score"] >= 3


def test_render_markdown_title_includes_as_of_date() -> None:
    report = {
        "generated_at": "2026-02-22T00:00:00+00:00",
        "as_of": "2026-02-22",
        "summary": {"OK": 1, "INSUFFICIENT_DATA": 0, "WARN": 0, "REVIEW": 0},
        "results": [
            {"ticker": "AAA", "status": "OK", "actions": [], "findings": []},
        ],
    }
    markdown = render_markdown(report)
    assert markdown.splitlines()[0] == "# Dividend Review Queue (as_of: 2026-02-22)"


def test_build_report_counts_states() -> None:
    payload = {
        "as_of": "2026-02-22",
        "holdings": [
            {
                "ticker": "AAA",
                "instrument_type": "stock",
                "dividend": {"latest_regular": 0.1, "prior_regular": 0.2, "is_missing": False},
            },
            {
                "ticker": "BBB",
                "instrument_type": "stock",
                "dividend": {"latest_regular": 0.2, "prior_regular": 0.2, "is_missing": False},
            },
        ],
    }
    report = build_report(payload)
    assert report["summary"] == {"OK": 0, "INSUFFICIENT_DATA": 1, "WARN": 0, "REVIEW": 1}
    by_ticker = {row["ticker"]: row for row in report["results"]}
    assert by_ticker["AAA"]["status"] == "REVIEW"
    assert by_ticker["BBB"]["status"] == "INSUFFICIENT_DATA"
    assert by_ticker["BBB"]["actions"] == ["collect_missing_inputs", "pause_buy_adds_optional"]


def test_build_report_handles_empty_holdings() -> None:
    payload = {
        "as_of": "2026-02-22",
        "holdings": [],
    }
    report = build_report(payload)
    assert report["summary"] == {"OK": 0, "INSUFFICIENT_DATA": 0, "WARN": 0, "REVIEW": 0}
    assert report["results"] == []


def test_main_with_output_dir(tmp_path) -> None:
    import json
    import subprocess
    import sys
    from pathlib import Path

    input_data = {
        "as_of": "2026-02-27",
        "holdings": [
            {
                "ticker": "TEST",
                "instrument_type": "stock",
                "dividend": {"latest_regular": 0.5, "prior_regular": 0.5, "is_missing": False},
            },
        ],
    }
    input_file = tmp_path / "input.json"
    input_file.write_text(json.dumps(input_data), encoding="utf-8")

    output_dir = tmp_path / "output"

    script_path = Path(__file__).parent.parent / "build_review_queue.py"
    result = subprocess.run(
        [
            sys.executable,
            str(script_path),
            "--input",
            str(input_file),
            "--output-dir",
            str(output_dir),
        ],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, f"Script failed: {result.stderr}"
    assert output_dir.exists()

    json_files = list(output_dir.glob("review_queue_*.json"))
    md_files = list(output_dir.glob("review_queue_*.md"))
    assert len(json_files) == 1, f"Expected 1 JSON file, found {len(json_files)}"
    assert len(md_files) == 1, f"Expected 1 MD file, found {len(md_files)}"

    report = json.loads(json_files[0].read_text())
    assert report["summary"]["INSUFFICIENT_DATA"] == 1
    assert report["summary"]["OK"] == 0


def _complete_clean_holding() -> dict:
    """A holding with every trigger input supplied and no trigger firing."""
    return {
        "ticker": "CLEAN",
        "instrument_type": "stock",
        "dividend": {
            "latest_regular": 1.0,
            "prior_regular": 1.0,
            "is_missing": False,
            "flags": {
                "cut_flag": False,
                "variable_policy_flag": False,
                "freeze_flag": False,
                "special_dividend_flag": False,
            },
        },
        "cashflow": {"fcf": 100.0, "dividends_paid": 50.0},
        "balance_sheet": {
            "net_debt_history": [1000.0, 900.0, 800.0],
            "interest_coverage_history": [5.0, 5.5],
        },
        "filings": {"recent_text": "8-K filed. Routine quarterly update."},
        "operations": {
            "revenue_cagr_5y": 3.0,
            "margin_trend": "flat",
            "guidance_trend": "flat",
            "dividend_growth_stalled": False,
        },
    }


def test_complete_clean_holding_is_ok() -> None:
    result = evaluate_holding(_complete_clean_holding())
    assert result["status"] == "OK"
    assert result["findings"] == []
    assert result["actions"] == []


def test_empty_holding_is_not_ok() -> None:
    """#1192 row 1: a ticker with no inputs cannot be a confirmed pass."""
    result = evaluate_holding({"ticker": "XYZ"})
    assert result["status"] == "INSUFFICIENT_DATA"
    assert result["actions"] == ["collect_missing_inputs", "pause_buy_adds_optional"]
    assert {f["trigger"] for f in result["findings"]} == {"T1", "T2", "T3", "T4", "T5", "T6"}
    assert all(f["status"] == "NOT_EVALUATED" for f in result["findings"])


def test_reit_without_ffo_is_not_ok() -> None:
    """#1192 row 2: T2 needs the REIT denominator (ffo), not fcf."""
    holding = _complete_clean_holding()
    holding["instrument_type"] = "reit"
    holding["cashflow"] = {"fcf": -5.0, "dividends_paid": 100.0}
    result = evaluate_holding(holding)
    assert result["status"] == "INSUFFICIENT_DATA"
    t2 = next(f for f in result["findings"] if f["trigger"] == "T2")
    assert t2["status"] == "NOT_EVALUATED"
    assert "cashflow.ffo" in t2["reason"]


def test_negative_dividends_paid_is_normalized() -> None:
    """#1192 row 3: raw negative outflow sign is normalized and measured."""
    holding = _complete_clean_holding()
    holding["cashflow"] = {"fcf": 100.0, "dividends_paid": -200.0}
    result = evaluate_holding(holding)
    t2 = next(f for f in result["findings"] if f["trigger"] == "T2")
    assert t2["status"] == "WARN"
    assert t2["evidence"]["dividends_paid"] == 200.0
    assert t2["evidence"]["dividends_paid_sign_normalized"] is True
    assert t2["evidence"]["current_ratio"] == 2.0


def test_non_finite_dividend_is_not_ok() -> None:
    """#1192 row 4: NaN cannot pass T1 as if the dividend were intact."""
    holding = _complete_clean_holding()
    holding["dividend"]["latest_regular"] = float("nan")
    result = evaluate_holding(holding)
    assert result["status"] == "INSUFFICIENT_DATA"
    t1 = next(f for f in result["findings"] if f["trigger"] == "T1")
    assert t1["status"] == "NOT_EVALUATED"
    assert "latest_regular" in t1["reason"]


def test_not_evaluated_does_not_hide_a_fired_signal() -> None:
    holding = {"ticker": "REIT", "instrument_type": "reit", "cashflow": {"fcf": -5.0}}
    holding["dividend"] = {"latest_regular": 0.5, "prior_regular": 0.5}
    holding["cashflow"]["coverage_ratio_history"] = [1.05, 1.10]
    result = evaluate_holding(holding)
    assert result["status"] == "REVIEW"
    t2 = next(f for f in result["findings"] if f["trigger"] == "T2")
    assert t2["status"] == "REVIEW"


def test_null_trend_is_not_treated_as_text() -> None:
    """PR #1204 review: null margin_trend must not become the string 'none'."""
    holding = _complete_clean_holding()
    holding["operations"]["margin_trend"] = None
    result = evaluate_holding(holding)
    assert result["status"] == "INSUFFICIENT_DATA"
    t5 = next(f for f in result["findings"] if f["trigger"] == "T5")
    assert t5["status"] == "NOT_EVALUATED"
    assert "operations.margin_trend" in t5["reason"]


def test_null_guidance_trend_is_not_treated_as_text() -> None:
    holding = _complete_clean_holding()
    holding["operations"]["guidance_trend"] = None
    result = evaluate_holding(holding)
    assert result["status"] == "INSUFFICIENT_DATA"
    t5 = next(f for f in result["findings"] if f["trigger"] == "T5")
    assert t5["status"] == "NOT_EVALUATED"
    assert "operations.guidance_trend" in t5["reason"]


def test_filing_headlines_with_only_null_items_is_not_evaluated() -> None:
    """PR #1204 review: [null] is not filing text."""
    holding = _complete_clean_holding()
    holding["filings"] = {"headlines": [None]}
    result = evaluate_holding(holding)
    assert result["status"] == "INSUFFICIENT_DATA"
    t4 = next(f for f in result["findings"] if f["trigger"] == "T4")
    assert t4["status"] == "NOT_EVALUATED"


def test_usable_headline_items_are_kept_next_to_unusable_ones() -> None:
    holding = _complete_clean_holding()
    holding["filings"] = {"headlines": [None, "Routine quarterly update", 42]}
    result = evaluate_holding(holding)
    assert result["status"] == "OK"


def test_missing_trend_does_not_hide_a_higher_severity_finding() -> None:
    holding = _complete_clean_holding()
    holding["operations"].update(
        revenue_cagr_5y=-2.0,
        margin_trend=None,
        guidance_trend="down",
        dividend_growth_stalled=True,
    )
    result = evaluate_holding(holding)
    assert result["status"] == "REVIEW"
    t5 = next(f for f in result["findings"] if f["trigger"] == "T5")
    assert t5["status"] == "REVIEW"


def test_unusable_filings_do_not_hide_a_higher_severity_finding() -> None:
    holding = _complete_clean_holding()
    holding["filings"] = {"headlines": [None]}
    holding["dividend"]["latest_regular"] = 0.5
    result = evaluate_holding(holding)
    assert result["status"] == "REVIEW"
    t1 = next(f for f in result["findings"] if f["trigger"] == "T1")
    assert t1["status"] == "REVIEW"


def test_missing_history_period_breaks_consecutive_breach_review() -> None:
    """A null between two high ratios must not become a two-period breach."""
    holding = {
        "instrument_type": "stock",
        "cashflow": {
            "fcf": 100.0,
            "dividends_paid": 50.0,
            "coverage_ratio_history": [1.1, None, 1.2],
        },
    }
    assert t2_coverage_deterioration(holding) is None


def test_missing_history_period_is_kept_in_evidence() -> None:
    assert float_history([1.1, None, 1.2]) == [1.1, None, 1.2]


def test_two_consecutive_finite_breaches_still_review_after_an_older_gap() -> None:
    holding = {
        "instrument_type": "stock",
        "cashflow": {
            "fcf": 100.0,
            "dividends_paid": 50.0,
            "coverage_ratio_history": [None, 1.1, 1.2],
        },
    }
    finding = t2_coverage_deterioration(holding)
    assert finding is not None
    assert finding.trigger == "T2" and finding.status == "REVIEW"


def test_missing_last_history_period_keeps_single_period_breach_as_warn() -> None:
    holding = {
        "instrument_type": "stock",
        "cashflow": {
            "fcf": 100.0,
            "dividends_paid": 120.0,
            "coverage_ratio_history": [1.1, None],
        },
    }
    finding = t2_coverage_deterioration(holding)
    assert finding is not None
    assert finding.status == "WARN"


def test_missing_net_debt_period_breaks_strictly_increasing() -> None:
    holding = {
        "balance_sheet": {
            "net_debt_history": [1000.0, None, 1200.0, 1400.0],
            "interest_coverage_history": [6.0, 6.1],
        },
        "capital_returns": {"buybacks": 10.0, "dividends_paid": 60.0, "fcf": 1000.0},
    }
    assert t3_credit_stress_proxy(holding) is None


def test_missing_coverage_period_does_not_count_as_falling() -> None:
    holding = {
        "balance_sheet": {
            "net_debt_history": [1000.0, 1200.0, 1400.0],
            "interest_coverage_history": [4.0, None],
        },
        "capital_returns": {"buybacks": 10.0, "dividends_paid": 60.0, "fcf": 1000.0},
    }
    finding = t3_credit_stress_proxy(holding)
    assert finding is not None
    assert finding.status == "WARN"  # debt_up alone; a null coverage row is not falling


def test_sparse_net_debt_history_is_not_evaluated() -> None:
    holding = {
        "balance_sheet": {
            "net_debt_history": [1000.0, None, None],
            "interest_coverage_history": [6.0, 6.1],
        },
    }
    finding = t3_credit_stress_proxy(holding)
    assert finding is not None
    assert finding.status == "NOT_EVALUATED"
    assert "net_debt_history" in finding.reason


def test_report_date_is_a_calendar_date_before_naming_outputs():
    import pytest

    for value in ("2026-02-29", "2026/01/02", "20260101", "2026-01-02/extra", True, 0, []):
        with pytest.raises(ValueError, match="as_of"):
            build_report({"as_of": value, "holdings": []})
    assert build_report({"as_of": "2024-02-29"})["as_of"] == "2024-02-29"


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ([], "Input JSON must be an object"),
        ({"holdings": [{}, None]}, r"holdings\[1\] must be an object"),
    ],
)
def test_build_report_rejects_invalid_input_shape(payload, message) -> None:
    with pytest.raises(ValueError, match=message):
        build_report(payload)


def test_main_reports_bad_holding_without_creating_reports(tmp_path, monkeypatch, capsys) -> None:
    source = tmp_path / "input.json"
    source.write_text(json.dumps({"holdings": ["not-an-object"]}), encoding="utf-8")
    output = tmp_path / "reports"
    monkeypatch.setattr(
        sys,
        "argv",
        ["build_review_queue.py", "--input", str(source), "--output-dir", str(output)],
    )

    assert main() == 1
    assert "holdings[0] must be an object" in capsys.readouterr().err
    assert not output.exists()


@pytest.mark.parametrize(
    "bad_row",
    [
        {},
        {"ticker": None},
        {"ticker": "  "},
        {"ticker": 123},
        {"ticker": "\ud800"},
        {"ticker": "DEMO", "cashflow": {"fcf": 1e-300, "dividends_paid": 1e200}},
    ],
    ids=["missing", "null", "blank", "numeric", "surrogate", "ratio-overflow"],
)
def test_invalid_later_row_preserves_both_queue_files(tmp_path, monkeypatch, capsys, bad_row):
    source = tmp_path / "input.json"
    payload = {"as_of": "2026-01-15", "holdings": [_complete_clean_holding(), bad_row]}
    source.write_text(json.dumps(payload), encoding="utf-8")
    output = tmp_path / "out"
    output.mkdir()
    for suffix in ("json", "md"):
        (output / f"review_queue_20260115.{suffix}").write_text("previous", encoding="utf-8")
    monkeypatch.setattr(
        sys, "argv", ["build_review_queue.py", "--input", str(source), "--output-dir", str(output)]
    )

    assert main() == 1
    captured = capsys.readouterr()
    assert not captured.out
    assert "holdings[1]" in captured.err
    field = "ratio" if "cashflow" in bad_row else "ticker"
    assert field in captured.err
    assert {path.name: path.read_text(encoding="utf-8") for path in output.iterdir()} == {
        "review_queue_20260115.json": "previous",
        "review_queue_20260115.md": "previous",
    }


def test_nonfinite_passthrough_evidence_cannot_publish_invalid_json(tmp_path, monkeypatch, capsys):
    # A newer upstream version is tolerated, but its value can reach T6 evidence.
    source = tmp_path / "input.json"
    source.write_text(
        '{"holdings":[{"ticker":"DEMO","schema_version":1e500,"dividend":{"freeze_flag":true}}]}',
        encoding="utf-8",
    )
    output = tmp_path / "out"
    monkeypatch.setattr(
        sys, "argv", ["build_review_queue.py", "--input", str(source), "--output-dir", str(output)]
    )
    assert main() == 1
    assert "Invalid input" in capsys.readouterr().err
    assert not output.exists()


def test_saved_queue_matches_schema_and_preserves_gaps(tmp_path, monkeypatch):
    from pathlib import Path

    from jsonschema import Draft202012Validator

    warn = _complete_clean_holding()
    warn["ticker"] = " demo "
    warn["cashflow"] = {"fcf": 100, "dividends_paid": -120, "coverage_ratio_history": [1.2, None]}
    review = _complete_clean_holding()
    review["ticker"] = "ALERT"
    review["filings"] = {"recent_text": "Item 4.02"}
    source = tmp_path / "input.json"
    payload = {
        "as_of": "2026-01-15",
        "holdings": [_complete_clean_holding(), warn, review, {"ticker": "PARTIAL"}],
    }
    source.write_text(json.dumps(payload), encoding="utf-8")
    output = tmp_path / "out"
    monkeypatch.setattr(
        sys, "argv", ["build_review_queue.py", "--input", str(source), "--output-dir", str(output)]
    )
    assert main() == 0
    schema_path = Path(__file__).resolve().parents[2] / "references/review-queue.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    report = json.loads((output / "review_queue_20260115.json").read_text(encoding="utf-8"))
    validator.validate(report)
    assert report["summary"] == {"OK": 1, "INSUFFICIENT_DATA": 1, "WARN": 1, "REVIEW": 1}
    assert [(row["ticker"], row["status"]) for row in report["results"]] == [
        ("CLEAN", "OK"),
        ("DEMO", "WARN"),
        ("ALERT", "REVIEW"),
        ("PARTIAL", "INSUFFICIENT_DATA"),
    ]
    (finding,) = report["results"][1]["findings"]
    assert finding["trigger"] == "T2"
    assert finding["evidence"]["coverage_ratio_history"] == [1.2, None]
    assert finding["evidence"]["current_ratio"] == 1.2
    assert finding["evidence"]["dividends_paid_sign_normalized"] is True
    assert "| ALERT | REVIEW | T4 |" in (output / "review_queue_20260115.md").read_text(
        encoding="utf-8"
    )
    report["results"][0]["ticker"] = ""
    assert not validator.is_valid(report)
