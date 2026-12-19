"""Fictional single-spec event panels and design compatibility."""

import hashlib
import json
from datetime import datetime, timezone

import empirical_review
import pytest
import review_strategy_drafts as rsd
import yaml
from empirical_review import review_evidence


@pytest.fixture
def panel():
    return {
        "draft_sha256": "abc",
        "expected_events": 30,
        "observations": [
            {
                "date": f"2020-01-{i // 3 + 1:02}",
                "security_id": f"S{i}",
                "gross_excess_bps": 10,
                "factor_adjusted_bps": 6,
                "cost_bps": 2,
            }
            for i in range(30)
        ],
    }


def assess(tmp_path, panel):
    path = tmp_path / "events.json"
    path.write_text(json.dumps(panel))
    return review_evidence(path, "abc", "PASS")


@pytest.mark.parametrize(
    "field,value,decision",
    [
        ("gross_excess_bps", 0, "no_predictive_edge"),
        ("factor_adjusted_bps", 0, "factor_exposure"),
        ("cost_bps", 6, "cost_erosion"),
        ("cost_bps", None, "insufficient_data"),
        ("cost_bps", 5.5, "ready_for_backtest"),
    ],
)
def test_decisions(tmp_path, panel, field, value, decision):
    for row in panel["observations"]:
        row[field] = value
    result = assess(tmp_path, panel)
    assert result["decision"] == decision and result["reason"]


def test_coverage(tmp_path, panel):
    rows = panel["observations"]
    rows.pop()
    rows.append(dict(rows[0], security_id=" s0 "))
    del rows[1]["factor_adjusted_bps"]
    result = assess(tmp_path, panel)
    assert result["decision"] == "insufficient_data"
    assert result["coverage"] == 28 / 30
    assert result["unique_events"] == 29 and result["duplicate_rows"] == 1
    rows.pop()
    rows.pop(1)
    panel["expected_events"] = 28
    assert assess(tmp_path, panel)["decision"] == "insufficient_events"


def test_dates_and_clusters(tmp_path, panel):
    rows = panel["observations"]
    for row in rows:
        row["date"] = "2020-01-01"
    assert assess(tmp_path, panel)["decision"] == "insufficient_events"
    for i, row in enumerate(rows[:10]):
        row["date"] = f"2020-02-{i + 1:02}"
    assert assess(tmp_path, panel)["decision"] == "concentration"
    for i, row in enumerate(rows):
        row["date"] = f"2020-01-{i + 1:02}"
        row["security_id"] = "SAME" if i < 8 else f"S{i}"
    result = assess(tmp_path, panel)
    assert result["max_security_share"] == 8 / 30
    assert result["decision"] == "concentration"
    rows.extend([dict(rows[-1], security_id=f"A{i}") for i in range(2)])
    panel["expected_events"] = 32
    assert assess(tmp_path, panel)["decision"] == "ready_for_backtest"


def test_one_outlier_cannot_reach_ready(tmp_path, panel):
    for row in panel["observations"]:
        row.update(gross_excess_bps=-10, factor_adjusted_bps=-10, cost_bps=0)
    panel["observations"][0].update(gross_excess_bps=10**6, factor_adjusted_bps=10**6)
    result = assess(tmp_path, panel)
    assert result["mean_net_bps"] > 0
    assert result["median_net_bps"] == -10
    assert result["decision"] == "outlier_driven"


def test_reports_date_span(tmp_path, panel):
    result = assess(tmp_path, panel)
    assert (result["first_date"], result["last_date"]) == ("2020-01-01", "2020-01-10")
    assert result["date_span_days"] == 9
    assert result["median_net_bps"] == 4


def test_accepts_current_us_market_date(tmp_path, panel, monkeypatch):
    class FrozenClock(datetime):
        @classmethod
        def now(cls, tz=None):
            instant = cls(2026, 6, 15, 1, tzinfo=timezone.utc)
            return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)

    monkeypatch.setattr(empirical_review, "datetime", FrozenClock)
    # At 01:00 UTC on June 15 it is still 21:00 EDT on June 14.
    panel["observations"][0]["date"] = "2026-06-14"
    assert assess(tmp_path, panel)["last_date"] == "2026-06-14"
    panel["observations"][0]["date"] = "2026-06-15"
    with pytest.raises(ValueError, match="Expected a non-future YYYY-MM-DD date"):
        assess(tmp_path, panel)


