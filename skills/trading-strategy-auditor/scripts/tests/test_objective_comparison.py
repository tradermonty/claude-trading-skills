"""Optional multi-objective comparison. Fixtures are invented; nothing is read back.

One scenario clears only the return hurdle, one stays inside only the drawdown
limit, one clears both and one omits a metric. Equality, a strict cut, a unit
clash, a missing stress run, a date clash and a goal declared after the results
each block a prospective pass. The table never changes the disposition.
"""

import copy

import auditor_objectives as obj
import auditor_render as render
import fixture_builder as fb
import pytest

PERIOD = {"start": "2024-01-02", "end": "2024-12-31"}
AS_OF = "2025-01-15"
CONDITIONS = {
    "period": PERIOD,
    "capital": 100000,
    "calendar": "weekdays",
    "cost_model": "net-1bps-2bps",
}

OBJECTIVES = [
    {"id": "return", "direction": "at_least", "threshold": 0.10, "unit": "ratio"},
    {
        "id": "drawdown",
        "direction": "at_most",
        "threshold": 0.20,
        "unit": "ratio",
        "positive_loss": True,
    },
]


def _scenario(name, ret=None, drawdown=None, **over):
    metrics = {}
    if ret is not None:
        metrics["return"] = ret
    if drawdown is not None:
        metrics["drawdown"] = drawdown
    row = {
        "id": name,
        "run": name + "-run",
        "period": dict(PERIOD),
        "as_of": AS_OF,
        "capital": CONDITIONS["capital"],
        "calendar": CONDITIONS["calendar"],
        "cost_model": CONDITIONS["cost_model"],
        "units": {"return": "ratio", "drawdown": "ratio"},
        "metrics": metrics,
    }
    row.update(over)
    return row


def _declaration(**over):
    declared = {
        "declared_before_results": True,
        "objectives": copy.deepcopy(OBJECTIVES),
        "conditions": copy.deepcopy(CONDITIONS),
        "scenarios": [],
    }
    declared.update(over)
    return declared


def _compare(scenarios, **over):
    declared = _declaration(scenarios=scenarios, **over)
    return obj.compare_objectives(declared, declared["scenarios"])


def _verdicts(report):
    return {row["scenario"]: row["verdict"] for row in report["rows"]}


def _margins(report, scenario, objective):
    row = next(item for item in report["rows"] if item["scenario"] == scenario)
    found = next(item for item in row["objectives"] if item["id"] == objective)
    return found["margin"]


def test_only_the_scenario_meeting_both_counts():
    report = _compare(
        [
            _scenario("return-only", ret=0.12, drawdown=0.30),
            _scenario("drawdown-only", ret=0.04, drawdown=0.10),
            _scenario("both", ret=0.11, drawdown=0.15),
            _scenario("missing", ret=0.20),
        ]
    )
    assert _verdicts(report) == {
        "return-only": "unmet",
        "drawdown-only": "unmet",
        "both": "met",
        "missing": "indeterminate",
    }
    assert report["meeting_all"] == 1
    assert _margins(report, "return-only", "return") == pytest.approx(0.02)
    assert _margins(report, "return-only", "drawdown") == pytest.approx(-0.10)
    assert _margins(report, "drawdown-only", "drawdown") == pytest.approx(0.10)
    missing = next(row for row in report["rows"] if row["scenario"] == "missing")
    assert "drawdown" in missing["unknown"]
    assert missing["objectives"][1]["met"] is None


def test_equality_passes_and_a_stricter_cut_does_not():
    equal = _compare([_scenario("edge", ret=0.10, drawdown=0.20)])
    assert equal["rows"][0]["verdict"] == "met"
    assert _margins(equal, "edge", "return") == 0
    assert _margins(equal, "edge", "drawdown") == 0

    strict = [
        {"id": "return", "direction": "above", "threshold": 0.10, "unit": "ratio"},
        {
            "id": "drawdown",
            "direction": "below",
            "threshold": 0.20,
            "unit": "ratio",
            "positive_loss": True,
        },
    ]
    missed = _compare([_scenario("edge", ret=0.10, drawdown=0.20)], objectives=strict)
    assert missed["rows"][0]["verdict"] == "unmet"
    assert [item["met"] for item in missed["rows"][0]["objectives"]] == [False, False]


