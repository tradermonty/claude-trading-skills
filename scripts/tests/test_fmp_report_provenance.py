"""Offline report-scope coverage for the FMP data contract (#297)."""

import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import generate_fmp_client as gen
from validate_provenance import validate_provenance


def test_required_skills_have_producers():
    skills = yaml.safe_load((ROOT / "skills-index.yaml").read_text())["skills"]
    required = {
        s["id"]
        for s in skills
        if any(i["id"] == "fmp" and i["requirement"] == "required" for i in s["integrations"])
    }
    assert required == gen.REPORT_SKILLS | {"cot-contrarian-detector"}
    for name in gen.REPORT_SKILLS:
        scripts = ROOT / "skills" / name / "scripts"
        sources = [p.read_text() for p in scripts.glob("[!_]*.py")]
        assert any("@capture\ndef main(" in s for s in sources), name
        assert any("documented(" in s for s in sources), name


def load(name, path, monkeypatch):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("skill", sorted(gen.REPORT_SKILLS))
def test_decoded_responses_scoped_to_one_invocation(monkeypatch, skill):
    scripts = ROOT / "skills" / skill / "scripts"
    monkeypatch.syspath_prepend(str(scripts))
    provenance = load("_report_provenance", scripts / "_report_provenance.py", monkeypatch)
    client = load("test_report_client", scripts / "fmp_client.py", monkeypatch).FMPClient(
        api_key="offline"  # pragma: allowlist secret
    )
    monkeypatch.setattr(
        client.session,
        "get",
        lambda *a, **kw: SimpleNamespace(status_code=200, json=lambda: [{"x": 1}]),
    )
    monkeypatch.setattr(client, "RATE_LIMIT_DELAY", 0)

    @provenance.capture
    def report(live):
        if live:
            for endpoint in ("profile", "quote", "profile"):
                client._rate_limited_get(
                    "https://financialmodelingprep.com/stable/"
                    + endpoint
                    + "/PRIVATE?apikey=REDACT"
                )
        return provenance.documented({"metadata": {"as_of": "2026-02-17"}, "results": []})

    block = report(True)["data_provenance"]
    assert validate_provenance(block) == []
    assert block["provider"] == "fmp"
    assert block["endpoint"] == "stable/profile,stable/quote"
    assert block["as_of"] == "2026-02-17"
    assert not any(
        block[k]
        for k in ("point_in_time", "survivorship_free", "adjusted", "corporate_actions_handled")
    )
    assert "PRIVATE" not in json.dumps(block) and "REDACT" not in json.dumps(block)
    assert report(False)["data_provenance"]["provider"] == "local"
