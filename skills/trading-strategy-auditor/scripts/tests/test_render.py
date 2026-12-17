"""Renderers: JSON, Markdown and HTML agree; untrusted text is escaped."""

import json
from html.parser import HTMLParser

import fixture_builder as fb
import pytest


class _Collector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []
        self.rows = []
        self.attr_names = set()
        self.has_csp = False

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        d = dict(attrs)
        self.attr_names.update(d)
        if tag == "meta" and "Content-Security-Policy" in (d.get("http-equiv") or ""):
            self.has_csp = True
        if "data-check-id" in d or "data-blocker-code" in d:
            self.rows.append(d)


def _parse(html_text):
    p = _Collector()
    p.feed(html_text)
    return p


def _build(tmp_path, mutate=None):
    case = fb.standard_case(tmp_path / "c")
    if mutate:
        mutate(case)
    code, report, out = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0
    return report, out


def test_json_md_html_agree(tmp_path):
    claim_over = {
        "trading_clock": dict(
            fb.base_claim()["trading_clock"],
            execution="same_session_close",
            execution_lag_sessions=0,
        )
    }
    case = fb.standard_case(tmp_path / "c", claim_over=claim_over)
    code, report, out = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0
    md = (out / "audit.md").read_text()
    html_text = (out / "audit.html").read_text()
    page = _parse(html_text)
    assert report["disposition"] in md and report["disposition"] in html_text
    html_blockers = {r["data-blocker-code"] for r in page.rows if "data-blocker-code" in r}
    assert html_blockers == {b["code"] for b in report["blocking_reasons"]}
    for b in report["blocking_reasons"]:
        assert b["code"].replace("_", "\\_") in md
    check_status = {
        (r["data-check-id"], r.get("data-probe-id")): r["data-status"]
        for r in page.rows
        if "data-check-id" in r and "data-status" in r
    }
    for check in report["checks"]:
        assert check_status[(check["id"], None)] == check["status"]
        for probe in check["probes"]:
            assert check_status[(check["id"], probe["id"])] == probe["status"]
    assert "research only; not approval to trade" in md
    assert "research only; not approval to trade" in html_text


def test_all_blocking_reasons_in_md_and_html(tmp_path):
    report, out = _build(tmp_path)
    md, html_text = (out / "audit.md").read_text(), (out / "audit.html").read_text()
    assert len(report["blocking_reasons"]) >= 5
    for b in report["blocking_reasons"]:
        assert f'data-blocker-code="{b["code"]}"' in html_text
        assert b["message"].split("(")[0].split("[")[0][:20] in md or b["code"] in md.replace(
            "\\", ""
        )


def test_injection_strings_escaped(tmp_path):
    evil = '<script>alert(1)</script>"><img src=x onerror=alert(2)>'

    def mutate(case):
        case.manifest["claim"]["strategy"]["name"] = evil
        case.manifest["claim"]["provenance"]["primary_metric"]["note"] = evil
        body = json.dumps({"blocking_reasons": [evil, "| [x](javascript:alert(3)) |"]})
        case.add_file("up", "upstream_report", "up.json", body, declared_sha="0" * 64)
        case.manifest["upstream_evidence"] = [
            {
                "artifact_id": "up",
                "kind": "backtest_expert_assessment",
                "expected": {},
                "accepted_gate_flags": [],
            }
        ]

    report, out = _build(tmp_path, mutate)
    html_text = (out / "audit.html").read_text()
    md = (out / "audit.md").read_text()
    page = _parse(html_text)
    assert "script" not in page.tags and "img" not in page.tags
    assert "onerror" not in page.attr_names and not any(a.startswith("on") for a in page.attr_names)
    assert "<script" not in html_text and "<img" not in html_text
    assert page.has_csp
    assert "<script" not in md and "<img" not in md
    assert "&lt;script&gt;" in md and "javascript:alert" in md.replace("\\", "")
    assert "[x](javascript" not in md  # link syntax is neutralised
    assert report["claims"]["strategy"]["name"].startswith("<script>")  # JSON keeps the raw value


def test_html_has_no_external_urls_or_scripts(tmp_path):
    _report, out = _build(tmp_path)
    text = (out / "audit.html").read_text()
    assert "http://" not in text and "https://" not in text and "<script" not in text
    assert "src=" not in text


def test_hashes_shortened_in_md_html_full_in_json(tmp_path):
    report, out = _build(tmp_path)
    full = report["artifacts"][0]["sha256_declared"]
    assert len(full) == 64
    assert (
        full not in (out / "audit.md").read_text() and full not in (out / "audit.html").read_text()
    )
    assert full[:12] in (out / "audit.md").read_text()


def test_upstream_reasons_survive_rendering(tmp_path):
    def mutate(case):
        body = json.dumps(
            {"blocking_reasons": ["reason-alpha"], "verdict": {"reasons": ["reason-beta"]}}
        )
        case.add_file("up", "upstream_report", "up.json", body, declared_sha="0" * 64)
        case.manifest["upstream_evidence"] = [
            {
                "artifact_id": "up",
                "kind": "backtest_expert_assessment",
                "expected": {},
                "accepted_gate_flags": [],
            }
        ]

    _report, out = _build(tmp_path, mutate)
    for name in ("audit.md", "audit.html"):
        text = (out / name).read_text().replace("\\", "")
        assert "reason-alpha" in text and "reason-beta" in text


@pytest.mark.parametrize("name", ["audit.json", "audit.md", "audit.html"])
def test_outputs_end_with_newline_and_json_is_strict(tmp_path, name):
    _report, out = _build(tmp_path)
    text = (out / name).read_text()
    assert text.endswith("\n")
    if name == "audit.json":
        assert json.loads(text, parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))
