"""Operator-sequence precheck and assemble gate for manage_run_state (issue #344)."""

from __future__ import annotations

import json
import sys
from copy import deepcopy
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import manage_run_state as RUN_STATE

ASSETS = SCRIPTS_DIR.parent / "assets"
EXAMPLE = json.loads((ASSETS / "candidate-input.example.json").read_text(encoding="utf-8"))
MARKET_CONTEXT = json.loads((ASSETS / "market-context.example.json").read_text(encoding="utf-8"))
GLOBAL_SOURCES = json.loads((ASSETS / "global-sources.example.json").read_text(encoding="utf-8"))
FMP_SOURCE_ID = "fmp-key-metrics-ttm-2026-08-22"
SELECTED = ("ACME", "CYCLE", "STALE")


def _selected_candidates() -> list[dict]:
    return [deepcopy(row) for row in EXAMPLE["candidates"] if row["identity"]["symbol"] in SELECTED]


def _write_json(path: Path, value) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def _init(
    run: Path,
    *,
    market_context: dict | None = None,
    global_sources: list | None = None,
    analysis_as_of: str | None = None,
) -> int:
    market = MARKET_CONTEXT if market_context is None else market_context
    sources = GLOBAL_SOURCES if global_sources is None else global_sources
    market_path = _write_json(run.parent / "market-context.json", market)
    sources_path = _write_json(run.parent / "global-sources.json", sources)
    return RUN_STATE.main(
        [
            "init",
            "--run-dir",
            str(run),
            "--analysis-as-of",
            analysis_as_of or EXAMPLE["analysis_as_of"],
            "--price-as-of",
            EXAMPLE["price_basis"]["as_of"],
            "--session",
            "regular_close",
            "--price-source-id",
            "quote-20260821",
            "--config",
            str(ASSETS / "screening-config.example.json"),
            "--market-context",
            str(market_path),
            "--global-sources",
            str(sources_path),
        ]
    )


def _attach(run: Path) -> int:
    return RUN_STATE.main(
        [
            "set-screening-audit",
            "--run-dir",
            str(run),
            "--audit",
            str(ASSETS / "broad-screen-audit.example.json"),
            "--universe-artifact",
            str(ASSETS / "universe-audit-results.example.jsonl"),
            "--candidate-artifact",
            str(ASSETS / "broad-screen-results.example.jsonl"),
        ]
    )


def _save_candidate(run: Path, candidate: dict, *, stage: str = "verified") -> int:
    path = _write_json(run.parent / f"{candidate['identity']['symbol']}.json", candidate)
    return RUN_STATE.main(
        [
            "save-candidate",
            "--run-dir",
            str(run),
            "--candidate",
            str(path),
            "--stage",
            stage,
        ]
    )


def _passing_run(tmp_path: Path) -> Path:
    run = tmp_path / "run"
    assert _init(run) == 0
    assert _attach(run) == 0
    for row in _selected_candidates():
        assert _save_candidate(run, row) == 0
    return run


def _precheck(run: Path) -> int:
    return RUN_STATE.main(["precheck", "--run-dir", str(run)])


def _assemble(run: Path, output: Path) -> int:
    return RUN_STATE.main(["assemble", "--run-dir", str(run), "--output", str(output)])


def test_passing_state_prints_summary(tmp_path, capsys):
    run = _passing_run(tmp_path)
    capsys.readouterr()
    assert _precheck(run) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["ok"] is True
    assert summary["analysis_as_of"] == EXAMPLE["analysis_as_of"]
    assert summary["global_source_count"] == len(GLOBAL_SOURCES)
    assert summary["candidate_count"] == 3


def test_market_context_as_of_after_analysis_as_of(tmp_path, capsys):
    market = deepcopy(MARKET_CONTEXT)
    market["as_of"] = "2026-08-22T15:00:00-07:00"
    run = tmp_path / "run"
    assert _init(run, market_context=market) == 0
    capsys.readouterr()
    assert _precheck(run) == 1
    assert "market_context.as_of is after analysis_as_of" in capsys.readouterr().err


