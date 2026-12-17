"""The FMP endpoint inventory has no unresolved rows (Issue #967).

Every `/stable` endpoint in the inventory table of docs/dev/provider-contracts.md
is either contracted (a checkmark row) or recorded as plan-gated. A plan-gated
endpoint has no contract file: a synthetic fixture would pass as a recording.
"""

import re
from pathlib import Path

from scripts.provider_contracts import load_contracts

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs/dev/provider-contracts.md"
HEADING = "## FMP endpoint inventory"
PLAN_GATED = {
    "profile-bulk",
    "institutional-ownership/symbol-positions-summary",
    "etf/holdings",
}


def inventory_rows() -> dict[str, str]:
    text = DOC.read_text(encoding="utf-8")
    section = text[text.index(HEADING) :]
    section = section[: section.index("\n## ", 1)]
    rows = {}
    for line in section.splitlines():
        match = re.match(r"\| `([^`]+)`[^|]*\| ([^|]+) \|", line)
        if match and not match.group(1).startswith("/stable"):
            rows[match.group(1)] = match.group(2).strip()
    return rows


def _table_lines() -> list[str]:
    text = DOC.read_text(encoding="utf-8")
    section = text[text.index(HEADING) :]
    section = section[: section.index("\n## ", 1)]
    return [line for line in section.splitlines() if line.startswith("|")]


def test_inventory_is_parsed():
    rows = inventory_rows()
    assert "profile" in rows and "commitment-of-traders-report" in rows
    # Every table row must parse; a row the regex skips would escape the checks below.
    body = [line for line in _table_lines() if not line.startswith("|---")][1:]
    assert len(rows) == len(body)


def test_no_inventory_row_is_unresolved():
    rows = inventory_rows()
    assert [path for path, status in rows.items() if status.startswith("❌")] == []
    assert all(status.startswith(("✅", "⛔")) for status in rows.values())


def test_plan_gated_rows_match_the_recorded_decision():
    rows = inventory_rows()
    assert {p for p, s in rows.items() if s.startswith("⛔")} == PLAN_GATED


def test_plan_gated_endpoints_have_no_contract():
    paths = {c.endpoint_path for c in load_contracts(ROOT).values() if c.provider == "fmp"}
    assert not {f"/stable/{p}" for p in PLAN_GATED} & paths


def test_contracted_cot_row_points_at_an_existing_contract():
    status = inventory_rows()["commitment-of-traders-report"]
    assert status.startswith("✅")
    assert (ROOT / "config/provider-contracts/fmp/commitment-of-traders-report.v1.json").is_file()
