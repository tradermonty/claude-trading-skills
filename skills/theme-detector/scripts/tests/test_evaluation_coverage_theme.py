"""evaluation_coverage accounting for theme-detector (#923). Offline fixtures only."""

import json
from datetime import date
from unittest.mock import Mock

import etf_scanner
import finviz_performance_client
import pytest
import theme_detector
import uptrend_client
from evaluation_coverage import validate_evaluation_coverage
from report_generator import generate_json_report, generate_markdown_report
from theme_coverage import split_measured_industries, theme_unavailable

TECH = ["Semiconductors", "Software - Application", "Software - Infrastructure"]
CONFIG = {
    "cross_sector_min_matches": 2,
    "vertical_min_industries": 99,
    "cross_sector": [
        {
            "theme_name": "Fictional AI",
            "matching_keywords": TECH,
            "proxy_etfs": ["ETFA"],
            "static_stocks": ["AAA", "BBB", "CCC"],
        }
    ],
}


def industry(name, **changes):
    row = {
        "name": name,
        "perf_1w": 0.04,
        "perf_1m": 0.10,
        "perf_3m": 0.20,
        "perf_6m": 0.30,
        "perf_1y": 0.40,
        "perf_ytd": 0.10,
    }
    row.update(changes)
    return row


def empty_industry(name):
    return {"name": name, **{key: None for key in industry(name) if key != "name"}}


@pytest.fixture
def run_cli(monkeypatch, tmp_path, capsys):
    def run(rows, *, etf=True, stocks=True, uptrend=True, blank=(), config=CONFIG):
        class FakeScanner:
            def __init__(self, *args, **kwargs):
                pass

            def batch_etf_volume_ratios(self, symbols):
                value = 100.0 if etf else None
                return {s: {"symbol": s, "vol_20d": value, "vol_60d": value} for s in symbols}

            def batch_stock_metrics(self, symbols):
                if not stocks:
                    return []
                return [
                    {
                        "symbol": s,
                        "rsi_14": 60,
                        "dist_from_52w_high": 0.1,
                        "dist_from_52w_low": 0.4,
                        "pe_ratio": None,
                    }
                    for s in symbols
                ]

            def backend_stats(self):
                return {"stock": {}, "etf": {}}

        def fetch_uptrend(errors=None, **_kwargs):
            if not uptrend:
                errors.append("HTTP 503")
                return {}
            return {
                "Technology": {
                    "ratio": 0.4,
                    "ma_10": 0.3,
                    "slope": 0.01,
                    "trend": "up",
                    "latest_date": "2026-07-02",
                }
            }

        def fetch_industries(provenance=None, **_kwargs):
            provenance.update(source="public", fallback_reason=None)
            if blank:
                provenance["blank_names"] = list(blank)
            return [dict(row) for row in rows]

        monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
        monkeypatch.delenv("FMP_API_KEY", raising=False)
        monkeypatch.setattr(etf_scanner, "ETFScanner", FakeScanner)
        monkeypatch.setattr(uptrend_client, "fetch_sector_uptrend_data", fetch_uptrend)
        monkeypatch.setattr(finviz_performance_client, "get_industry_performance", fetch_industries)
        monkeypatch.setattr("config_loader.load_themes_config", lambda _path: (config, {}))
        monkeypatch.setattr(theme_detector, "_live_market_date", lambda: date(2026, 7, 2))
        code = theme_detector.main(["--output-dir", str(tmp_path), "--no-history-update"])
        captured = capsys.readouterr()
        report = json.loads(captured.out)
        markdown = next(tmp_path.glob("theme_detector_*.md")).read_text(encoding="utf-8")
        assert validate_evaluation_coverage(report["evaluation_coverage"]) == []
        return code, report, markdown, captured.err

    return run


def test_all_evidence_available_is_complete(run_cli):
    code, report, markdown, stderr = run_cli([industry(name) for name in TECH])

    block = report["evaluation_coverage"]
    assert code == 0
    assert (block["universe_size"], block["evaluated"], block["verdict"]) == (4, 4, "complete")
    assert report["themes"]["all"][0]["evaluation_unavailable"] == {}
    assert "**Evaluation Coverage:** 4 / 4 (complete)" in markdown
    assert "3 / 3 industries, 1 / 1 themes" in markdown
    assert "Evaluation coverage: 4 / 4 (complete)" in stderr
    assert "undetermined" not in markdown


def test_no_usable_industry_performance_is_not_evaluable(run_cli):
    """Every horizon empty: the report must not read as 'no themes today'."""
    code, report, markdown, _ = run_cli([empty_industry(name) for name in TECH])

    assert code == 0
    assert report["summary"]["total_themes"] == 0
    assert report["evaluation_coverage"] == {
        "schema_version": "1.0",
        "universe_size": 3,
        "evaluated": 0,
        "not_evaluated": 3,
        "not_evaluated_reasons": {"missing_data": 3},
        "verdict": "not_evaluable",
    }
    assert "undetermined" in markdown


def test_failed_enrichment_leaves_the_theme_unevaluated_but_scored(run_cli):
    rows = [industry(name) for name in TECH]
    _, report, markdown, _ = run_cli(rows, etf=False, stocks=False, uptrend=False)

    theme = report["themes"]["all"][0]
    assert theme["evaluation_unavailable"] == {
        "volume_intensity": "missing_data",
        "uptrend_signal": "provider_error",
        "stock_metrics": "missing_data",
    }
    assert theme["heat"] > 0  # the existing fallback score is kept
    block = report["evaluation_coverage"]
    assert (block["evaluated"], block["not_evaluated"], block["verdict"]) == (3, 1, "partial")
    assert block["not_evaluated_reasons"] == {"missing_data": 1}
    assert "3 / 3 industries, 0 / 1 themes" in markdown