@pytest.mark.parametrize("as_of", [None, "", "not-a-date", "2026-08-22T12:00:00"])
def test_market_context_as_of_must_be_tz_aware_iso(tmp_path, capsys, as_of):
    market = deepcopy(MARKET_CONTEXT)
    if as_of is None:
        market.pop("as_of", None)
    else:
        market["as_of"] = as_of
    run = tmp_path / "run"
    assert _init(run, market_context=market) == 0
    capsys.readouterr()
    assert _precheck(run) == 1
    assert "market_context.as_of" in capsys.readouterr().err


def test_naive_analysis_as_of_is_rejected(tmp_path, capsys):
    run = tmp_path / "run"
    assert _init(run, analysis_as_of="2026-08-22T14:00:00") == 0
    capsys.readouterr()
    assert _precheck(run) == 1
    assert "analysis_as_of must include a timezone" in capsys.readouterr().err


def test_missing_analysis_as_of_is_rejected():
    issues = RUN_STATE._precheck_issues({"analysis_as_of": None}, [])
    assert any("analysis_as_of is required" in issue for issue in issues)


def test_market_context_source_ids_must_resolve(tmp_path, capsys):
    market = deepcopy(MARKET_CONTEXT)
    market["source_ids"] = ["macro-fed-20260822", "unknown-source"]
    run = tmp_path / "run"
    assert _init(run, market_context=market) == 0
    capsys.readouterr()
    assert _precheck(run) == 1
    assert "market_context.source_ids must resolve to at least two sources" in (
        capsys.readouterr().err
    )


@pytest.mark.parametrize("source_ids", [["macro-fed-20260822"], None])
def test_market_context_source_ids_need_two_entries(source_ids):
    market = deepcopy(MARKET_CONTEXT)
    if source_ids is None:
        market.pop("source_ids", None)
    else:
        market["source_ids"] = source_ids
    state = {
        "analysis_as_of": EXAMPLE["analysis_as_of"],
        "market_context": market,
        "global_sources": deepcopy(GLOBAL_SOURCES),
    }
    issues = RUN_STATE._precheck_issues(state, [])
    assert "market_context.source_ids must resolve to at least two sources" in issues


def test_non_list_global_sources_is_an_error_not_a_crash(tmp_path, capsys):
    run = tmp_path / "run"
    assert _init(run) == 0
    state_path = run / "run_state.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    state["global_sources"] = {"id": "not-a-list"}
    state_path.write_text(json.dumps(state), encoding="utf-8")
    capsys.readouterr()
    assert _precheck(run) == 1
    err = capsys.readouterr().err
    assert "global_sources must be a list" in err
    assert "market_context.source_ids must resolve" not in err


def test_source_retrieved_after_analysis_as_of(tmp_path, capsys):
    sources = deepcopy(GLOBAL_SOURCES)
    sources[0]["retrieved_at"] = "2026-08-22T15:00:00-07:00"
    run = tmp_path / "run"
    assert _init(run, global_sources=sources) == 0
    capsys.readouterr()
    assert _precheck(run) == 1
    assert "was retrieved after analysis_as_of" in capsys.readouterr().err


@pytest.mark.parametrize("field", ["published_at", "data_as_of"])
def test_source_published_or_data_as_of_after_analysis_as_of(tmp_path, capsys, field):
    sources = deepcopy(GLOBAL_SOURCES)
    sources[0][field] = "2026-08-22T15:00:00-07:00"
    run = tmp_path / "run"
    assert _init(run, global_sources=sources) == 0
    capsys.readouterr()
    assert _precheck(run) == 1
    assert f".{field} is after analysis_as_of" in capsys.readouterr().err


@pytest.mark.parametrize("value", ["2026-08-22T09:00:00", "nope"])
def test_source_timestamp_must_be_tz_aware_iso(tmp_path, capsys, value):
    sources = deepcopy(GLOBAL_SOURCES)
    sources[0]["retrieved_at"] = value
    run = tmp_path / "run"
    assert _init(run, global_sources=sources) == 0
    capsys.readouterr()
    assert _precheck(run) == 1
    assert "retrieved_at" in capsys.readouterr().err


