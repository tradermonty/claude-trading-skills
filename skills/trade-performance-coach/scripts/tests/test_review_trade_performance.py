from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT_DIR = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(SCRIPT_DIR))

import review_trade_performance as rpc  # noqa: E402


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_clean_process_loss_is_ok_or_warn_without_behavior_tag():
    report = rpc.build_review(load("single_trade_clean_loss.json"), ["fixture"])
    assert report["overall_verdict"] == "OK"
    assert report["summary"]["primary_root_cause"] == "randomness"
    assert report["scores"]["risk_score"] == 100
    tags = {t["tag"] for t in report["behavioral_pattern_tags"]}
    assert tags == {"no_pattern_detected"}
    assert "financial advice" in report["disclaimer"].lower()


def test_rule_violation_loss_detects_fomo_size_creep_and_stop_moved():
    report = rpc.build_review(load("single_trade_rule_violation_loss.json"), ["fixture"])
    assert report["overall_verdict"] == "COOL_DOWN"
    tags = {t["tag"] for t in report["behavioral_pattern_tags"]}
    assert {"fomo_entry", "size_creep", "stop_moved"}.issubset(tags)
    process_rules = {f["rule"]: f for f in report["process_adherence_findings"]}
    assert process_rules["setup_confirmation"]["severity"] == "critical"
    assert process_rules["market_regime_gate"]["severity"] == "critical"
    assert any(
        n["topic"] == "position_size" and n["severity"] == "critical"
        for n in report["risk_manager_notes"]
    )
    assert any("0.5R" in r["rule"] for r in report["next_session_operating_rules"])


def test_partial_close_stop_moved_detects_stop_pattern():
    report = rpc.build_review(load("partial_close_stop_moved.json"), ["fixture"])
    assert report["review_type"] == "partial_close"
    # Note (2026-05-24 PR-F Blocker 1 fix): execution_quality_assessment now contributes
    # to determine_verdict. An unplanned stop move surfaces as critical in both the
    # process_adherence (stop_change_rule) and execution_quality (stop phase) axes,
    # so critical_count reaches 2 and the verdict escalates to COOL_DOWN. This is
    # conservative-side correct — stop_moved without a pre-defined rule is materially
    # serious — so COOL_DOWN is included alongside RULE_VIOLATION / REVIEW_REQUIRED here.
    assert report["overall_verdict"] in {"RULE_VIOLATION", "REVIEW_REQUIRED", "COOL_DOWN"}
    tags = {t["tag"] for t in report["behavioral_pattern_tags"]}
    assert "stop_moved" in tags
    assert any(e["phase"] == "stop" for e in report["execution_quality_assessment"])


def test_monthly_aggregate_revenge_pattern_cool_down():
    report = rpc.build_review(load("monthly_aggregate_revenge_pattern.json"), ["fixture"])
    assert report["review_type"] == "monthly_aggregate"
    assert report["overall_verdict"] == "COOL_DOWN"
    tags = {t["tag"] for t in report["behavioral_pattern_tags"]}
    assert "revenge_trade" in tags
    assert any("review-only" in r["rule"].lower() for r in report["next_session_operating_rules"])


def test_incomplete_record_degrades_without_crashing():
    report = rpc.build_review(load("incomplete_record.json"), ["fixture"])
    assert report["overall_verdict"] in {"REVIEW_REQUIRED", "WARN"}
    assert report["scores"]["review_quality_score"] < 80
    assert any(f["status"] == "unclear" for f in report["process_adherence_findings"])
    assert report["human_decision_gate"]["default_action"] == "journal_only"


def test_premature_exit_is_not_verdict_ok():
    """Blocker 1 regression (2026-05-24 PR-F review):
    actual.premature_exit=true must escalate the verdict beyond OK
    (execution warnings now contribute to determine_verdict).
    """
    report = rpc.build_review(load("single_trade_premature_exit.json"), ["fixture"])
    assert report["overall_verdict"] != "OK"
    assert report["overall_verdict"] in {"REVIEW_REQUIRED", "WARN", "RULE_VIOLATION", "COOL_DOWN"}
    assert any(
        e["phase"] == "exit" and e["severity"] == "warning"
        for e in report["execution_quality_assessment"]
    )
    tags = {t["tag"] for t in report["behavioral_pattern_tags"]}
    assert "premature_exit" in tags


def test_missing_risk_data_does_not_tag_size_creep():
    """Blocker 2 regression (2026-05-24 PR-F review):
    size_creep must require explicit evidence that actual.risk_r > reference_r.
    A missing-risk-data position_size warning must NOT be tagged as size_creep;
    instead it should surface as unknown_size_discipline. The next-session rule
    must NOT claim "actual risk exceeded the plan" (which would contradict the
    missing-data state); it must ask the trader to record planned/actual risk
    next time.
    """
    report = rpc.build_review(load("risk_data_missing_no_size_creep.json"), ["fixture"])
    tags = {t["tag"] for t in report["behavioral_pattern_tags"]}
    assert "size_creep" not in tags
    assert "unknown_size_discipline" in tags
    assert any(
        n["topic"] == "position_size" and n["severity"] == "warning"
        for n in report["risk_manager_notes"]
    )
    # The Cap-risk-at-0.5R rule (which states "Actual risk exceeded the stated
    # risk plan") must NOT fire when risk discipline is unverifiable.
    rules = report["next_session_operating_rules"]
    assert all("0.5R" not in r["rule"] for r in rules), (
        "Cap-risk-at-0.5R rule must only fire for size_creep, not unknown_size_discipline"
    )
    assert all("exceeded" not in r["reason"].lower() for r in rules), (
        "next-session rule reason must not claim risk exceeded when data is missing"
    )
    # Instead, a rule asking the trader to record planned/actual risk must fire.
    assert any("record" in r["rule"].lower() and "risk" in r["rule"].lower() for r in rules), (
        "unknown_size_discipline must produce a record-planned/actual-risk rule"
    )