def test_a_unit_mismatch_blocks_even_when_the_number_would_pass():
    clash = _scenario(
        "both", ret=0.20, drawdown=0.05, units={"return": "percent", "drawdown": "ratio"}
    )
    report = _compare([clash])
    row = report["rows"][0]
    assert row["verdict"] == "indeterminate"
    assert "return:unit" in row["unknown"]
    assert row["objectives"][0]["met"] is None
    assert row["objectives"][0]["margin"] == pytest.approx(0.10)
    assert row["objectives"][0]["value"] == 0.20


def test_a_missing_stress_run_and_a_date_clash_stay_visible():
    stressed = _scenario(
        "mild",
        ret=0.12,
        drawdown=0.10,
        stress=[{"id": "crisis", "run": "mild-crisis", "met": False}],
    )
    undated = _scenario("shifted", ret=0.12, drawdown=0.10, as_of="2024-06-01")
    report = _compare(
        [stressed, undated],
        stress_levels=["mild", "shifted", "severe"],
    )
    assert report["rows"][0]["verdict"] == "unmet"
    assert report["rows"][0]["survives_required_stress"] is False
    assert report["rows"][0]["unknown"] == []
    assert report["rows"][1]["verdict"] == "indeterminate"
    assert "period:as_of" in report["rows"][1]["unknown"]
    assert report["first_failure"] == {"level": "mild", "reason": "unmet", "preceding": []}


def test_a_gap_before_the_first_failure_is_not_skipped():
    report = _compare(
        [
            _scenario("severe", ret=0.04, drawdown=0.40),
        ],
        stress_levels=["mild", "severe"],
    )
    assert report["first_failure"]["level"] == "mild"
    assert report["first_failure"]["reason"] == "missing"
    assert report["rows"][0]["verdict"] == "unmet"


def test_a_goal_declared_after_the_results_cannot_pass():
    late = _compare([_scenario("both", ret=0.20, drawdown=0.05)], declared_before_results=False)
    assert late["declared_before_results"] is False
    assert late["exploratory"] is True
    assert late["rows"][0]["verdict"] == "indeterminate"
    assert late["meeting_all"] == 0
    assert late["rows"][0]["objectives"][0]["met"] is None
    assert _margins(late, "both", "return") == pytest.approx(0.10)


def test_a_known_miss_wins_and_the_other_gap_is_still_listed():
    row = _scenario("partial", ret=0.01, units={"return": "percent"})
    report = _compare([row])
    found = report["rows"][0]
    assert found["verdict"] == "unmet"
    assert found["unknown"].count("drawdown") == 1
    assert "return:unit" in found["unknown"]
    assert "drawdown:unit" not in found["unknown"]


def test_incompatible_conditions_are_not_compared():
    other = _scenario("other-book", ret=0.30, drawdown=0.01, capital=1)
    report = _compare([other])
    assert report["rows"][0]["verdict"] == "indeterminate"
    assert "capital" in report["rows"][0]["unknown"]
    assert report["meeting_all"] == 0


def test_a_rejected_case_is_kept_and_does_not_pass():
    rejected = _scenario("rejected", ret=0.30, drawdown=0.01, rejected=True, incomplete=True)
    report = _compare([rejected])
    assert report["rows"][0]["rejected"] is True
    assert report["rows"][0]["incomplete"] is True
    assert report["rows"][0]["verdict"] == "indeterminate"
    assert report["meeting_all"] == 0
    assert "rejected" in report["rows"][0]["unknown"]
    assert "incomplete" in report["rows"][0]["unknown"]

    missed = _scenario("rejected-miss", ret=0.01, drawdown=0.01, rejected=True)
    missed_report = _compare([missed])
    assert missed_report["rows"][0]["verdict"] == "unmet"
    assert "rejected" in missed_report["rows"][0]["unknown"]