def test_missing_empty_or_non_string_optional_timestamps_are_accepted(tmp_path, capsys):
    sources = deepcopy(GLOBAL_SOURCES)
    sources[0]["published_at"] = ""
    sources[0]["data_as_of"] = None
    sources[1]["published_at"] = 123
    run = tmp_path / "run"
    assert _init(run, global_sources=sources) == 0
    capsys.readouterr()
    assert _precheck(run) == 0


@pytest.mark.parametrize("bad", ["not-an-object", {"tier": 2}, {"id": "  "}])
def test_source_entry_needs_an_object_with_id(tmp_path, capsys, bad):
    sources = deepcopy(GLOBAL_SOURCES)
    sources.append(bad)
    run = tmp_path / "run"
    assert _init(run, global_sources=sources) == 0
    capsys.readouterr()
    assert _precheck(run) == 1
    err = capsys.readouterr().err
    assert "must be an object" in err or "id is required" in err


def test_candidate_source_retrieved_after_analysis_as_of(tmp_path, capsys):
    run = tmp_path / "run"
    assert _init(run) == 0
    assert _attach(run) == 0
    for row in _selected_candidates():
        candidate = deepcopy(row)
        if candidate["identity"]["symbol"] == "ACME":
            candidate["sources"][0]["retrieved_at"] = "2026-08-22T15:00:00-07:00"
        assert _save_candidate(run, candidate) == 0
    capsys.readouterr()
    assert _precheck(run) == 1
    err = capsys.readouterr().err
    assert "candidate ACME" in err
    assert "was retrieved after analysis_as_of" in err


def test_candidate_without_sources_key_or_non_list_sources_is_accepted(tmp_path, capsys):
    run = tmp_path / "run"
    assert _init(run) == 0
    assert _attach(run) == 0
    for row in _selected_candidates():
        candidate = deepcopy(row)
        if candidate["identity"]["symbol"] == "ACME":
            candidate.pop("sources", None)
        elif candidate["identity"]["symbol"] == "CYCLE":
            candidate["sources"] = "not-a-list"
        assert _save_candidate(run, candidate) == 0
    capsys.readouterr()
    assert _precheck(run) == 0


def test_draft_candidate_without_sources_is_accepted(tmp_path, capsys):
    run = tmp_path / "run"
    assert _init(run) == 0
    assert _attach(run) == 0
    for row in _selected_candidates():
        candidate = deepcopy(row)
        stage = "verified"
        if candidate["identity"]["symbol"] == "ACME":
            candidate.pop("sources", None)
            stage = "draft"
        assert _save_candidate(run, candidate, stage=stage) == 0
    capsys.readouterr()
    assert _precheck(run) == 0


def _candidate_with_shared_source(symbol: str, source: dict) -> dict:
    for row in EXAMPLE["candidates"]:
        if row["identity"]["symbol"] == symbol:
            candidate = deepcopy(row)
            candidate.setdefault("sources", []).append(source)
            return candidate
    raise AssertionError(symbol)


def test_conflicting_shared_source_across_candidates_is_rejected(tmp_path, capsys):
    run = tmp_path / "run"
    assert _init(run) == 0
    assert _attach(run) == 0
    for row in _selected_candidates():
        candidate = deepcopy(row)
        symbol = candidate["identity"]["symbol"]
        if symbol in {"ACME", "CYCLE"}:
            candidate = _candidate_with_shared_source(
                symbol,
                {
                    "id": FMP_SOURCE_ID,
                    "kind": "market_data",
                    "tier": 2,
                    "title": f"FMP metrics {symbol}",
                    "url": f"https://example.test/fmp/{symbol}",
                    "retrieved_at": "2026-08-22T09:00:00-07:00",
                    "supports": ["roic_pct"],
                },
            )
        assert _save_candidate(run, candidate) == 0
    capsys.readouterr()
    assert _precheck(run) == 1
    err = capsys.readouterr().err
    assert FMP_SOURCE_ID in err
    assert "conflicting definitions" in err