def clean_trade(line: str, field: str = "reflection") -> dict:
    """The clean loss fixture after a second loss in a row, with one line of its own."""
    record = load("single_trade_clean_loss.json")
    record["monthly"] = {"consecutive_losses": 2}
    if field == "thesis":
        record["planned"]["thesis"] = line
    else:
        record["journal"] = {"reflection": line, "emotions": []}
    return record


@pytest.mark.parametrize("field", ["reflection", "thesis"])
@pytest.mark.parametrize(
    "line",
    [
        "Purchased at the planned breakout price.",
        "The purchase filled at the trigger.",
        "Breakout chasers bought the open.",
        "JPMorgan Chase broke out of a three-week base.",
        "JP Morgan Chase held its 50-day average.",
        "After entry I placed the stop loss at 95 as planned.",
        "Exited after the stop loss was hit.",
        "Exited after my trailing stop loss was hit.",
        "Exited after the stop-loss was hit.",
        "After entry the loss was limited to 1R.",
        "After the entry the loss was limited to 1R.",
        "After the close the position showed a small loss.",
        "Sold after the loss of the 50-day average.",
        "Sold after the loss of support.",
        "Sold after a loss of one support level.",
        "Sold after the loss of about half the base.",
        "Exited after 1R stop loss was hit.",
        "Exited after the $95 stop loss was hit.",
        "Exited after 1R trailing stop loss was hit.",
        "Hereafter two losses end the session.",
        "Frozen orange juice broke out.",
    ],
)
def test_ordinary_trading_words_are_not_a_behavior_pattern(line, field):
    report = rpc.build_review(clean_trade(line, field), ["fixture"])
    assert [tag["tag"] for tag in report["behavioral_pattern_tags"]] == ["no_pattern_detected"]
    assert report["overall_verdict"] == "OK"


@pytest.mark.parametrize(
    "line,expected",
    [
        ("I chased it above the plan.", "fomo_entry"),
        ("Chasing a late breakout.", "fomo_entry"),
        ("This was a chase.", "fomo_entry"),
        ("Purchased late because I had to chase.", "fomo_entry"),
        ("I froze at the trigger.", "hesitation"),
    ],
)
def test_the_words_themselves_are_still_matched(line, expected):
    report = rpc.build_review(clean_trade(line), ["fixture"])
    assert [tag["tag"] for tag in report["behavioral_pattern_tags"]] == [expected]


@pytest.mark.parametrize(
    "line",
    [
        "Entered immediately after loss.",
        "Doubled the size after losses.",
        "Entered right after a loss.",
        "Entered after two losses.",
        "Entered after 3 consecutive losses.",
        "Entered after my last loss.",
        "Entered after my last big loss.",
        "Entered after taking a big loss.",
        "Entered after I took a loss.",
        "Re-entered after being stopped out for a loss.",
        "Re-entered after I got stopped out at a small loss.",
        "Entered after a 1.5R loss.",
        "Entered after a $500 loss.",
        "Entered after a loss of 2R.",
        "Entered after a loss of one R.",
        "Entered after a loss of about 1R.",
        "Entered after a loss of nearly two percent.",
        "Entered after a loss of five hundred dollars.",
        "Entered after a loss of half an R.",
        "Entered after 1R loss.",
        "Entered after 1.5R loss.",
        "Entered after -1R loss.",
        "Entered after one R loss.",
        "Entered after one-R loss.",
        "Entered after 2% loss.",
        "Entered after $500 loss.",
        "Entered after $1,500 loss.",
        "Entered after a $1,500 loss.",
        "Entered after taking 1R loss.",
        "Entered after yesterday's loss.",
        "Entered after yesterday\u2019s loss.",
        "Entered after previous losses.",
        "The stop loss was hit, and after that loss I doubled the size.",
    ],
)
def test_a_trade_after_a_loss_is_still_matched(line):
    report = rpc.build_review(clean_trade(line), ["fixture"])
    assert [tag["tag"] for tag in report["behavioral_pattern_tags"]] == ["revenge_trade"]
    assert report["overall_verdict"] == "COOL_DOWN"


def test_report_validates_against_schema():
    """Schema enum coverage regression (2026-05-24 PR-F review):
    every behavior_tag the runtime can emit must be in the schema's enum,
    including unknown_size_discipline. Validate one report per fixture so
    that adding a new tag without updating the schema fails this test.
    """
    try:
        import jsonschema  # type: ignore
    except ImportError:  # pragma: no cover - environment dependent
        import pytest

        pytest.skip("jsonschema not installed")
    schema_path = SCRIPT_DIR.parent / "assets" / "performance_coach_report.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    fixtures = [
        "single_trade_clean_loss.json",
        "single_trade_rule_violation_loss.json",
        "partial_close_stop_moved.json",
        "monthly_aggregate_revenge_pattern.json",
        "incomplete_record.json",
        "single_trade_premature_exit.json",
        "risk_data_missing_no_size_creep.json",
    ]
    for fixture in fixtures:
        report = rpc.build_review(load(fixture), [fixture])
        # schema_version is int per dataclass output; the asset schema uses 1.0
        # as illustrative — coerce to match the structural enum check below.
        jsonschema.Draft7Validator(schema).validate(report)


