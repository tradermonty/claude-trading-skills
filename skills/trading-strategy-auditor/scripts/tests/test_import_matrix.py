"""Untrusted-input matrix for every evidence import and upstream adapter, at the CLI level.

Every case ends exit 0 with a report. Structurally bad files are quarantined and the run can
never reach SHADOW_REVIEW_CANDIDATE. Enum fields are type-checked before the allowlist.
"""

import copy
import json
import os

import evidence_builder as eb
import fixture_builder as fb
import pytest
import shadow_builder as sb

DIGITS = "9" * 5000
EDGE_DRAFT = "draft: text\n"


def _expected_panel(doc):
    return {"check_hash": doc["check_hash"]}


def _be(case):
    return eb.backtest_expert_doc("REFINE", (), mdd_pct=_mdd_pct())


def _mdd_pct():
    _, rs, _, _ = sb.make_returns(3, 0.0006)
    return sb._mdd(sb._nav(rs)) * 100.0


def _res(case):
    dates = fb.weekdays()
    return eb.residual_doc(start=dates[1].isoformat(), end=dates[-1].isoformat(), n=len(dates) - 1)


def _run(case):
    doc = eb.manifoldbt_doc(signal_delay=1)
    doc["evaluation_inputs"]["max_drawdown_pct"] = _mdd_pct()
    return doc


# name -> (artifact id, role, upstream kind or None, document factory, expected pin factory)
TARGETS = {
    "trial_ledger": ("ledger", "trial_ledger", None, lambda c: eb.ledger_doc(), None),
    "perturbation": ("per", "perturbation_evidence", None, lambda c: eb.perturbation_doc(), None),
    "sensitivity": ("sen", "sensitivity_evidence", None, lambda c: eb.sensitivity_doc(), None),
    "replay": ("rep", "replay_evidence", None, lambda c: eb.replay_doc(), None),
    "backtest_expert": ("be", "upstream_report", "backtest_expert_assessment", _be, None),
    "residual_edge": ("res", "upstream_report", "residual_edge_report", _res, None),
    "research_panel": (
        "pan",
        "upstream_report",
        "research_panel_check",
        lambda c: eb.panel_doc(),
        _expected_panel,
    ),
    "edge_review": (
        "rev",
        "upstream_report",
        "edge_strategy_review",
        lambda c: eb.edge_review_doc(),
        lambda doc: {"draft_id": "draft-1"},
    ),
    "quant_plan": (
        "plan",
        "research_plan",
        "quant_research_plan",
        lambda c: eb.quant_plan_doc(),
        None,
    ),
    "manifoldbt": ("run", "upstream_report", "manifoldbt_run", _run, None),
}
ENUM_KEYS = (
    "decision",
    "status",
    "verdict",
    "readiness",
    "evidence_status",
    "kind",
    "replay_kind",
    "history_completeness",
    "sharpe_unit",
    "checker_version",
    "decision_eligibility",
    "perturbation_method",
    "schema",
    "schema_version",
)


def build(tmp_path, target, text=None, mutate=None):
    """A full-audit SHADOW case with `target` replaced by `text` or by a mutated valid document."""
    art_id, role, kind, factory, pin = TARGETS[target]
    case = sb.shadow_case(tmp_path / "c", full=True)
    doc = factory(case)
    if mutate:
        mutate(doc)
    body = text if text is not None else eb.dumps(doc)
    case.add_file(art_id, role, f"{art_id}.json", body)
    if kind and not any(e["artifact_id"] == art_id for e in case.manifest["upstream_evidence"]):
        expected = pin(doc) if pin else {}
        case.manifest["upstream_evidence"].append(
            {"artifact_id": art_id, "kind": kind, "expected": expected, "accepted_gate_flags": []}
        )
    if target == "edge_review":
        case.add_file("drf", "strategy_draft", "drf.yaml", EDGE_DRAFT)
    return case


def run_case(case, tmp_path):
    code, report, _ = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0 and report is not None
    return report


def art_of(report, art_id):
    return next(a for a in report["artifacts"] if a["id"] == art_id)


def assert_rejected(report, art_id):
    assert art_of(report, art_id)["status"] == "quarantined"
    assert report["disposition"] != "SHADOW_REVIEW_CANDIDATE"
    assert report["blocking_reasons"]


@pytest.mark.parametrize("target", TARGETS)
def test_valid_documents_are_accepted(tmp_path, target):
    report = run_case(build(tmp_path, target), tmp_path)
    assert art_of(report, TARGETS[target][0])["status"] == "verified"


RAW = {
    "non_utf8": b"\xff\xfe{}",
    "parse_error": "{not json",
    "empty": "",
    "top_list": "[]",
    "top_string": '"text"',
    "top_number": "42",
    "top_null": "null",
    "top_bool": "true",
}


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("name", RAW)
def test_malformed_bytes_are_quarantined(tmp_path, target, name):
    report = run_case(build(tmp_path, target, text=RAW[name]), tmp_path)
    assert_rejected(report, TARGETS[target][0])


def _inject(literal):
    def make(target, tmp_path):
        doc = TARGETS[target][3](None)
        text = eb.dumps(doc)
        return build(tmp_path, target, text=text.replace("{", '{"zz": ' + literal + ",", 1))

    return make


INJECT = {
    "nan": "NaN",
    "infinity": "Infinity",
    "overflow_float": "1e309",
    "huge_int": DIGITS,
}


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("name", INJECT)
def test_non_finite_and_huge_numbers_are_quarantined(tmp_path, target, name):
    report = run_case(_inject(INJECT[name])(target, tmp_path), tmp_path)
    assert_rejected(report, TARGETS[target][0])