def test_identical_shared_source_across_candidates_is_accepted(tmp_path, capsys):
    shared = {
        "id": FMP_SOURCE_ID,
        "kind": "market_data",
        "tier": 2,
        "title": "FMP metrics",
        "url": "https://example.test/fmp",
        "retrieved_at": "2026-08-22T09:00:00-07:00",
        "supports": ["roic_pct"],
    }
    run = tmp_path / "run"
    assert _init(run) == 0
    assert _attach(run) == 0
    for row in _selected_candidates():
        candidate = deepcopy(row)
        symbol = candidate["identity"]["symbol"]
        if symbol in {"ACME", "CYCLE"}:
            candidate = _candidate_with_shared_source(symbol, deepcopy(shared))
        assert _save_candidate(run, candidate) == 0
    capsys.readouterr()
    assert _precheck(run) == 0


def test_normalized_equivalent_kind_and_tier_is_accepted(tmp_path, capsys):
    first = {
        "id": FMP_SOURCE_ID,
        "kind": " Market_Data ",
        "tier": 3,
        "title": "FMP metrics",
        "url": "https://example.test/fmp",
        "retrieved_at": "2026-08-22T09:00:00-07:00",
        "supports": ["roic_pct"],
    }
    second = {**first, "kind": "market_data", "tier": 3.0}
    run = tmp_path / "run"
    assert _init(run) == 0
    assert _attach(run) == 0
    for row in _selected_candidates():
        candidate = deepcopy(row)
        symbol = candidate["identity"]["symbol"]
        if symbol == "ACME":
            candidate = _candidate_with_shared_source(symbol, first)
        elif symbol == "CYCLE":
            candidate = _candidate_with_shared_source(symbol, second)
        assert _save_candidate(run, candidate) == 0
    capsys.readouterr()
    assert _precheck(run) == 0


def test_non_equivalent_string_tier_is_a_conflict(tmp_path, capsys):
    first = {
        "id": FMP_SOURCE_ID,
        "kind": "market_data",
        "tier": 3,
        "title": "FMP metrics",
        "url": "https://example.test/fmp",
        "retrieved_at": "2026-08-22T09:00:00-07:00",
        "supports": ["roic_pct"],
    }
    second = {**first, "tier": "3"}
    run = tmp_path / "run"
    assert _init(run) == 0
    assert _attach(run) == 0
    for row in _selected_candidates():
        candidate = deepcopy(row)
        symbol = candidate["identity"]["symbol"]
        if symbol == "ACME":
            candidate = _candidate_with_shared_source(symbol, first)
        elif symbol == "CYCLE":
            candidate = _candidate_with_shared_source(symbol, second)
        assert _save_candidate(run, candidate) == 0
    capsys.readouterr()
    assert _precheck(run) == 1
    assert FMP_SOURCE_ID in capsys.readouterr().err


def test_shared_source_conflict_with_global_ledger(tmp_path, capsys):
    run = tmp_path / "run"
    assert _init(run) == 0
    assert _attach(run) == 0
    conflicting = {
        "id": "quote-20260821",
        "kind": "market_data",
        "tier": 2,
        "title": "Different quote definition",
        "url": "https://example.test/quote",
        "retrieved_at": "2026-08-22T09:00:00-07:00",
        "supports": ["price"],
    }
    for row in _selected_candidates():
        candidate = deepcopy(row)
        if candidate["identity"]["symbol"] == "ACME":
            candidate = _candidate_with_shared_source("ACME", conflicting)
        assert _save_candidate(run, candidate) == 0
    capsys.readouterr()
    assert _precheck(run) == 1
    err = capsys.readouterr().err
    assert "quote-20260821" in err
    assert "global_sources" in err