def test_cli_writes_json_and_markdown(tmp_path):
    fixture = FIXTURES / "single_trade_rule_violation_loss.json"
    rc = rpc.main(
        [
            "--input",
            str(fixture),
            "--output-dir",
            str(tmp_path),
            "--json-name",
            "report.json",
            "--markdown",
        ]
    )
    assert rc == 0
    report_json = tmp_path / "report.json"
    report_md = tmp_path / "report.md"
    assert report_json.exists()
    assert report_md.exists()
    data = json.loads(report_json.read_text(encoding="utf-8"))
    assert data["overall_verdict"] == "COOL_DOWN"
    assert "Human Decision Gate" in report_md.read_text(encoding="utf-8")


NUMERIC_FIELDS = [
    ("planned", "risk_r"),
    ("actual", "risk_r"),
    ("risk_plan", "max_risk_per_trade_r"),
    ("actual", "portfolio_heat_r"),
    ("risk_plan", "max_portfolio_heat_r"),
    ("monthly", "consecutive_losses"),
]


@pytest.mark.parametrize("section,key", NUMERIC_FIELDS)
@pytest.mark.parametrize(
    "value",
    [float("nan"), float("inf"), -float("inf"), -1, True, "bad", "1e999", "-1e-999", 10**400],
)
def test_invalid_numeric_evidence_rejected(section, key, value):
    record = load("single_trade_clean_loss.json")
    record.setdefault(section, {})[key] = value
    with pytest.raises(ValueError, match=rf"{section}\.{key}"):
        rpc.build_review(record, ["fixture"])


@pytest.mark.parametrize("value", [0.5, "2.5", "2.0000000000000001"])
def test_fractional_loss_count_rejected(value):
    record = load("single_trade_clean_loss.json")
    record["monthly"] = {"consecutive_losses": value}
    with pytest.raises(ValueError, match="monthly.consecutive_losses"):
        rpc.build_review(record, ["fixture"])


@pytest.mark.parametrize("value", [0, "0", "1.0"])
def test_valid_nonnegative_numeric_evidence(value):
    record = load("single_trade_clean_loss.json")
    for section, key in NUMERIC_FIELDS:
        record.setdefault(section, {})[key] = value
    report = rpc.build_review(record, ["fixture"])
    assert report["overall_verdict"] in {"OK", "REVIEW_REQUIRED"}
    assert report["risk_manager_notes"][0]["severity"] == "info"


def test_null_optional_maximum_keeps_planned_risk_fallback():
    record = load("single_trade_clean_loss.json")
    record["risk_plan"]["max_risk_per_trade_r"] = None
    assert rpc.build_review(record, ["fixture"])["overall_verdict"] == "OK"


def test_extreme_finite_risk_comparison_remains_warning():
    record = load("single_trade_clean_loss.json")
    record["actual"]["risk_r"] = 1.7e308
    record["risk_plan"]["max_risk_per_trade_r"] = 1.5e308
    report = rpc.build_review(record, ["fixture"])
    assert report["overall_verdict"] == "REVIEW_REQUIRED"
    assert report["risk_manager_notes"][0]["severity"] == "warning"


@pytest.mark.parametrize("suffix", ["json", "yaml"])
@pytest.mark.parametrize("multiple", [False, True])
@pytest.mark.parametrize("existing", [False, True])
def test_invalid_cli_input_leaves_outputs_untouched(tmp_path, capsys, suffix, multiple, existing):
    record = load("single_trade_clean_loss.json")
    record["risk_plan"]["max_risk_per_trade_r"] = "NaN"
    source = tmp_path / f"invalid.{suffix}"
    if suffix == "yaml":
        import yaml

        source.write_text(yaml.safe_dump(record), encoding="utf-8")
    else:
        source.write_text(json.dumps(record), encoding="utf-8")
    out = tmp_path / "output"
    if existing:
        out.mkdir()
        (out / "report.json").write_text("existing report", encoding="utf-8")
    args = [
        "--input",
        str(source),
        "--output-dir",
        str(out),
        "--json-name",
        "report.json",
        "--markdown",
    ]
    if multiple:
        args[0:0] = ["--input", str(FIXTURES / "single_trade_clean_loss.json")]
    assert rpc.main(args) == 2
    assert "risk_plan.max_risk_per_trade_r" in capsys.readouterr().err
    if existing:
        assert list(out.iterdir()) == [out / "report.json"]
        assert (out / "report.json").read_text() == "existing report"
    else:
        assert not out.exists()


def test_exact_125_percent_risk_is_warning_not_critical():
    record = load("single_trade_clean_loss.json")
    record["actual"]["risk_r"] = 0.75
    record["risk_plan"]["max_risk_per_trade_r"] = 0.6
    report = rpc.build_review(record, ["fixture"])
    assert report["risk_manager_notes"][0]["severity"] == "warning"


@pytest.mark.parametrize(
    "data",
    [
        {"planned": []},
        {"postmortem": {"root_cause": "invalid"}},
        {"actual": {"risk_r": "1e-500"}},
        {"actual": {"stop_moved": "maybe"}},
        {"actual": {"hesitated": [1]}},
        {"review_type": "daily"},
        {"outcome": "invalid"},
        {"review_id": "folder/name"},
    ],
)
def test_invalid_record_stops_before_output(tmp_path, data):
    source = tmp_path / "in.json"
    source.write_text(json.dumps(data))
    out = tmp_path / "out"
    assert rpc.main(["--input", str(source), "--output-dir", str(out)]) == 2
    assert not out.exists()


