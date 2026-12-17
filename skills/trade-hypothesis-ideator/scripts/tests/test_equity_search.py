"""Fictional stock proposals and research history."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from equity_search import AXES, search

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def inputs():
    return tuple(
        json.loads((ROOT / "examples" / f"equity_{name}.json").read_text())
        for name in ("catalog", "ledger")
    )


def test_history_and_ranking(inputs):
    results = search(*inputs)
    new, variant = results["ranked"]
    assert (new["novelty"], new["score"], new["history"]) == ("new_mechanism", 2.5, [])
    assert (variant["novelty"], variant["score"]) == ("parameter_variant", 2)
    assert variant["history"] == [inputs[1]["entries"][1]]
    assert results["excluded"][0]["reason"] == "blocked_family"


@pytest.mark.parametrize(
    "status,blockers", [("tested", ["missing"]), ("blocked", []), ("rejected", [])]
)
def test_alias_cannot_escape_block(inputs, status, blockers):
    inputs[1]["entries"][0].update(status=status, blockers=blockers)
    inputs[0]["candidates"][0]["parent"] = None
    results = search(*inputs, mechanism=" PeAd ")
    assert not results["ranked"] and not results["unrated"]
    assert results["excluded"][0]["family"] == "earnings-drift"


def test_seen_unknown_not_overridden(inputs):
    inputs[0]["candidates"][1].update(variant="bounce-3", parent=None)
    inputs[1]["entries"][1]["evidence"] = None
    row = search(*inputs, mechanism="forced_selling")["excluded"][0]
    assert row["reason"] == "already_seen"
    assert row["score"] is None and row["history"][0]["evidence"] is None


@pytest.mark.parametrize("axis", AXES)
def test_unknown_distinct_from_zero(inputs, axis):
    ratings = inputs[0]["candidates"][2]["ratings"]
    ratings[axis] = None
    unknown = search(*inputs)["unrated"][0]
    assert unknown["score"] is None and unknown["ratings"][axis] is None
    ratings[axis] = 0
    row = search(*inputs, mechanism="index addition")["ranked"][0]
    assert row["score"] == sum(ratings.values()) / 6


@pytest.mark.parametrize(
    "field",
    [
        "counterparty",
        "persistence",
        "resolution",
        "control",
        "falsifier",
        "evidence_source",
    ],
)
def test_required(inputs, field):
    inputs[0]["candidates"][2][field] = " "
    with pytest.raises(ValueError):
        search(*inputs)


@pytest.mark.parametrize("parent", ["missing", "surprise-10", "bounce-5"])
def test_parent(inputs, parent):
    inputs[0]["candidates"][1]["parent"] = parent
    with pytest.raises(ValueError, match="parent"):
        search(*inputs)


def test_alias_collision(inputs):
    inputs[0]["families"][0]["aliases"].append("INDEX_addition")
    with pytest.raises(ValueError, match="alias"):
        search(*inputs)


@pytest.mark.parametrize("version", [True, "1", 2])
def test_version(inputs, version):
    inputs[1]["version"] = version
    with pytest.raises(ValueError, match="version"):
        search(*inputs)


def test_cli():
    cmd = [
        sys.executable,
        "scripts/equity_search.py",
        "--ledger",
        "examples/equity_ledger.json",
        "--catalog",
        "examples/equity_catalog.json",
        "--available",
        "prices",
        "volume",
        "sector",
    ]

    def run(horizon):
        return json.loads(subprocess.check_output([*cmd, "--horizon", horizon], cwd=ROOT))

    assert [r["variant"] for r in run("5")["ranked"]] == ["bounce-5"]
    assert not run("3")["ranked"]


def test_same_batch_alias_is_variant_even_when_representative_filtered(inputs):
    cards = inputs[0]["candidates"]
    cards.append(dict(cards[-1], family="index addition", variant="addition-6", horizon_sessions=6))
    rows = search(*inputs, mechanism="index-demand")["ranked"]
    assert [(row["variant"], row["novelty"]) for row in rows] == [
        ("addition-5", "new_mechanism"),
        ("addition-6", "parameter_variant"),
    ]
    assert search(*inputs, horizon=6)["ranked"] == [rows[1]]


def test_duplicate_json_keys_rejected(tmp_path):
    """A repeated key must fail loudly, not silently keep the last value."""
    catalog_src = (ROOT / "examples" / "equity_catalog.json").read_text()
    ledger_src = (ROOT / "examples" / "equity_ledger.json").read_text()
    dup_ledger = ledger_src.replace(
        '"status": "blocked"', '"status": "blocked", "status": "tested"', 1
    )
    assert dup_ledger != ledger_src
    catalog_path = tmp_path / "catalog.json"
    ledger_path = tmp_path / "ledger.json"
    catalog_path.write_text(catalog_src)
    ledger_path.write_text(dup_ledger)
    proc = subprocess.run(
        [
            sys.executable,
            "scripts/equity_search.py",
            "--catalog",
            str(catalog_path),
            "--ledger",
            str(ledger_path),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode != 0
    assert "duplicate" in (proc.stderr + proc.stdout).lower()


@pytest.mark.parametrize(
    "mutate",
    [
        lambda catalog, ledger: ledger["entries"][0].update(blocked=True),
        lambda catalog, ledger: catalog["candidates"][0].update(lookahead=True),
        lambda catalog, ledger: catalog["candidates"][0]["control"].update(uses_close=True),
        lambda catalog, ledger: catalog["families"][0].update(bogus=True),
        lambda catalog, ledger: catalog.update(bogus=True),
        lambda catalog, ledger: ledger.update(blocked_entries=[]),
    ],
)
def test_unknown_fields_rejected(inputs, mutate):
    mutate(*inputs)
    with pytest.raises(ValueError, match="unexpected"):
        search(*inputs)


def test_tested_entry_requires_seen_periods(inputs):
    inputs[1]["entries"][1]["seen_periods"] = []
    with pytest.raises(ValueError, match="seen_periods"):
        search(*inputs)
