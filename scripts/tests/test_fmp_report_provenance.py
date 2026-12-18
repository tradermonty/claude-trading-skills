"""Offline report-scope coverage for the FMP data contract (#297)."""

import importlib.util
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import generate_fmp_client as gen
from validate_provenance import validate_provenance
from workflow_replay_pkg.common import ReplayError
from workflow_replay_pkg.normalize import _canonicalize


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


STUDY = ROOT / "skills" / "stockbee-20pct-study" / "scripts"


@pytest.mark.parametrize(
    ("arguments", "basis", "cutoff"),
    [
        (["scan"], "as_of_effective", "2020-06-30"),
        (["scan", "--min-price", "500"], "as_of_effective", "2020-06-30"),
        (["scan", "--as-of", "2020-07-01"], "as_of_requested", "2020-07-01"),
        (
            ["backfill", "--from", "2020-06-01", "--to", "2020-07-01"],
            "as_of_requested",
            "2020-07-01",
        ),
    ],
)
@pytest.mark.parametrize("mixed", [False, True])
def test_stockbee_historical_cutoff(tmp_path, arguments, basis, cutoff, mixed):
    prices = [
        {"date": day, "open": 10, "high": 15, "low": 9, "close": price, "volume": 3_000_000}
        for day, price in [("2020-06-29", 10), ("2020-06-30", 15)]
    ]
    universe = {"DEMO": prices}
    if mixed:
        universe["OLDER"] = [
            {**bar, "date": day} for bar, day in zip(prices, ("2020-06-25", "2020-06-26"))
        ]
    (tmp_path / "prices.json").write_text(json.dumps(universe))
    subprocess.run(
        [
            sys.executable,
            "-S",
            str(STUDY / "run_20pct_study.py"),
            *arguments,
            "--prices-json",
            "prices.json",
            "--lookback-days",
            "1",
        ],
        cwd=tmp_path,
        check=True,
    )
    report = json.loads(next((tmp_path / "reports").glob("*.json")).read_text())
    block = report["data_provenance"]
    if mixed and arguments == ["scan"]:
        assert report["metadata"]["as_of_effective_dates"] == ["2020-06-26", "2020-06-30"]
    assert block["as_of"] == cutoff
    assert block["as_of_basis"] == basis
    assert not block["retrieved_at"].startswith(cutoff)


def test_stockbee_offline_report_without_iana_database(tmp_path):
    # Exercise the non-historical local read path with no system or package tzdata.
    (tmp_path / "events.json").write_text("[]")
    subprocess.run(
        [
            sys.executable,
            "-S",
            str(STUDY / "run_20pct_study.py"),
            "enrich",
            "--events-json",
            "events.json",
        ],
        cwd=tmp_path,
        env={**os.environ, "PYTHONTZPATH": ""},
        check=True,
    )
    report = json.loads(next((tmp_path / "reports").glob("*.json")).read_text())
    block = report["data_provenance"]
    assert block["as_of_basis"] == "retrieval_day"
    assert validate_provenance(block) == []


@pytest.mark.parametrize(
    ("utc_date", "expected"),
    [
        ("2026-03-08", "2026-03-07"),
        ("2026-03-09", "2026-03-09"),
        ("2026-11-01", "2026-11-01"),
        ("2026-11-02", "2026-11-01"),
    ],
)
def test_no_iana_database_uses_eastern_midnight(monkeypatch, utc_date, expected):
    helper = load("_report_provenance", STUDY / "_report_provenance.py", monkeypatch)

    def unavailable(key):
        raise helper.ZoneInfoNotFoundError(key)

    monkeypatch.setattr(helper, "ZoneInfo", unavailable)
    instant = datetime.fromisoformat(f"{utc_date}T04:30:00+00:00")
    assert helper._new_york_day(instant).isoformat() == expected


@pytest.fixture
def local_report(monkeypatch):
    helper = load("_report_provenance", STUDY / "_report_provenance.py", monkeypatch)
    return helper.capture(helper.documented)({"results": []})


@pytest.mark.parametrize(
    ("field", "bad_value"),
    [
        ("retrieved_at", "bad-date"),
        ("as_of", None),
        ("as_of", "1900-01-01"),
        ("timezone", "BAD/ZONE"),
    ],
)
def test_replay_rejects_invalid_local_clock_before_replacement(local_report, field, bad_value):
    local_report["data_provenance"][field] = bad_value
    with pytest.raises(ReplayError, match="data_provenance"):
        _canonicalize(local_report, "2026-11-06T01:00:00Z", {})


def test_replay_uses_declared_timezone_and_preserves_explicit_dates(local_report):
    fixed = "2026-11-06T01:00:00Z"
    block = _canonicalize(local_report, fixed, {})["data_provenance"]
    assert block["retrieved_at"] == fixed
    assert block["as_of"] == "2026-11-05"
    local_report["data_provenance"].update(as_of="2020-06-30", as_of_basis="as_of_requested")
    assert _canonicalize(local_report, fixed, {})["data_provenance"]["as_of"] == "2020-06-30"