def test_conflict_within_one_candidate_ledger(tmp_path, capsys):
    run = tmp_path / "run"
    assert _init(run) == 0
    assert _attach(run) == 0
    for row in _selected_candidates():
        candidate = deepcopy(row)
        if candidate["identity"]["symbol"] == "ACME":
            candidate["sources"].append(
                {
                    "id": "acme-10q",
                    "kind": "sec_filing",
                    "tier": 1,
                    "title": "Different 10-Q definition",
                    "url": "https://www.sec.gov/Archives/edgar/data/1/2/3/",
                    "retrieved_at": "2026-08-22T09:00:00-07:00",
                    "supports": ["latest_earnings"],
                }
            )
        assert _save_candidate(run, candidate) == 0
    capsys.readouterr()
    assert _precheck(run) == 1
    err = capsys.readouterr().err
    assert "acme-10q" in err
    assert "within candidate ACME" in err


def test_missing_candidate_file_is_rejected(tmp_path, capsys):
    run = _passing_run(tmp_path)
    (run / "candidates" / "ACME.json").unlink()
    capsys.readouterr()
    assert _precheck(run) == 1
    assert "candidate checkpoint missing" in capsys.readouterr().err


def test_missing_candidate_path_metadata_is_rejected(tmp_path, capsys):
    run = _passing_run(tmp_path)
    state_path = run / "run_state.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    state["candidates"]["ACME"]["path"] = ""
    state_path.write_text(json.dumps(state), encoding="utf-8")
    capsys.readouterr()
    assert _precheck(run) == 1
    assert "has no path" in capsys.readouterr().err


def test_audit_source_ids_resolution_is_precheck_only(tmp_path, capsys):
    run = _passing_run(tmp_path)
    state_path = run / "run_state.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    state["screening_audit"]["source_ids"] = ["fictional-listing"]
    state_path.write_text(json.dumps(state), encoding="utf-8")
    capsys.readouterr()
    assert _precheck(run) == 1
    assert "screening_audit.source_ids do not resolve" in capsys.readouterr().err
    output = tmp_path / "assembled.json"
    assert _assemble(run, output) == 0
    assert output.is_file()


def test_assemble_rejects_conflicting_shared_ledger(tmp_path, capsys):
    run = tmp_path / "run"
    assert _init(run) == 0
    assert _attach(run) == 0
    for row in _selected_candidates():
        candidate = deepcopy(row)
        symbol = candidate["identity"]["symbol"]
        if symbol in {"ACME", "CYCLE"}:
            candidate = _candidate_with_shared_source(
                symbol,
                {
                    "id": FMP_SOURCE_ID,
                    "kind": "market_data",
                    "tier": 2,
                    "title": f"FMP metrics {symbol}",
                    "url": f"https://example.test/fmp/{symbol}",
                    "retrieved_at": "2026-08-22T09:00:00-07:00",
                    "supports": ["roic_pct"],
                },
            )
        assert _save_candidate(run, candidate) == 0
    output = tmp_path / "assembled.json"
    capsys.readouterr()
    assert _assemble(run, output) == 1
    assert "assemble precheck failed" in capsys.readouterr().err
    assert not output.exists()


def test_assemble_rejects_late_retrieved_candidate_source(tmp_path, capsys):
    run = tmp_path / "run"
    assert _init(run) == 0
    assert _attach(run) == 0
    for row in _selected_candidates():
        candidate = deepcopy(row)
        if candidate["identity"]["symbol"] == "ACME":
            candidate["sources"][0]["retrieved_at"] = "2026-08-22T15:00:00-07:00"
        assert _save_candidate(run, candidate) == 0
    output = tmp_path / "assembled.json"
    capsys.readouterr()
    assert _assemble(run, output) == 1
    assert "assemble precheck failed" in capsys.readouterr().err
    assert not output.exists()


def test_assemble_rejects_market_context_as_of_after_analysis_as_of(tmp_path, capsys):
    market = deepcopy(MARKET_CONTEXT)
    market["as_of"] = "2026-08-22T15:00:00-07:00"
    run = tmp_path / "run"
    assert _init(run, market_context=market) == 0
    assert _attach(run) == 0
    for row in _selected_candidates():
        assert _save_candidate(run, row) == 0
    output = tmp_path / "assembled.json"
    capsys.readouterr()
    assert _assemble(run, output) == 1
    assert "assemble precheck failed" in capsys.readouterr().err
    assert not output.exists()
