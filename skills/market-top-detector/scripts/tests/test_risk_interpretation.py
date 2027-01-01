"""Risk interpretation must survive JSON and Markdown report rendering."""

import json

from historical_comparator import COMPONENT_KEYS, compare_to_historical
from report_generator import generate_json_report, generate_markdown_report
from scorer import calculate_composite_score


def test_report_no_match_and_uncalibrated_score(tmp_path):
    analysis = {
        "composite": calculate_composite_score({key: 70 for key in COMPONENT_KEYS}),
        "historical_comparison": compare_to_historical({key: 0 for key in COMPONENT_KEYS}),
    }
    json_path = tmp_path / "report.json"
    md_path = tmp_path / "report.md"
    generate_json_report(analysis, str(json_path))
    generate_markdown_report(analysis, str(md_path))
    saved = json.loads(json_path.read_text())
    for part in saved["composite"]["component_scores"].values():
        assert "effective_weight" not in part
    assert saved["composite"]["calibrated_probability"] is False
    assert saved["composite"]["score_kind"] == "heuristic_risk_score"
    assert saved["composite"]["zone"] == "Red (High Risk)"
    assert saved["historical_comparison"]["closest_match"] is None
    text = md_path.read_text()
    assert "Heuristic Risk Score" in text
    assert "not an estimated event probability" in text
    assert "No comparable episode" in text
    assert "Closest Pattern:** None" not in text


def test_partial_report_uses_effective_weights_without_changing_nominal_weights(tmp_path):
    scores = dict.fromkeys(COMPONENT_KEYS, 40)
    availability = {k: k in ("distribution_days", "defensive_rotation") for k in scores}
    analysis = {"composite": calculate_composite_score(scores, availability)}
    json_path = tmp_path / "partial.json"
    md_path = tmp_path / "partial.md"
    generate_json_report(analysis, str(json_path))
    generate_markdown_report(analysis, str(md_path))

    text = md_path.read_text(encoding="utf-8")
    assert "| **Distribution Day Count** | 62.5% |" in text
    assert "| **Defensive Sector Rotation** | 37.5% |" in text
    assert "| **Leading Stock Health** | N/A | N/A |" in text
    parts = json.loads(json_path.read_text(encoding="utf-8"))["composite"]["component_scores"]
    assert parts["defensive_rotation"]["weight"] == 0.15
    assert round(parts["defensive_rotation"]["effective_weight"], 6) == 0.375
    assert parts["defensive_rotation"]["weighted_contribution"] == 15.0
    assert parts["leading_stocks"]["effective_weight"] == 0.0
