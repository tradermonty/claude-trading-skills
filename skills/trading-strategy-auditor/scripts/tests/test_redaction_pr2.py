"""Redaction and whitelist coverage for the fields PR 2 echoes from imports and adapters."""

import json

import evidence_builder as eb
import fixture_builder as fb
import shadow_builder as sb
import test_acceptance_pr2 as t2

LEAK = "api_key=sk-AAAABBBBCCCCDDDD1234 contact trader@example.com account AB-123456789"


def _all_text(report, out):
    return json.dumps(report) + (out / "audit.md").read_text() + (out / "audit.html").read_text()


def test_upstream_hashes_are_not_mangled(tmp_path):
    doc = eb.panel_doc()
    report, _ = t2.run(t2.panel_case(tmp_path, doc), tmp_path)
    probe = fb.probe_of(report, "A3", "panel_check")
    assert probe["observed"][0]["check_hash"] == doc["check_hash"]
    assert report["redactions"] == 0


def test_quarantined_upstream_text_is_redacted_and_capped(tmp_path):
    case = sb.shadow_case(tmp_path / "c")
    junk = {"decision": "MADE_UP", "blocking_reasons": [LEAK, "x" * 5000]}
    case.add_file("be", "upstream_report", "be.json", eb.dumps(junk))
    report, out = t2.run(case, tmp_path)
    text = _all_text(report, out)
    for needle in ("sk-AAAABBBB", "trader@example.com", "AB-123456789"):
        assert needle not in text
    art = next(a for a in report["artifacts"] if a["id"] == "be")
    assert all(len(item) <= 2000 + 20 for item in art["unverified_upstream_reasons"]["items"])
    assert report["redactions"] > 0


def test_panel_finding_messages_are_redacted(tmp_path):
    finding = {"code": "stale_rows", "severity": "warning", "message": LEAK, "count": 1}
    doc = eb.panel_doc(status="WARN", findings=[finding])
    report, out = t2.run(t2.panel_case(tmp_path, doc), tmp_path)
    text = _all_text(report, out)
    assert "trader@example.com" not in text and "sk-AAAABBBB" not in text
    assert "stale_rows" in text


def test_trial_params_and_run_commands_are_never_echoed(tmp_path):
    case = sb.shadow_case(tmp_path / "c")
    ledger = eb.ledger_doc()
    for trial in ledger["trials"]:
        trial["params"] = {"lookback": "PARAM-MARKER-XYZ"}
    case.add_file("ledger", "trial_ledger", "ledger.json", eb.dumps(ledger))
    run_doc = eb.manifoldbt_doc(signal_delay=1)
    run_doc["command"] = "python run.py --secret COMMAND-MARKER-XYZ"
    run_doc["evaluation_inputs"]["max_drawdown_pct"] = t2._mdd_pct(case)
    case.add_file("run", "upstream_report", "run.json", eb.dumps(run_doc))
    case.manifest["upstream_evidence"].append(
        {"artifact_id": "run", "kind": "manifoldbt_run", "expected": {}, "accepted_gate_flags": []}
    )
    report, out = t2.run(case, tmp_path)
    text = _all_text(report, out)
    assert "PARAM-MARKER-XYZ" not in text and "COMMAND-MARKER-XYZ" not in text


def test_selection_rule_and_variant_descriptions_are_not_echoed(tmp_path):
    case = sb.shadow_case(tmp_path / "c")
    ledger = eb.ledger_doc(selection_rule="SELECTION-MARKER-XYZ")
    case.add_file("ledger", "trial_ledger", "ledger.json", eb.dumps(ledger))
    sens = eb.sensitivity_doc()
    for variant in sens["variants"]:
        variant["description"] = "VARIANT-MARKER-XYZ"
    case.add_file("sen", "sensitivity_evidence", "sen.json", eb.dumps(sens))
    report, out = t2.run(case, tmp_path)
    text = _all_text(report, out)
    assert "SELECTION-MARKER-XYZ" not in text and "VARIANT-MARKER-XYZ" not in text


def test_injection_in_upstream_text_is_escaped_in_html(tmp_path):
    case = sb.shadow_case(tmp_path / "c")
    junk = {"decision": "MADE_UP", "blocking_reasons": ["<script>alert(1)</script>"]}
    case.add_file("be", "upstream_report", "be.json", eb.dumps(junk))
    report, out = t2.run(case, tmp_path)
    html = (out / "audit.html").read_text()
    assert "<script>alert(1)" not in html and "&lt;script&gt;" in html
    assert "<script>" not in (out / "audit.md").read_text()


BEARER = "Authorization: Bearer abc123TOKENvalue987"


def test_redact_removes_the_token_after_a_bearer_scheme():
    import auditor_redact as rd

    for text in (
        BEARER,
        "authorization=Bearer abc123TOKENvalue987",
        "header Token abc123TOKENvalue987 sent",
        "Authorization: Basic dXNlcjpwYXNzMTIz",
        "bearer abc123TOKENvalue987",
    ):
        clean, n = rd.redact(text)
        assert n > 0
        for leaked in ("abc123TOKENvalue987", "dXNlcjpwYXNzMTIz"):
            assert leaked not in clean, (text, clean)


def test_redact_keeps_ordinary_prose_with_basic():
    import auditor_redact as rd

    assert rd.redact("basic assumptions hold")[0] == "basic assumptions hold"


def test_bearer_token_in_a_panel_blocking_reason_is_redacted(tmp_path):
    doc = eb.panel_doc(status="INSUFFICIENT_DATA")
    doc["blocking_reasons"] = [BEARER]
    case = t2.panel_case(tmp_path, doc, pins={"input_hash": "0" * 64})
    report, out = t2.run(case, tmp_path)
    art = next(a for a in report["artifacts"] if a["id"] == "pan")
    assert art["status"] == "quarantined"
    assert "abc123TOKENvalue987" not in _all_text(report, out)