def test_planned_false_string_matches_boolean():
    record = load("single_trade_clean_loss.json")
    record["planned"]["setup_confirmed"] = "false"
    result = rpc.evaluate_process_adherence(record)
    record["planned"]["setup_confirmed"] = False
    assert result == rpc.evaluate_process_adherence(record)


@pytest.mark.parametrize(
    "extra",
    [
        ["--json-name", "report"],
        ["--json-name", "nested/report.json"],
        ["--json-name", "input.json"],
        ["--input", "input.json"],
    ],
)
def test_cli_rejects_ambiguous_output_and_multi_input(tmp_path, monkeypatch, extra):
    monkeypatch.chdir(tmp_path)
    source = Path("input.json")
    source.write_text("{}")
    assert rpc.main(["--input", "input.json", "--output-dir", ".", "--markdown", *extra]) == 2
    assert source.read_text() == "{}"
    assert list(tmp_path.iterdir()) == [tmp_path / source]


@pytest.mark.parametrize("suffix", ["yaml", "json"])
def test_malformed_input(tmp_path, suffix):
    path = tmp_path / f"in.{suffix}"
    path.write_text("[")
    assert rpc.main(["--input", str(path), "--output-dir", str(tmp_path / "out")]) == 2
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize(
    ("actual", "severity"), [(1, "info"), (1.25, "warning"), (1.26, "critical")]
)
def test_risk_boundary_uses_explicit_limit(actual, severity):
    record = {
        "planned": {"risk_r": 2},
        "actual": {"risk_r": actual},
        "risk_plan": {"max_risk_per_trade_r": 1},
    }
    assert rpc.evaluate_risk_discipline(record)[0].severity == severity


@pytest.mark.parametrize(
    ("heat", "losses", "expected"),
    [
        (9, 2, {}),
        (10, 3, {"portfolio_heat": "warning", "drawdown": "warning"}),
        (10.01, 4, {"portfolio_heat": "critical", "drawdown": "critical"}),
    ],
)
def test_heat_and_loss_boundaries(heat, losses, expected):
    record = {
        "risk_plan": {"max_portfolio_heat_r": 10},
        "actual": {"portfolio_heat_r": heat},
        "monthly": {"consecutive_losses": losses},
    }
    assert {
        n.topic: n.severity
        for n in rpc.evaluate_risk_discipline(record)
        if n.topic != "position_size"
    } == expected


def edited(section: str, **changes) -> dict:
    record = load("single_trade_clean_loss.json")
    target = record.setdefault(section, {})
    for key, value in changes.items():
        if value is None:
            target.pop(key, None)
        else:
            target[key] = value
    return record


@pytest.mark.parametrize(
    "changes, rule",
    [
        ({"setup_confirmed": None}, "setup_confirmation"),
        ({"market_regime": "restrictve"}, "market_regime_gate"),
        ({"market_regime": "unknown"}, "market_regime_gate"),
        ({"market_regime": None}, "market_regime_gate"),
    ],
)
def test_missing_process_evidence_is_unclear_not_ok(changes, rule):
    record = edited("planned", **changes)
    record["actual"].pop("traded_against_regime")
    report = rpc.build_review(record, ["fixture"])
    finding = next(f for f in report["process_adherence_findings"] if f["rule"] == rule)
    assert (finding["status"], finding["severity"]) == ("unclear", "warning")
    assert report["overall_verdict"] == "REVIEW_REQUIRED"
    assert "restrictve" not in json.dumps(report)


def test_explicit_regime_answer_covers_a_missing_regime_but_not_a_typo():
    assert rpc.build_review(edited("planned", market_regime=None), ["f"])["overall_verdict"] == "OK"
    report = rpc.build_review(edited("planned", market_regime="restrictve"), ["f"])
    assert report["overall_verdict"] == "REVIEW_REQUIRED"


@pytest.mark.parametrize("regime", ["Cash Priority", "cash-priority", " RESTRICTIVE "])
def test_regime_spelling_variants_still_block(regime):
    report = rpc.build_review(edited("planned", market_regime=regime), ["f"])
    assert report["overall_verdict"] == "RULE_VIOLATION"


def test_missing_evidence_is_not_rule_drift():
    report = rpc.build_review({"trade_id": "bare"}, ["f"])
    unclear = [f for f in report["process_adherence_findings"] if f["status"] == "unclear"]
    assert len(unclear) == 4
    assert "rule_drift" not in {t["tag"] for t in report["behavioral_pattern_tags"]}


@pytest.mark.parametrize(
    "section, key", [("actual", "portfolio_heat_r"), ("risk_plan", "max_portfolio_heat_r")]
)
def test_one_sided_portfolio_heat_is_reported(section, key):
    report = rpc.build_review(edited(section, **{key: None}), ["f"])
    note = next(n for n in report["risk_manager_notes"] if n["topic"] == "portfolio_heat")
    assert note["severity"] == "warning" and "unclear" in note["finding"]
    assert report["overall_verdict"] == "REVIEW_REQUIRED"


@pytest.mark.parametrize(
    "loss, limit, severity",
    [
        (None, 3, "warning"),
        (2, None, "warning"),
        (2.7, 3, None),
        (2.8, 3, "warning"),
        (3, 3, "critical"),
        (0, 0, None),
        (0, 3, None),
    ],
)
def test_weekly_loss_limit_is_evaluated(loss, limit, severity):
    record = edited("risk_plan", max_weekly_loss_r=limit)
    record["actual"]["weekly_loss_r"] = loss
    notes = [n for n in rpc.evaluate_risk_discipline(record) if n.topic == "loss_limit"]
    assert [n.severity for n in notes] == ([severity] if severity else [])