def test_a_malformed_declaration_does_not_raise():
    report = obj.compare_objectives(
        {"declared_before_results": "yes", "objectives": ["return", {"id": "x"}]},
        [{"id": "s", "metrics": {"return": 1}}],
    )
    assert report["meeting_all"] == 0
    assert report["exploratory"] is True
    assert report["rows"][0]["verdict"] == "indeterminate"
    assert report["rows"][0]["objectives"] == []
    assert report["notes"] == ["objective[0]:not_an_object", "objective[1]:direction"]
    assert report["trade_authorization"] == "NOT_AUTHORIZED"


def test_the_audit_keeps_its_disposition_when_every_objective_is_met(tmp_path):
    case = fb.standard_case(tmp_path / "in")
    passing = _scenario("both", ret=0.2, drawdown=0.05)
    case.manifest["objective_comparison"] = _declaration(scenarios=[passing])
    code, report, out = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0
    table = report["objective_comparison"]
    assert table["meeting_all"] == 1
    assert table["rows"][0]["verdict"] == "met"
    assert table["affects_disposition"] is False
    assert report["trade_authorization"] == "NOT_AUTHORIZED"
    assert report["manifest_unknown_fields"] == []
    without = fb.standard_case(tmp_path / "plain")
    plain_code, plain, _plain_out = fb.run_cli(without.write(), tmp_path / "plain-out")
    assert plain_code == 0
    assert "objective_comparison" not in plain
    assert report["disposition"] == plain["disposition"]
    assert report["blocking_reasons"] == plain["blocking_reasons"]
    assert [check["id"] for check in report["checks"]] == [f"A{i}" for i in range(1, 11)]
    text = (out / "audit.md").read_text(encoding="utf-8")
    html = (out / "audit.html").read_text(encoding="utf-8")
    assert "Declared objectives" in text and "both-run" in text
    assert "NOT\\_AUTHORIZED" in text
    assert 'data-objective-verdict="met"' in html
    assert "Declared objectives" not in (_plain_markdown(tmp_path))


def _plain_markdown(tmp_path):
    plain_dir = next((tmp_path / "plain-out").glob("trading_strategy_audit_*"))
    return (plain_dir / "audit.md").read_text(encoding="utf-8")


def test_markdown_shows_the_signed_margin_and_the_first_gap():
    report = _compare(
        [_scenario("mild", ret=0.12, drawdown=0.10), _scenario("hard", ret=0.02, drawdown=0.05)],
        stress_levels=["mild", "hard"],
    )
    rendered = {"objective_comparison": report, "run_id": "fixture"}
    text = "\n".join(render._md_objectives(rendered))
    page = "\n".join(render._html_objectives(rendered))
    assert "mild-run" in text and "0.02" in text
    assert "NOT\\_AUTHORIZED" in text
    assert "data-objective-verdict" in page
    assert render._md_objectives({}) == []
    assert render._html_objectives({}) == []


def test_one_malformed_or_truncated_goal_blocks_a_passing_row():
    passing = _scenario("passes_visible_goals", ret=0.2, drawdown=0.05)
    for goals in (
        OBJECTIVES + [{"id": "missing_direction", "threshold": 0.9}],
        OBJECTIVES + [dict(OBJECTIVES[0], id="other", threshold=float("inf"))],
        [dict(OBJECTIVES[0], id=str(i)) for i in range(21)],
    ):
        passing["metrics"].update({str(i): 1 for i in range(20)})
        passing["units"].update({str(i): "ratio" for i in range(20)})
        report = _compare([passing], objectives=goals)
        assert report["meeting_all"] == 0
        assert report["rows"][0]["verdict"] == "indeterminate"
        assert report["rows"][0]["unknown"]
        assert report["notes"]