def test_without_timezone_database(tmp_path, panel, monkeypatch):
    from zoneinfo import ZoneInfoNotFoundError

    def missing(key):
        raise ZoneInfoNotFoundError(key)

    monkeypatch.setattr(empirical_review, "ZoneInfo", missing)
    assert assess(tmp_path, panel)["decision"] == "ready_for_backtest"


@pytest.mark.parametrize(
    "field,value",
    [
        ("cost_bps", -1),
        ("cost_bps", False),
        ("cost_bps", float("nan")),
        ("date", "2020-02-30"),
        ("date", "2999-01-01"),
        ("security_id", " "),
    ],
)
def test_invalid(tmp_path, panel, field, value):
    panel["observations"][0][field] = value
    with pytest.raises(ValueError):
        assess(tmp_path, panel)


def test_conflict(tmp_path, panel):
    panel["observations"].append(dict(panel["observations"][0], cost_bps=3))
    with pytest.raises(ValueError, match="Conflicting"):
        assess(tmp_path, panel)


@pytest.mark.parametrize(
    "count,adjusted,median,span",
    [
        (30, 1, "-1.0 bps", "2020-01-01 to 2020-01-10 (9 days)"),
        (30, 2, "0.0 bps", "2020-01-01 to 2020-01-10 (9 days)"),
        (4, 1, "unavailable", "2020-01-01 to 2020-01-02 (1 day)"),
        (1, 1, "unavailable", "2020-01-01 to 2020-01-01 (0 days)"),
        (0, 1, "unavailable", "unavailable"),
    ],
)
def test_review_summary_includes_median_and_date_span(
    tmp_path, panel, well_formed_breakout_draft, count, adjusted, median, span
):
    # A single gain lifts the mean even when the median is zero or negative.
    for row in panel["observations"][1:]:
        row["factor_adjusted_bps"] = adjusted
    panel["observations"][0]["factor_adjusted_bps"] = 100
    del panel["observations"][count:]
    evidence = assess(tmp_path, panel)
    output = rsd.build_output("drafts", 1, [rsd.review_draft(well_formed_breakout_draft)])
    output["reviews"][0]["empirical_review"] = evidence
    summary = rsd.build_markdown_summary(output)
    if count == 30:
        assert "outlier_driven" in summary
    assert f"Median net excess: {median}. Observed date span: {span}." in summary
    assert "positive median net excess" in summary


@pytest.mark.parametrize("flag", ["", "--strict-export", "--bias-checklist"])
def test_cli(tmp_path, panel, well_formed_breakout_draft, no_volume_filter_draft, flag):
    draft = tmp_path / "draft.yaml"
    draft.write_text(
        yaml.safe_dump(
            no_volume_filter_draft if flag == "--strict-export" else well_formed_breakout_draft
        )
    )
    evidence = tmp_path / "events.json"
    args = ["--draft", str(draft), "--output-dir", str(tmp_path), "--markdown-summary"]
    if flag:
        args.append(flag)
    else:
        args.extend(["--format", "json"])
    output = tmp_path / ("review.yaml" if flag else "review.json")
    assert rsd.main(args) == 0
    legacy = yaml.safe_load(output.read_text())["reviews"][0]
    assert "empirical_review" not in legacy
    assert "Median net excess" not in (tmp_path / "review_summary.md").read_text()
    panel["draft_sha256"] = hashlib.sha256(draft.read_bytes()).hexdigest()
    evidence.write_text(json.dumps(panel))
    args.extend(["--evidence", str(evidence)])
    assert rsd.main(args) == 0
    review = yaml.safe_load(output.read_text())["reviews"][0]
    result = review.pop("empirical_review")
    assert review == legacy
    assert result["decision"] == ("design_blocked" if flag else "ready_for_backtest")
    assert result["mean_net_bps"] == 4
    summary = (tmp_path / "review_summary.md").read_text()
    assert result["decision"] in summary
    assert "Median net excess: 4.0 bps" in summary
    draft.write_text(draft.read_text() + "\n")
    assert rsd.main(args) == 1
    assert rsd.main(["--drafts-dir", str(tmp_path), "--evidence", str(evidence)]) == 1


def test_mixed_specification(tmp_path, panel):
    panel["observations"][0]["draft_sha256"] = "another-draft"
    with pytest.raises(ValueError, match="draft_sha256"):
        assess(tmp_path, panel)