@pytest.mark.parametrize(
    "count, verdict", [(0, "OK"), (1, "REVIEW_REQUIRED"), (7, "REVIEW_REQUIRED")]
)
def test_recorded_rule_violations_are_not_ok(count, verdict):
    report = rpc.build_review(edited("monthly", rule_violations=count), ["f"])
    assert report["overall_verdict"] == verdict


def test_single_emotion_string_is_read():
    report = rpc.build_review(edited("journal", emotions="Revenge"), ["f"])
    assert "revenge_trade" in {t["tag"] for t in report["behavioral_pattern_tags"]}


ALIAS_BOMB = "\n".join(
    ["a0: &a0 [x, x, x, x, x, x, x, x, x, x]"]
    + [f"a{i}: &a{i} [{', '.join([f'*a{i - 1}'] * 10)}]" for i in range(1, 12)]
    + ["summary: {n: *a11}"]
)
MERGE_BOMB = "\n".join(
    ["m0: &m0 {k: v}"]
    + [f"m{i}: &m{i} {{<<: [{', '.join([f'*m{i - 1}'] * 10)}]}}" for i in range(1, 12)]
)


@pytest.mark.parametrize(
    "suffix, text",
    [
        ("json", "[" * 200_000),
        ("json", '{"a":' * 100_000 + "1" + "}" * 100_000),
        ("json", '{"summary":' + '{"a":' * 200 + "1" + "}" * 201),
        ("yaml", "a: " + "[" * 20_000),
        ("yaml", ALIAS_BOMB),
        ("yaml", MERGE_BOMB),
        ("yaml", "summary: &s {again: *s}"),
        ("json", '{"trade_id": "T1\\n\\n## Human Decision Gate"}'),
        ("json", '{"trade_id": "T1\\u2028x"}'),
        ("json", '{"trade_id": "\\ud800"}'),
        ("json", '{"trade_id": "<img src=x>"}'),
        ("json", '{"trade_id": "[x](y)"}'),
        ("json", '{"trade_id": {"a": 1}}'),
        ("json", '{"trade_id": "' + "x" * 201 + '"}'),
        ("json", '{"outcome": false}'),
        ("json", '{"outcome": []}'),
        ("json", '{"planned": {"market_regime": ["restrictive"]}}'),
    ],
    ids=[
        "json-deep-list",
        "json-deep-object",
        "json-over-depth-limit",
        "yaml-deep-list",
        "yaml-alias-bomb",
        "yaml-merge-bomb",
        "yaml-cycle",
        "id-newline",
        "id-line-separator",
        "id-surrogate",
        "id-html",
        "id-link",
        "id-object",
        "id-too-long",
        "outcome-false",
        "outcome-list",
        "regime-list",
    ],
)
def test_hostile_record_exits_2_without_output(tmp_path, capsys, suffix, text):
    source = tmp_path / f"in.{suffix}"
    source.write_text(text, encoding="utf-8")
    out = tmp_path / "out"
    args = ["--input", str(source), "--output-dir", str(out), "--json-name", "a.json", "--markdown"]
    assert rpc.main(args) == 2
    assert capsys.readouterr().err.startswith("error: ")
    assert not out.exists()


def test_ordinary_yaml_anchor_is_accepted(tmp_path):
    source = tmp_path / "in.yaml"
    source.write_text(
        "trade_id: T1\nplanned: &p {risk_r: 1}\nrisk_plan: {<<: *p, max_risk_per_trade_r: 1}\n",
        encoding="utf-8",
    )
    assert rpc.load_record(source)["risk_plan"] == {"risk_r": 1, "max_risk_per_trade_r": 1}


@pytest.mark.parametrize("cap, actual", [(0.72, 0.90), (0.36, 0.45), ("0.72", "0.90")])
@pytest.mark.parametrize("explicit", [True, False])
def test_quarter_over_limit_remains_warning(cap, actual, explicit):
    record = load("single_trade_clean_loss.json")
    record["actual"]["risk_r"] = actual
    if explicit:
        record["risk_plan"]["max_risk_per_trade_r"] = cap
    else:
        del record["risk_plan"]["max_risk_per_trade_r"]
        record["planned"]["risk_r"] = cap
    report = rpc.build_review(record, ["fixture"])
    assert report["risk_manager_notes"][0]["severity"] == "warning"
    assert report["overall_verdict"] == "REVIEW_REQUIRED"


@pytest.mark.parametrize(
    "actual, expected", [(0.8999999999999999, "warning"), (0.9000000000000001, "critical")]
)
def test_quarter_over_limit_adjacent_values(actual, expected):
    record = {"actual": {"risk_r": actual}, "planned": {"risk_r": 0.72}}
    assert rpc.evaluate_risk_discipline(record)[0].severity == expected


def test_exact_ninety_percent_heat_is_not_near_limit():
    record = {"actual": {"portfolio_heat_r": 0.0333}, "risk_plan": {"max_portfolio_heat_r": 0.037}}
    assert all(note.topic != "portfolio_heat" for note in rpc.evaluate_risk_discipline(record))


def verdict(record: dict) -> str:
    return rpc.build_review(record, ["f"])["overall_verdict"]