@pytest.mark.parametrize(
    "change",
    [
        {"run": " "},
        {"as_of": None},
        {"as_of": "2024-9-01"},
        {"as_of": "2024-12-32"},
        {"metrics": {"return": 0.2, "drawdown": -0.9}},
        {"metrics": {"return": float("inf"), "drawdown": 0.05}},
        {"stress": [{"met": None}]},
    ],
)
def test_missing_or_invalid_evidence_cannot_meet_all_objectives(change):
    case = _scenario("case", ret=0.2, drawdown=0.05)
    case.update(change)
    report = _compare([case])
    assert report["rows"][0]["verdict"] == "indeterminate"
    assert report["meeting_all"] == 0
    assert report["rows"][0]["unknown"]


def test_binding_fields_cannot_be_omitted_on_both_sides():
    case = _scenario("missing_cost_model", ret=0.2, drawdown=0.05)
    del case["cost_model"]
    conditions = dict(CONDITIONS)
    del conditions["cost_model"]
    report = _compare([case], conditions=conditions)
    assert report["rows"][0]["verdict"] == "indeterminate"
    assert "cost_model" in report["rows"][0]["unknown"]


@pytest.mark.parametrize(
    "changes, reason",
    [
        ({"threshold": "0.20"}, "threshold"),
        ({"threshold": float("inf")}, "threshold"),
        ({"threshold": -0.2}, "threshold"),
        ({"unit": None}, "unit"),
        ({"positive_loss": "true"}, "positive_loss"),
        ({"id": "return"}, "duplicate_id"),
    ],
)
def test_invalid_objective_cannot_disappear_from_a_passing_table(changes, reason):
    objectives = copy.deepcopy(OBJECTIVES)
    objectives[1].update(changes)
    result = _compare(
        [_scenario("would-pass", 0.20, 0.30), _scenario("miss", 0.01, 0.30)],
        objectives=objectives,
    )
    note = "objective[1]:" + reason
    assert note in result["notes"]
    assert all(note in row["unknown"] for row in result["rows"])
    assert _verdicts(result) == {"would-pass": "indeterminate", "miss": "unmet"}
    assert result["meeting_all"] == 0


def test_dropped_final_objective_blocks_pass_even_if_first_twenty_clear():
    specs = [dict(OBJECTIVES[0], id=f"goal-{i}") for i in range(obj.MAX_OBJECTIVES + 1)]
    good = _scenario("otherwise-good")
    good["metrics"] = {s["id"]: 0.2 for s in specs}
    good["metrics"][specs[-1]["id"]] = 0
    good["units"] = dict.fromkeys(good["metrics"], "ratio")
    result = _compare([good], objectives=specs)
    assert result["meeting_all"] == 0
    assert "objectives_truncated" in result["rows"][0]["unknown"]


@pytest.mark.parametrize("value", [-0.30, float("inf"), float("nan")])
def test_drawdown_needs_a_finite_loss_magnitude(value):
    row = _compare([_scenario("signed", 0.20, value)])["rows"][0]
    assert row["verdict"] == "indeterminate"
    assert "drawdown:value" in row["unknown"]
    assert row["objectives"][1]["margin"] is None
    assert row["objectives"][1]["met"] is None


@pytest.mark.parametrize(
    "field", ["id", "run", "as_of", "capital", "calendar", "cost_model", "period"]
)
def test_missing_scenario_binding_blocks_a_pass(field):
    case = _scenario("unbound", 0.20, 0.02)
    del case[field]
    row = _compare([case])["rows"][0]
    assert row["verdict"] == "indeterminate"
    assert field in row["unknown"]


@pytest.mark.parametrize(
    "over",
    [
        {"id": " "},
        {"run": []},
        {"as_of": "2025-1-1"},
        {"as_of": "2025-02-30"},
        {"rejected": "false"},
        {"incomplete": 0},
    ],
)
def test_malformed_identity_date_or_status_cannot_pass(over):
    assert _compare([_scenario("bad", 0.21, 0.02, **over)])["meeting_all"] == 0


