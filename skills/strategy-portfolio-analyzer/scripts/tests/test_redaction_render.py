"""Redaction of user text and Markdown rendering.

Acceptance mapping (issue "Do not publish raw holdings, credentials or account identifiers", PR 1):

| Requirement | Test |
|---|---|
| credentials, e-mail and account-like ids in user text are redacted | test_user_text_is_redacted |
| a home-directory path is redacted (rule assembled at runtime) | test_user_path_rule |
| an 8-digit capital stays a number | test_large_capital_stays_numeric |
| no raw instrument ids in Markdown | test_no_raw_instrument_id_in_markdown |
| Markdown, JSON agree and injection is escaped | test_markdown_matches_json, test_markdown_escapes_injection |
| the lead summary order and fixed footer | test_lead_summary_order_and_footer |
"""

from __future__ import annotations

import json

import spa_manifest as M
import spa_redact as RD
import spa_render as RN
import spa_report as R
from spa_fixtures import issue_workspace, sha256_file


def analysis_for(ws):
    model, errors = M.load(str(ws.path))
    assert errors == [], errors
    return R.build_analysis(model)


def test_user_text_is_redacted():
    text = "api_key=abcdef123456 mail me at a.b@example.com acct AB-1234567 token abcdefghijkl"
    out = RD.redact_user_text(text)
    for secret in (
        "abcdef123456",  # pragma: allowlist secret
        "a.b@example.com",
        "1234567",
        "abcdefghijkl",
    ):
        assert secret not in out
    assert "[REDACTED]" in out


def test_user_path_rule():
    sep = chr(47)
    path = sep + "Us" + "ers" + sep + "someone" + sep + "data" + sep + "x.csv"
    assert "someone" not in RD.redact_user_text("see " + path + " now")
    home = sep + "ho" + "me" + sep + "someone" + sep + "x"
    assert "someone" not in RD.redact_user_text(home)
    assert RD.redact_user_text("relative/path/x.csv") == "relative/path/x.csv"


def test_report_redacts_labels_and_notes(tmp_path):
    ws = issue_workspace(tmp_path)
    ws.manifest["scenarios"][1]["label"] = "Fund it token=abcdef1234567890"
    ws.manifest["scenarios"][1]["rationale"] = "ask bob@example.org"
    ws.strategy("equity")["name"] = "Equity AB-12345678"
    ws.save()
    analysis = analysis_for(ws)
    blob = json.dumps(analysis.report) + analysis.files["analysis.md"].decode()
    for secret in ("abcdef1234567890", "bob@example.org", "12345678"):  # pragma: allowlist secret
        assert secret not in blob.replace('"initial_capital"', "")


def test_large_capital_stays_numeric(tmp_path):
    ws = issue_workspace(tmp_path)
    ws.manifest["initial_capital"] = 12345678.0
    for s in ws.manifest["strategies"]:
        s["initial_capital"] = 12345678.0
    ws.save()
    analysis = analysis_for(ws)
    assert analysis.report["initial_capital"] == 12345678.0
    assert "[REDACTED]" not in analysis.files["analysis.md"].decode()


def test_no_raw_instrument_id_in_markdown(tmp_path):
    ws = issue_workspace(tmp_path)
    p = tmp_path / "h.csv"
    p.write_text("instrument_id,weight\nSECRETTICKER,0.6\nOTHERTICK,0.4\n", encoding="utf-8")
    ws.manifest["holdings"] = [
        {
            "strategy_id": "equity",
            "as_of": ws.manifest["window"]["start"],
            "path": "h.csv",
            "sha256": sha256_file(p),
        }
    ]
    ws.save()
    analysis = analysis_for(ws)
    blob = json.dumps(analysis.report) + analysis.files["analysis.md"].decode()
    assert "SECRETTICKER" not in blob and "OTHERTICK" not in blob


def test_markdown_matches_json(tmp_path):
    analysis = analysis_for(issue_workspace(tmp_path))
    md = analysis.files["analysis.md"].decode()
    report = analysis.report
    assert md.startswith("# Strategy portfolio analysis")
    for s in report["scenarios"]:
        assert s["id"] in md
    base = [s for s in report["scenarios"] if s["id"] == "base"][0]
    assert RN.pct(base["metrics"]["max_drawdown"]) in md
    assert "Descriptive estimates only" in md


def test_markdown_escapes_injection(tmp_path):
    ws = issue_workspace(tmp_path)
    ws.manifest["scenarios"][1]["label"] = "<script>alert(1)</script> | a | b\nnext"
    ws.save()
    md = analysis_for(ws).files["analysis.md"].decode()
    assert "<script>" not in md
    assert "\nnext" not in md.split("alert")[1][:60]
    assert RN.escape_cell("a|b\nc") == "a\\|b c"
    assert RN.escape_cell("<b>") == "&lt;b&gt;"


def test_lead_summary_order_and_footer(tmp_path):
    md = analysis_for(issue_workspace(tmp_path)).files["analysis.md"].decode()
    order = [
        md.index("What changed"),
        md.index("What overlaps"),
        md.index("Cash and passive comparison"),
        md.index("Crisis benefit and normal-period drag"),
        md.index("Limit breaches"),
        md.index("Missing evidence"),
    ]
    assert order == sorted(order)
    assert "Not a trade instruction." in md
    assert "recommended" not in md.lower().replace("not recommended", "")