@pytest.mark.parametrize("cause", ["rule_violation", "execution", "risk_sizing"])
def test_recorded_root_cause_reaches_the_verdict(cause):
    report = rpc.build_review(edited("postmortem", root_cause=cause), ["f"])
    expected = "RULE_VIOLATION" if cause == "rule_violation" else "REVIEW_REQUIRED"
    assert report["overall_verdict"] == expected
    rules = report["next_session_operating_rules"]
    assert rules and all("did not show a rule violation" not in r["reason"] for r in rules)
    assert all("unchanged" not in r["rule"] for r in rules)


@pytest.mark.parametrize("cause", ["randomness", "market_environment", "thesis_quality", None])
def test_other_root_causes_do_not_imply_a_process_problem(cause):
    assert verdict(edited("postmortem", root_cause=cause)) == "OK"


@pytest.mark.parametrize(
    "line",
    [
        "Revenge trade.",
        "Pure FOMO.",
        "I hesitated.",
        "This was easy money.",
        "I got scared.",
        "I didn\u2019t want to miss it.",
        "I did not want to miss it.",
        "I could not hold it.",
        "It cannot lose.",
    ],
)
def test_behavior_tag_reaches_the_verdict(line):
    report = rpc.build_review(edited("journal", reflection=line), ["f"])
    assert report["behavioral_pattern_tags"][0]["tag"] != "no_pattern_detected"
    assert report["overall_verdict"] == "REVIEW_REQUIRED"
    assert all(
        "did not show a rule violation" not in r["reason"]
        for r in report["next_session_operating_rules"]
    )


@pytest.mark.parametrize(
    "flag, rule",
    [("stop_moved", "stop_change_rule"), ("entry_before_confirmation", "setup_confirmation")],
)
def test_missing_action_flag_is_unclear(flag, rule):
    record = edited("actual", **{flag: None})
    record["actual"][flag + "x"] = True  # a misspelled flag must not look clean
    report = rpc.build_review(record, ["f"])
    finding = next(f for f in report["process_adherence_findings"] if f["rule"] == rule)
    assert (finding["status"], finding["severity"]) == ("unclear", "warning")
    assert report["overall_verdict"] == "REVIEW_REQUIRED"


def test_missing_entry_flag_is_not_reported_as_no_issue():
    entry = rpc.evaluate_execution_quality({})[0]
    assert (entry.phase, entry.severity) == ("entry", "warning")
    assert "unclear" in entry.finding


@pytest.mark.parametrize("key", ["consecutive_losses", "rule_violations"])
def test_monthly_review_needs_its_counts(key):
    record = edited("monthly", consecutive_losses=0, rule_violations=0)
    record["review_type"] = "monthly_aggregate"
    assert verdict(record) == "OK"
    del record["monthly"][key]
    assert verdict(record) == "REVIEW_REQUIRED"
    del record["monthly"]
    assert verdict(record) == "REVIEW_REQUIRED"


PRICE_FIELDS = [
    ("planned", "entry"),
    ("planned", "stop"),
    ("planned", "target"),
    ("actual", "entry"),
    ("actual", "exit"),
    ("actual", "partial_exit"),
]


@pytest.mark.parametrize("section, key", PRICE_FIELDS)
@pytest.mark.parametrize("value", ["garbage", -1, float("nan"), float("inf"), True, [1], "1_0"])
def test_invalid_price_rejected(section, key, value):
    with pytest.raises(ValueError, match=rf"{section}\.{key}"):
        rpc.build_review(edited(section, **{key: value}), ["f"])


def test_zero_price_is_only_valid_for_an_exit():
    with pytest.raises(ValueError, match="planned.entry"):
        rpc.build_review(edited("planned", entry=0), ["f"])
    rpc.build_review(edited("actual", exit=0), ["f"])


@pytest.mark.parametrize(
    "planned, actual, outcome, expected",
    [
        ({}, {"exit": 95}, "loss", "OK"),
        ({}, {"exit": 93.75}, "loss", "OK"),  # exactly 25% of the planned distance
        ({}, {"exit": 93.74}, "loss", "REVIEW_REQUIRED"),
        ({}, {"exit": 40}, "loss", "REVIEW_REQUIRED"),
        ({"stop": 100}, {}, "loss", "REVIEW_REQUIRED"),
        ({"target": 90}, {}, "loss", "REVIEW_REQUIRED"),
        ({"stop": 105, "target": 90}, {"entry": 100, "exit": 105}, "loss", "OK"),
        ({"stop": 105, "target": 90}, {"entry": 100, "exit": 107}, "loss", "REVIEW_REQUIRED"),
        ({}, {"exit": 95}, "win", "REVIEW_REQUIRED"),
        ({}, {"exit": 110}, "loss", "REVIEW_REQUIRED"),
        ({}, {"exit": 110}, "win", "OK"),
        ({"stop": 105, "target": 90}, {"entry": 100, "exit": 92}, "win", "OK"),
        ({"stop": None}, {"exit": 40}, "loss", "OK"),
    ],
)
def test_contradictory_prices_warn_but_gaps_are_accepted(planned, actual, outcome, expected):
    record = edited("planned", **planned)
    record["actual"].update(actual)
    record["outcome"] = outcome
    assert verdict(record) == expected


@pytest.mark.parametrize(
    "planned, cap, actual, severity",
    [(1, 3, 1, "info"), (1, 3, 2, "warning"), (1, 3, 4, "critical"), (2, 1, 1, "info")],
)
def test_risk_above_the_plan_but_under_the_cap_is_a_warning(planned, cap, actual, severity):
    record = edited("planned", risk_r=planned)
    record["risk_plan"]["max_risk_per_trade_r"] = cap
    record["actual"]["risk_r"] = actual
    report = rpc.build_review(record, ["f"])
    assert report["risk_manager_notes"][0]["severity"] == severity
    tags = {t["tag"] for t in report["behavioral_pattern_tags"]}
    assert ("size_creep" in tags) == (severity != "info")