@pytest.mark.parametrize(
    "conditions",
    [
        None,
        {},
        {"period": PERIOD},
        dict(CONDITIONS, period={"start": "2025-01-01", "end": "2024-01-01"}),
        dict(CONDITIONS, capital=True),
        dict(CONDITIONS, calendar=" "),
        dict(CONDITIONS, cost_model=None),
    ],
)
def test_missing_or_invalid_shared_conditions_cannot_pass_even_if_identical(conditions):
    case = _scenario("incomplete-bindings", 0.22, 0.05, **(conditions or {}))
    assert _compare([case], conditions=conditions)["meeting_all"] == 0


@pytest.mark.parametrize("field", ["run", "id"])
def test_duplicate_identity_is_ambiguous_in_both_rows(field):
    first, second = _scenario("a", 0.11, 0.05), _scenario("b", 0.12, 0.06)
    second[field] = first[field]
    table = _compare([first, second])
    assert table["meeting_all"] == 0
    assert all(field in item["unknown"] for item in table["rows"])


def test_stress_results_require_distinct_run_identity_and_boolean_evidence():
    bad = [
        {"id": "crisis", "met": True},
        {"id": "crisis", "run": "bad-run", "met": True},
        {"id": "other", "run": "other-run", "met": None},
    ]
    row = _compare([_scenario("bad", 0.20, 0, stress=bad)])["rows"][0]
    assert row["verdict"] == "indeterminate"
    assert row["survives_required_stress"] is False
    assert row["unknown"] == ["stress[0]", "stress[1]", "stress[2]"]
    bad.append({"id": "down", "run": "down-run", "met": False})
    row = _compare([_scenario("bad", 0.20, 0, stress=bad)])["rows"][0]
    assert row["verdict"] == "unmet"
    assert "stress[0]" in row["unknown"]


def test_stress_order_does_not_erase_individual_outcomes_or_skip_missing_level():
    table = _compare(
        [_scenario("mild", 0.11, 0.02), _scenario("severe", 0.03, 0.30)],
        stress_levels=["mild", "medium", "severe"],
    )
    assert table["first_failure"] == {"level": "medium", "reason": "missing", "preceding": ["mild"]}
    assert _verdicts(table) == {"mild": "met", "severe": "unmet"}


@pytest.mark.parametrize(
    "levels", [True, [None], ["ok", "ok"], [str(i) for i in range(obj.MAX_STRESS + 1)]]
)
def test_invalid_or_truncated_stress_order_cannot_look_complete(levels):
    table = _compare([_scenario("ok", 0.2, 0.1)], stress_levels=levels)
    assert table["meeting_all"] == 0
    assert table["notes"]


def test_cli_does_not_claim_success_from_omitted_goal_or_future_run(tmp_path):
    case = fb.standard_case(tmp_path / "in")
    declaration = _declaration(scenarios=[_scenario("partial", 0.20, 0.30)])
    declaration["objectives"][1]["threshold"] = "0.20"
    case.manifest["objective_comparison"] = declaration
    code, report, out = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0
    assert report["objective_comparison"]["meeting_all"] == 0
    assert 'data-objective-verdict="indeterminate"' in (out / "audit.html").read_text()
    assert "threshold" in (out / "audit.md").read_text()
    case = fb.standard_case(tmp_path / "future")
    case.manifest["objective_comparison"] = _declaration(
        scenarios=[_scenario("future", 0.20, 0.10, as_of="2025-01-16")]
    )
    code, report, _ = fb.run_cli(case.write(), tmp_path / "future-out")
    assert code == 0
    assert report["objective_comparison"]["rows"][0]["verdict"] == "indeterminate"


def test_known_stress_failure_remains_visible_when_run_identity_is_missing():
    row = _compare([_scenario("stress", 0.12, 0.01, stress=[{"met": False}])])["rows"][0]
    assert row["verdict"] == "unmet"
    assert row["survives_required_stress"] is False
    assert row["unknown"] == ["stress[0]"]