def test_blank_and_non_finite_industries_are_counted_but_not_ranked(run_cli):
    """Both must be settled before outlier capping, which would turn +inf into a rankable value."""
    rows = [industry(name) for name in TECH] + [industry("Steel", perf_1w=float("inf"))]
    _, report, markdown, _ = run_cli(rows, blank=["Copper"])

    assert {row["name"] for row in report["industry_rankings"]["top"]} == set(TECH)
    block = report["evaluation_coverage"]
    assert (block["universe_size"], block["evaluated"]) == (6, 4)
    assert block["not_evaluated_reasons"] == {"invalid_data": 1, "missing_data": 1}
    line = next(row for row in markdown.splitlines() if "Evaluation Coverage" in row)
    assert "invalid_data 1" in line and "missing_data 1" in line
    assert "undetermined" not in markdown  # a theme was found


def test_themes_sharing_a_name_count_separately(run_cli):
    config = {**CONFIG, "cross_sector": CONFIG["cross_sector"] * 2}
    _, report, _, _ = run_cli([industry(name) for name in TECH], config=config)

    assert len(report["themes"]["all"]) == 2
    assert report["evaluation_coverage"]["universe_size"] == 5


def test_industry_missing_one_weighted_horizon_is_left_out_of_ranking(run_cli):
    rows = [industry(name) for name in TECH] + [industry("Banks - Diversified", perf_6m=None)]
    _, report, _, _ = run_cli(rows)

    ranked = {row["name"] for row in report["industry_rankings"]["top"]}
    assert ranked == set(TECH)
    assert report["evaluation_coverage"]["not_evaluated_reasons"] == {"missing_data": 1}
    assert report["evaluation_coverage"]["verdict"] == "partial"


def test_zero_themes_from_measured_industries_is_a_complete_result(run_cli):
    _, report, markdown, _ = run_cli([industry("Banks - Diversified")])

    assert report["summary"]["total_themes"] == 0
    assert report["evaluation_coverage"]["verdict"] == "complete"
    assert "undetermined" not in markdown


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_horizon_is_invalid_data(value):
    measured, outcomes = split_measured_industries(
        [industry("Semiconductors", perf_1w=value), industry("Steel")]
    )
    assert [row["name"] for row in measured] == ["Steel"]
    assert outcomes == {"Semiconductors": "invalid_data", "Steel": None}


def test_optional_horizons_do_not_affect_an_industry():
    rows = [industry("Steel", perf_1y=None, perf_ytd=None)]
    measured, outcomes = split_measured_industries(rows)
    assert measured == rows
    assert outcomes == {"Steel": None}


def test_duplicate_industry_counts_once_and_keeps_the_measured_row():
    _, outcomes = split_measured_industries([industry("Steel"), empty_industry("Steel")])
    assert outcomes == {"Steel": None}
    _, outcomes = split_measured_industries([empty_industry("Steel"), industry("Steel")])
    assert outcomes == {"Steel": None}


def test_elite_industry_without_any_value_still_counts(monkeypatch):
    """The Elite client leaves blank groups out of its rows; coverage must not lose them."""
    columns = finviz_performance_client.ELITE_COLUMNS
    text = ",".join(["Name", *columns]) + "\n"
    text += ",".join(["Steel", *["1%"] * len(columns)]) + "\n"
    text += ",".join(["Copper", *["-"] * len(columns)]) + "\n"
    monkeypatch.setattr(finviz_performance_client, "ELITE_MIN_ROWS", {"industry": 1})
    monkeypatch.setattr(
        finviz_performance_client.requests,
        "get",
        lambda *_a, **_k: Mock(status_code=200, text=text),
    )
    provenance = {}
    rows = finviz_performance_client.get_industry_performance(
        "fictional-elite-key", provenance=provenance
    )
    assert [row["name"] for row in rows] == ["Steel"]
    _, outcomes = split_measured_industries(rows, provenance["blank_names"])
    assert outcomes == {"Copper": "missing_data", "Steel": None}


def test_inputs_that_do_not_apply_are_not_required():
    """A discovered theme has no ETFs, stocks or mapped sector to fetch."""
    theme = {"proxy_etfs": [], "sector_weights": {"Unknown": 1.0}}
    assert (
        theme_unavailable(
            theme,
            volume=None,
            sector_uptrend={},
            extremity=None,
            price_extreme=None,
            stocks_expected=False,
        )
        == {}
    )


def test_every_known_sector_needs_uptrend_data():
    theme = {"proxy_etfs": [], "sector_weights": {"Energy": 0.5, "Technology": 0.5}}
    unavailable = theme_unavailable(
        theme,
        volume=None,
        sector_uptrend={"Technology": {"ratio": 0.4}},
        extremity=50.0,
        price_extreme=None,
        stocks_expected=True,
    )
    assert unavailable == {"uptrend_signal": "missing_data", "stock_metrics": "missing_data"}


def test_report_without_a_block_stays_supported():
    report = generate_json_report([], {"top": [], "bottom": []}, {}, {})
    assert "evaluation_coverage" not in report
    assert "Evaluation Coverage" not in generate_markdown_report(report)