def test_exact_ninety_percent_weekly_loss_is_not_near_limit():
    record = {"actual": {"weekly_loss_r": 0.0333}, "risk_plan": {"max_weekly_loss_r": 0.037}}
    assert all(note.topic != "loss_limit" for note in rpc.evaluate_risk_discipline(record))


@pytest.mark.parametrize(
    "suffix, text",
    [
        ("yaml", "extra: !!bool secret-text"),
        ("yaml", 'extra: !!int ""'),
        ("yaml", "extra: !!int secret-text"),
        ("yaml", "extra: !!float secret-text"),
        ("yaml", "extra: !!timestamp secret-text"),
        ("yaml", "extra: !secret-text x"),
        ("yaml", "extra: 2026-99-99"),
        ("yaml", "? [secret-text]\n: 1"),
        ("yaml", "actual: {risk_r: 9, risk_r: 1}"),
        ("yaml", "actual: {risk_r: 9}\nactual: {risk_r: 1}"),
        ("yaml", "actual: {risk_r: 1:30}"),
        ("json", '{"actual": {"risk_r": 9, "risk_r": 1}}'),
        ("json", '{"actual": {"risk_r": 9}, "actual": {"risk_r": 1}}'),
    ],
)
def test_malformed_values_and_duplicate_keys_exit_2_without_echo(tmp_path, capsys, suffix, text):
    source = tmp_path / f"in.{suffix}"
    source.write_text(text, encoding="utf-8")
    out = tmp_path / "out"
    assert rpc.main(["--input", str(source), "--output-dir", str(out)]) == 2
    err = capsys.readouterr().err
    assert err.startswith("error: ") and "secret-text" not in err
    assert not out.exists()


def test_yaml_merge_may_override_a_key(tmp_path):
    source = tmp_path / "in.yaml"
    source.write_text("planned: &p {risk_r: 1}\nactual: {<<: *p, risk_r: 2}\n", encoding="utf-8")
    assert rpc.load_record(source)["actual"] == {"risk_r": 2}


def test_oversized_file_is_rejected_before_parsing(tmp_path, monkeypatch):
    source = tmp_path / "in.json"
    source.write_text("{}" + " " * 100, encoding="utf-8")
    monkeypatch.setattr(rpc, "MAX_TEXT", 50)
    with pytest.raises(ValueError, match="too large"):
        rpc.load_record(source)


def test_unwritable_target_leaves_no_partial_pair(tmp_path, monkeypatch):
    out = tmp_path / "out"
    out.mkdir()
    (out / "a.md").write_text("old", encoding="utf-8")
    (out / "a.md").chmod(0o444)
    monkeypatch.setattr(rpc.os, "access", lambda path, mode: Path(path).name != "a.md")
    args = ["--input", str(FIXTURES / "single_trade_clean_loss.json"), "--output-dir", str(out)]
    assert rpc.main([*args, "--json-name", "a.json", "--markdown"]) == 2
    assert [p.name for p in out.iterdir()] == ["a.md"]
    assert (out / "a.md").read_text(encoding="utf-8") == "old"


def test_failed_write_keeps_existing_reports(tmp_path, monkeypatch):
    for name in ("a.json", "a.md"):
        (tmp_path / name).write_text("old", encoding="utf-8")

    opened = []

    def fail_on_second(path, *args, **kwargs):
        opened.append(path)
        if len(opened) == 2:
            raise OSError("disk full")
        return open(path, *args, **kwargs)

    monkeypatch.setattr(rpc, "open", fail_on_second, raising=False)
    fixture = str(FIXTURES / "single_trade_clean_loss.json")
    args = ["--input", fixture, "--output-dir", str(tmp_path), "--json-name", "a.json"]
    assert rpc.main([*args, "--markdown"]) == 2
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.json", "a.md"]
    assert {p.read_text(encoding="utf-8") for p in tmp_path.iterdir()} == {"old"}


def test_id_cannot_format_the_markdown_heading():
    record = load("single_trade_clean_loss.json")
    record["trade_id"] = "**T1** https://example.com"
    heading = rpc.render_markdown(rpc.build_review(record, ["f"])).splitlines()[0]
    assert heading == "# Trade Performance Coach Report: `**T1** https://example.com`"