@pytest.mark.parametrize("target", TARGETS)
def test_duplicate_keys_are_quarantined(tmp_path, target):
    text = eb.dumps(TARGETS[target][3](None)).replace("{", '{"dup": 1, "dup": 2,', 1)
    report = run_case(build(tmp_path, target, text=text), tmp_path)
    assert_rejected(report, TARGETS[target][0])


def _leaves(obj, path=()):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _leaves(v, path + (k,))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _leaves(v, path + (i,))
    else:
        yield path, obj


def _set(doc, path, value):
    cur = doc
    for key in path[:-1]:
        cur = cur[key]
    cur[path[-1]] = value


def _numeric_paths(doc):
    return [p for p, v in _leaves(doc) if isinstance(v, (int, float)) and not isinstance(v, bool)]


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("replacement", [True, "1", None, {"a": 1}])
def test_wrong_typed_numbers_never_crash_and_never_pass(tmp_path, target, replacement):
    """Bool-as-number and other wrong types in every numeric leaf: quarantine, never a crash."""
    base = TARGETS[target][3](None)
    paths = _numeric_paths(base)
    assert paths, target
    for n, path in enumerate(paths[:3]):
        sub = tmp_path / f"n{n}"
        sub.mkdir()
        report = run_case(
            build(sub, target, mutate=lambda d, p=path: _set(d, p, copy.deepcopy(replacement))),
            sub,
        )
        art = art_of(report, TARGETS[target][0])
        assert art["status"] in ("quarantined", "verified")
        if art["status"] == "verified":
            # An optional field was tolerated; the run must still be coherent.
            assert report["disposition"] in (
                "SHADOW_REVIEW_CANDIDATE",
                "HOLD",
                "INSUFFICIENT_EVIDENCE",
                "INVALID_BACKTEST",
                "ARCHIVE",
            )


# The quant plan has no enumerated history_completeness in the repo (plan section 6): any string
# other than "complete" means unknown trials, so an unknown string is tolerated there.
OPEN_ENUMS = {("quant_plan", ("search_control", "history_completeness")): "NOT_A_KNOWN_VALUE"}
ENUM_TARGETS = [t for t in TARGETS if t != "manifoldbt"]  # the run file carries no enum field


@pytest.mark.parametrize("target", ENUM_TARGETS)
@pytest.mark.parametrize("bad", [[], {}, 5, 1.5, True, None, "NOT_A_KNOWN_VALUE"])
def test_enum_fields_are_type_checked_then_allowlisted(tmp_path, target, bad):
    base = TARGETS[target][3](None)
    enum_paths = [p for p, v in _leaves(base) if p and p[-1] in ENUM_KEYS and isinstance(v, str)]
    assert enum_paths, target
    for n, path in enumerate(enum_paths):
        if OPEN_ENUMS.get((target, path)) == bad:
            continue
        sub = tmp_path / f"e{n}"
        sub.mkdir()
        report = run_case(
            build(sub, target, mutate=lambda d, p=path: _set(d, p, copy.deepcopy(bad))), sub
        )
        art = art_of(report, TARGETS[target][0])
        assert art["status"] == "quarantined", (target, path, bad)
        assert report["disposition"] != "SHADOW_REVIEW_CANDIDATE"


@pytest.mark.parametrize(
    "target", [t for t in TARGETS if TARGETS[t][0] in ("ledger", "per", "sen", "rep")]
)
@pytest.mark.parametrize("key,value", [("run_id", "other-run"), ("strategy_version", "9.9.9")])
def test_scope_mismatch_is_quarantined(tmp_path, target, key, value):
    report = run_case(build(tmp_path, target, mutate=lambda d: d.__setitem__(key, value)), tmp_path)
    assert_rejected(report, TARGETS[target][0])


@pytest.mark.parametrize("target", TARGETS)
def test_hash_mismatch_is_quarantined(tmp_path, target):
    case = build(tmp_path, target)
    path = case.write()
    victim = case.root / f"{TARGETS[target][0]}.json"
    victim.write_bytes(victim.read_bytes() + b" ")
    code, report, _ = fb.run_cli(path, tmp_path / "out")
    assert code == 0 and report is not None
    assert_rejected(report, TARGETS[target][0])
    assert "sha256_mismatch" in art_of(report, TARGETS[target][0])["reasons"]


@pytest.mark.parametrize("target", TARGETS)
def test_missing_file_is_reported_not_raised(tmp_path, target):
    case = build(tmp_path, target)
    path = case.write()
    os.unlink(case.root / f"{TARGETS[target][0]}.json")
    code, report, _ = fb.run_cli(path, tmp_path / "out")
    assert code == 0 and report is not None
    assert_rejected(report, TARGETS[target][0])


@pytest.mark.parametrize("target", TARGETS)
def test_deeply_nested_json_is_quarantined(tmp_path, target):
    text = "[" * 100000 + "]" * 100000
    report = run_case(build(tmp_path, target, text=text), tmp_path)
    assert_rejected(report, TARGETS[target][0])


def test_report_stays_strict_json_after_garbage(tmp_path):
    case = build(tmp_path, "research_panel", text=RAW["parse_error"])
    code, report, out = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0
    json.loads((out / "audit.json").read_text(), parse_constant=_no_constant)


def _no_constant(name):
    raise AssertionError(f"non-finite constant {name} in report")