def test_non_ascii_id_works_with_ascii_stdout(tmp_path):
    record = load("single_trade_clean_loss.json")
    record["trade_id"] = "\u53d6\u5f15"
    source = tmp_path / "in.json"
    source.write_text(json.dumps(record), encoding="utf-8")
    script = SCRIPT_DIR / "review_trade_performance.py"
    result = subprocess.run(
        [sys.executable, str(script), "--input", str(source), "--output-dir", str(tmp_path / "o")],
        env={**os.environ, "PYTHONIOENCODING": "ascii"},
        capture_output=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert len(list((tmp_path / "o").iterdir())) == 1


@pytest.mark.parametrize("gap", ["\n", "\r\n", "  ", "\u00a0", "\n    "])
@pytest.mark.parametrize(
    "phrase",
    [
        "make it back",
        "win it back",
        "didn't want to miss",
        "miss the move",
        "moving fast",
        "got scared",
        "took it off early",
        "couldn't hold",
        "easy money",
        "can't lose",
        "sure thing",
        "increased size after win",
        "missed my entry",
    ],
)
def test_wrapped_phrase_is_still_matched(phrase, gap):
    assert verdict(edited("journal", reflection=phrase.replace(" ", gap))) == "REVIEW_REQUIRED"


def test_wrapped_phrase_in_nested_text_is_matched():
    assert verdict(edited("summary", notes=["to make it\nback"])) == "REVIEW_REQUIRED"


def test_blank_or_unknown_text_does_not_raise_review_quality():
    record = load("single_trade_clean_loss.json")
    record["postmortem"] = {"root_cause": "unknown"}
    record["journal"] = {"reflection": " "}
    empty = rpc.review_quality_score(record)
    del record["postmortem"], record["journal"]
    assert empty == rpc.review_quality_score(record) < 100


def test_partial_exit_beyond_the_stop_is_a_warning():
    record = edited("actual", exit=None, partial_exit=50)
    record["review_type"] = "partial_close"
    assert verdict(record) == "REVIEW_REQUIRED"
    record["actual"]["partial_exit"] = 95
    assert verdict(record) == "OK"


@pytest.mark.parametrize(
    "text",
    [
        "actual: {stop_moved: true, !!value stop_moved: false}",
        "actual: {stop_moved: true, ? !!str {=: stop_moved} : false}",
    ],
)
def test_retagged_duplicate_key_is_rejected(tmp_path, text):
    source = tmp_path / "in.yaml"
    source.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError):
        rpc.load_record(source)


def test_yaml_nodes_are_counted_while_reading(tmp_path, monkeypatch):
    import yaml

    monkeypatch.setattr(rpc, "MAX_NODES", 100)
    composed = []
    original = yaml.SafeLoader.compose_node
    monkeypatch.setattr(
        yaml.SafeLoader,
        "compose_node",
        lambda self, *args: composed.append(1) or original(self, *args),
    )
    source = tmp_path / "in.yaml"
    source.write_text("a: [" + "x," * 5000 + "]", encoding="utf-8")
    with pytest.raises(ValueError, match="too large"):
        rpc.load_record(source)
    assert len(composed) <= 101


@pytest.mark.skipif(not Path("/dev/zero").exists(), reason="needs /dev/zero")
def test_endless_input_is_bounded():
    with pytest.raises(ValueError, match="too large"):
        rpc.load_record(Path("/dev/zero"))


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_replacing_a_report_keeps_its_permissions(tmp_path):
    target = tmp_path / "a.json"
    target.write_text("old", encoding="utf-8")
    target.chmod(0o600)
    fixture = str(FIXTURES / "single_trade_clean_loss.json")
    args = ["--input", fixture, "--output-dir", str(tmp_path), "--json-name", "a.json"]
    assert rpc.main(args) == 0
    assert target.stat().st_mode & 0o777 == 0o600
    assert json.loads(target.read_text(encoding="utf-8"))["overall_verdict"] == "OK"


@pytest.mark.parametrize(
    "line",
    [
        "Bought JPMorgan chasing the breakout above plan.",
        "Bought JP Morgan, then chased it.",
        "I bought JPMorgan chased above plan.",
        "JPMorgan Chase broke out and I chased it.",
    ],
)
def test_chasing_a_morgan_stock_is_still_matched(line):
    report = rpc.build_review(edited("journal", reflection=line), ["f"])
    assert [t["tag"] for t in report["behavioral_pattern_tags"]] == ["fomo_entry"]
    assert report["overall_verdict"] == "REVIEW_REQUIRED"


@pytest.mark.parametrize(
    "planned, maximum, actual, cap",
    [
        (0.25, 0.25, 0.4, "0.25R"),
        (0.25, 1, 0.4, "0.25R"),
        (1, 0.25, 0.4, "0.25R"),
        (0.25, None, 0.4, "0.25R"),
        (None, "0.1234567", 0.4, "0.1234567R"),
        (0, 0, 0.4, "0R"),
        (0.5, 0.5, 0.6, "0.5R"),
        (1, 1, 1.8, "0.5R"),
    ],
)
def test_proposed_cap_never_exceeds_the_traders_own_limit(planned, maximum, actual, cap):
    record = edited("planned", risk_r=planned)
    record["risk_plan"]["max_risk_per_trade_r"] = maximum
    record["actual"]["risk_r"] = actual
    rules = [r["rule"] for r in rpc.build_review(record, ["f"])["next_session_operating_rules"]]
    assert [r for r in rules if r.startswith("Cap risk at ")] == [
        f"Cap risk at {cap} for the next two trades unless the trader explicitly modifies "
        "the risk plan in the journal."
    ]


@pytest.mark.parametrize("limit", [0, 9, 18, 36, 72, 100, 125, 300])
def test_risk_limits_against_integer_hundredths(limit):
    """Independent integer comparisons cover equality and crossing in 0.01R steps."""
    for actual in range(402):
        record = {
            "risk_plan": {
                "max_risk_per_trade_r": limit / 100,
                "max_portfolio_heat_r": limit / 100,
                "max_weekly_loss_r": limit / 100,
            },
            "actual": {
                "risk_r": actual / 100,
                "portfolio_heat_r": actual / 100,
                "weekly_loss_r": actual / 100,
            },
        }
        notes = {n.topic: n.severity for n in rpc.evaluate_risk_discipline(record)}
        near = "warning" if 10 * actual > 9 * limit else None
        assert notes["position_size"] == (
            "critical" if 4 * actual > 5 * limit else "warning" if actual > limit else "info"
        ), actual
        assert notes.get("portfolio_heat") == ("critical" if actual > limit else near), actual
        assert notes.get("loss_limit") == ("critical" if actual and actual >= limit else near), (
            actual
        )
