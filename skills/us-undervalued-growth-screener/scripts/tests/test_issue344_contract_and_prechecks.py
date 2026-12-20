"""Issue #344: selection-logic token, probe config knob, and run-state pre-checks."""

from __future__ import annotations

import copy
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import manage_run_state as RUN_STATE  # noqa: E402
import research_contract as CONTRACT  # noqa: E402
import run_pipeline as PIPELINE  # noqa: E402
import skill_version as VERSION  # noqa: E402
from test_checkpoint_counts import _attach, _produce  # noqa: E402

ASSETS = SCRIPTS_DIR.parent / "assets"
AS_OF = "2026-08-22T14:00:00-07:00"
AS_OF_DT = datetime(2026, 8, 22, 21, tzinfo=timezone.utc)


def _load_asset(name: str) -> dict | list:
    return json.loads((ASSETS / name).read_text(encoding="utf-8"))


def _write_json(path: Path, value: object) -> Path:
    path.write_text(json.dumps(value, indent=2), encoding="utf-8")
    return path


def _precheck_args(market_context: Path, global_sources: Path) -> list[str]:
    return [
        "precheck",
        "--analysis-as-of",
        AS_OF,
        "--market-context",
        str(market_context),
        "--global-sources",
        str(global_sources),
    ]


def _init_args(
    run_dir: Path,
    market_context: Path,
    global_sources: Path,
    *,
    force: bool = False,
) -> list[str]:
    args = [
        "init",
        "--run-dir",
        str(run_dir),
        "--analysis-as-of",
        AS_OF,
        "--price-as-of",
        "2026-08-21T16:00:00-04:00",
        "--session",
        "regular_close",
        "--price-source-id",
        "quote-20260821",
        "--config",
        str(ASSETS / "screening-config.example.json"),
        "--market-context",
        str(market_context),
        "--global-sources",
        str(global_sources),
    ]
    if force:
        args.append("--force")
    return args


def _init_run(
    run_dir: Path,
    *,
    market_context: Path | None = None,
    global_sources: Path | None = None,
    force: bool = False,
) -> int:
    return RUN_STATE.main(
        _init_args(
            run_dir,
            market_context or ASSETS / "market-context.example.json",
            global_sources or ASSETS / "global-sources.example.json",
            force=force,
        )
    )


def _fmp_entry(title: str = "Shared FMP evidence", **overrides: object) -> dict:
    entry = {
        "id": "fmp-shared-20260822",
        "tier": 3,
        "kind": "market_data",
        "title": title,
        "published_at": "2026-08-21T16:00:00-04:00",
        "retrieved_at": "2026-08-22T09:00:00-07:00",
        "url": "https://example.com/fmp-shared",
        "supports": ["identity.price"],
    }
    entry.update(overrides)
    return entry


def _global_sources_with(tmp_path: Path, entries: list[dict]) -> Path:
    sources = _load_asset("global-sources.example.json")
    sources.extend(entries)
    return _write_json(tmp_path / "global_sources_custom.json", sources)


def _save_candidate(
    run_dir: Path,
    symbol: str,
    sources: list[dict] | None = None,
    *,
    stage: str = "verified",
) -> int:
    candidate = {
        "identity": {"symbol": symbol, "company_name": f"{symbol} Corp"},
        "sources": list(sources or []),
    }
    path = _write_json(run_dir.parent / f"{symbol}-candidate.json", candidate)
    return RUN_STATE.main(
        [
            "save-candidate",
            "--run-dir",
            str(run_dir),
            "--candidate",
            str(path),
            "--stage",
            stage,
        ]
    )


def _attached_run(tmp_path: Path, *, global_sources: Path | None = None) -> Path:
    audit_path = _produce(tmp_path, eligible=True)
    run = tmp_path / "run"
    assert _init_run(run, global_sources=global_sources) == 0
    assert _attach(run, audit_path) == 0
    return run


# --- selection_logic_version -------------------------------------------------


def test_example_assets_commitment_payload_includes_logic_version() -> None:
    for name in (
        "broad-screen-audit.example.json",
        "broad-screen-shortlist.example.json",
        "candidate-input.example.json",
    ):
        data = _load_asset(name)
        plan = data.get("deep_dive_plan")
        if plan is None:
            plan = data["screening_audit"]["deep_dive_plan"]
        payload = plan["commitment_payload"]
        assert payload["selection_logic_version"] == VERSION.SELECTION_LOGIC_VERSION
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        assert plan["selected_set_sha256"] == digest


def test_importlib_fallback_exposes_selection_logic_version(tmp_path: Path) -> None:
    script = tmp_path / "load_fallback.py"
    script.write_text(
        f"""
import importlib.util
import json
import sys
from pathlib import Path

scripts = Path({str(SCRIPTS_DIR)!r})
assert importlib.util.find_spec("skill_version") is None


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, scripts / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


values = {{}}
for key, filename in (
    ("manage", "manage_run_state.py"),
    ("contract", "research_contract.py"),
    ("screen", "screen_universe.py"),
):
    module = load(f"fallback_{{key}}", filename)
    values[key] = module.SELECTION_LOGIC_VERSION
print(json.dumps(values))
""",
        encoding="utf-8",
    )
    result = subprocess.run(
        [sys.executable, "-I", str(script)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert set(json.loads(result.stdout).values()) == {VERSION.SELECTION_LOGIC_VERSION}


def test_research_contract_rejects_missing_or_wrong_selection_logic_version() -> None:
    for mutate in (
        lambda payload: payload["screening_audit"]["deep_dive_plan"]["commitment_payload"].pop(
            "selection_logic_version"
        ),
        lambda payload: payload["screening_audit"]["deep_dive_plan"]["commitment_payload"].update(
            {"selection_logic_version": "ug-selection-999"}
        ),
    ):
        payload = copy.deepcopy(_load_asset("candidate-input.example.json"))
        mutate(payload)
        _, contract = CONTRACT.validate_and_normalize_snapshot(payload, artifact_root=ASSETS)
        assert contract["valid"] is False
        reasons = [
            reason for reason in contract["review_reasons"] if "selection_logic_version" in reason
        ]
        assert len(reasons) == 1
        assert "rerun the broad screen" in reasons[0]
        assert (
            "screening_audit.deep_dive_plan.commitment_payload does not match selected set"
            not in contract["review_reasons"]
        )


def test_research_contract_rejects_raw_fmp_difference_against_global() -> None:
    payload = copy.deepcopy(_load_asset("candidate-input.example.json"))
    entry = _fmp_entry()
    payload["global_sources"].append(copy.deepcopy(entry))
    payload["candidates"][0]["sources"].append({**entry, "kind": "Market_Data"})
    _, contract = CONTRACT.validate_and_normalize_snapshot(payload, artifact_root=ASSETS)
    assert contract["valid"] is False
    assert any(
        "shared fmp-* source 'fmp-shared-20260822' differs in raw form between "
        "global_sources and candidate" in reason
        for reason in contract["review_reasons"]
    )


def test_research_contract_rejects_raw_duplicate_fmp_within_candidate_ledger() -> None:
    payload = copy.deepcopy(_load_asset("candidate-input.example.json"))
    entry = _fmp_entry()
    payload["candidates"][0]["sources"].append(copy.deepcopy(entry))
    payload["candidates"][0]["sources"].append({**entry, "kind": "Market_Data"})
    _, contract = CONTRACT.validate_and_normalize_snapshot(payload, artifact_root=ASSETS)
    assert contract["valid"] is False
    assert any(
        "candidate ACME has conflicting fmp-* source definitions for 'fmp-shared-20260822'"
        in reason
        for reason in contract["review_reasons"]
    )


def test_research_contract_rejects_cross_candidate_fmp_conflict() -> None:
    payload = copy.deepcopy(_load_asset("candidate-input.example.json"))
    entry = _fmp_entry()
    payload["candidates"][0]["sources"].append(copy.deepcopy(entry))
    payload["candidates"][1]["sources"].append({**entry, "title": "Different title"})
    _, contract = CONTRACT.validate_and_normalize_snapshot(payload, artifact_root=ASSETS)
    assert contract["valid"] is False
    assert any(
        "shared fmp-* source 'fmp-shared-20260822' differs between candidate" in reason
        for reason in contract["review_reasons"]
    )


# --- quality_probe_income_statement knob -------------------------------------


class FakeProbeClient:
    def __init__(self) -> None:
        self.api_calls_made = 0
        self.income_calls: list[str] = []

    def get_key_metrics_ttm(self, symbol: str):
        self.api_calls_made += 1
        return [{"returnOnInvestedCapitalTTM": 0.2, "freeCashFlowYieldTTM": 0.08}]

    def get_income_statement(self, symbol: str, **kwargs):
        self.income_calls.append(symbol)
        self.api_calls_made += 1
        return []


def test_income_statement_flag_defaults_true_and_validates_bool(tmp_path: Path) -> None:
    assert PIPELINE.quality_probe_income_statement_enabled({}) is True
    assert (
        PIPELINE.quality_probe_income_statement_enabled({"quality_probe_income_statement": False})
        is False
    )
    for value in ("false", 1, None):
        with pytest.raises(ValueError, match="must be a boolean"):
            PIPELINE.quality_probe_income_statement_enabled(
                {"quality_probe_income_statement": value}
            )
    example = _load_asset("claude-code-config.example.json")
    assert example["quality_probe_income_statement"] is True
    bad = _write_json(tmp_path / "config.json", {"quality_probe_income_statement": "false"})
    with pytest.raises(ValueError, match="must be a boolean"):
        PIPELINE.load_config(bad)


def test_probe_reserve_helpers_and_effective_seed_limit() -> None:
    assert PIPELINE.quality_probe_reserve_calls(35) == 70
    assert PIPELINE.quality_probe_reserve_calls(35, False) == 35
    common = {
        "quality_probe_limit": 35,
        "exact_liquidity_limit": 40,
        "candidate_packet_reserve_calls": 30,
        "retry_reserve_calls": 25,
    }
    assert (
        PIPELINE.reserved_call_budget(**common)
        - PIPELINE.reserved_call_budget(**common, include_income_statement=False)
        == 35
    )
    limit_args = {
        "pre_enrichment_limit": 250,
        "seed_limit_cap": 250,
        "max_api_calls": 350,
        "api_calls_made": 0,
        "quality_probe_limit": 35,
        "exact_liquidity_limit": 40,
        "candidate_packet_reserve_calls": 30,
        "retry_reserve_calls": 25,
    }
    assert PIPELINE.compute_effective_seed_limit(**limit_args) == 185
    assert (
        PIPELINE.compute_effective_seed_limit(**limit_args, include_income_statement=False) == 220
    )


def test_apply_quality_probe_skips_income_statement_and_preserves_provider_actual() -> None:
    client = FakeProbeClient()
    rows = [
        {"symbol": "AAA", "market_cap": 1_000_000_000},
        {
            "symbol": "BBB",
            "market_cap": 1_000_000_000,
            "latest_actual_eps": 1.5,
            "latest_actual_verified": True,
            "latest_actual_basis": "provider_marked_actual",
            "latest_actual_source_ids": ["provider-source"],
            "fy1_eps_below_latest_actual": False,
            "eps_growth_actual_to_fy3_pct": 10.0,
        },
    ]
    output, audit = PIPELINE.apply_quality_probe(
        client,
        rows,
        target_symbols=["AAA", "BBB"],
        source_id="fmp-key-metrics-ttm-2026-08-29",
        analysis_as_of=AS_OF_DT,
        actual_source_id="fmp-income-statement-annual-2026-08-29",
        include_income_statement=False,
    )
    by_symbol = {row["symbol"]: row for row in output}
    assert client.income_calls == []
    assert audit["actual_eps_calls"] == 0
    assert audit["calls_used"] == 2
    assert audit["income_statement_configured"] is False
    assert audit["income_statement_effective"] is False
    assert by_symbol["AAA"]["quality_probe_resolved"] is True
    assert by_symbol["AAA"].get("latest_actual_verified") is not True
    assert by_symbol["BBB"]["latest_actual_verified"] is True
    assert by_symbol["BBB"]["latest_actual_eps"] == 1.5


def test_apply_quality_probe_default_still_calls_income_statement() -> None:
    client = FakeProbeClient()
    rows = [{"symbol": "AAA", "market_cap": 1_000_000_000}]
    _, audit = PIPELINE.apply_quality_probe(
        client,
        rows,
        target_symbols=["AAA"],
        source_id="fmp-key-metrics-ttm-2026-08-29",
        analysis_as_of=AS_OF_DT,
        actual_source_id="fmp-income-statement-annual-2026-08-29",
    )
    assert client.income_calls == ["AAA"]
    assert audit["actual_eps_calls"] == 1
    assert audit["calls_used"] == 2
    assert audit["income_statement_configured"] is True
    assert audit["income_statement_effective"] is True


def test_discover_pipeline_forwards_income_statement_flag(tmp_path: Path) -> None:
    from test_claude_code_pipeline import PIPELINE as CP_PIPELINE
    from test_claude_code_pipeline import FakePipelineClient

    class NoIncomeClient(FakePipelineClient):
        def __init__(self) -> None:
            super().__init__()
            self.income_calls = 0

        def get_income_statement(self, symbol, **kwargs):
            self.income_calls += 1
            raise AssertionError("income statement must not be called")

    client = NoIncomeClient()
    cfg = CP_PIPELINE.load_config(None)
    cfg.update(
        {
            "company_screener_limit": 100,
            "pre_enrichment_limit": 20,
            "exact_liquidity_limit": 20,
            "provider_prefilter_pool_size": 12,
            "provider_prefilter_minimum_pool": 8,
            "provider_prefilter_per_lane": 4,
            "max_deep_dive_candidates": 3,
            "bulk_estimate_minimum_coverage_pct": 10.0,
            "quality_probe_income_statement": False,
        }
    )
    output = tmp_path / "run-direct"
    CP_PIPELINE.execute_pipeline(
        client,
        cfg,
        analysis_as_of=datetime(2026, 8, 29, 17, tzinfo=timezone.utc),
        output_dir=output,
        include_packets=False,
    )
    audit = json.loads((output / "audit/quality-probe-audit.json").read_text(encoding="utf-8"))
    assert client.income_calls == 0
    assert audit["income_statement_configured"] is False
    assert audit["income_statement_effective"] is False
    assert audit["actual_eps_calls"] == 0


def test_bounded_seed_audit_reserves_one_call_per_probe_when_disabled(tmp_path: Path) -> None:
    from test_claude_code_pipeline import PIPELINE as CP_PIPELINE
    from test_claude_code_pipeline import FakePipelineClient

    class BoundedClient(FakePipelineClient):
        def get_analyst_estimates(self, symbol, *, period="annual", limit=6):
            return [
                next(
                    row
                    for row in self.get_bulk_dataset("analyst-estimates-bulk", year=year)
                    if row["symbol"] == symbol
                )
                for year in range(2026, 2029)
            ]

    client = BoundedClient()
    template = list(client.symbol_rows.values())
    client.symbol_rows = {
        f"B{i:02d}": dict(template[i % 12], symbol=f"B{i:02d}") for i in range(36)
    }
    cfg = CP_PIPELINE.load_config(None)
    cfg["bulk_endpoints"]["analyst_estimates"] = None
    cfg.update(pre_enrichment_limit=20, provider_prefilter_minimum_pool=3)
    cfg["quality_probe_income_statement"] = False
    output = tmp_path / "bounded"
    CP_PIPELINE.execute_pipeline(
        client,
        cfg,
        analysis_as_of=datetime(2026, 8, 29, 17, tzinfo=timezone.utc),
        output_dir=output,
        include_packets=False,
    )
    seed_audit = json.loads((output / "audit/seed-audit.json").read_text(encoding="utf-8"))
    expected = CP_PIPELINE.reserved_call_budget(
        quality_probe_limit=int(cfg["quality_probe_limit"]),
        exact_liquidity_limit=int(cfg["exact_liquidity_limit"]),
        candidate_packet_reserve_calls=int(cfg["candidate_packet_reserve_calls"]),
        retry_reserve_calls=int(cfg["retry_reserve_calls"]),
        include_income_statement=False,
    )
    assert seed_audit["reserved_calls"] == expected


def test_snapshot_path_honors_income_statement_flag(tmp_path: Path) -> None:
    from test_snapshot_screening import PIPELINE as SNAP_PIPELINE
    from test_snapshot_screening import FakeScreenClient, _build_snapshot

    now = datetime(2026, 8, 29, 17, tzinfo=timezone.utc)
    snapshot = _build_snapshot(tmp_path, now=now)
    cfg = SNAP_PIPELINE.load_config(None)
    cfg["quality_probe_income_statement"] = False
    prepared = SNAP_PIPELINE.prepare_screen_full_snapshot(
        snapshot, analysis_as_of=now, screening_started_at=now, config=cfg
    )

    class IncomeClient(FakeScreenClient):
        def __init__(self) -> None:
            super().__init__()
            self.income_calls = 0

        def get_income_statement(self, symbol, **kwargs):
            self.income_calls += 1
            raise AssertionError("income statement must not be called")

    client = IncomeClient()
    output = tmp_path / "run"
    SNAP_PIPELINE.execute_screen_full_snapshot(
        client,
        cfg,
        analysis_as_of=now,
        output_dir=output,
        include_packets=False,
        prepared_snapshot=prepared,
    )
    audit = json.loads((output / "audit/quality-probe-audit.json").read_text(encoding="utf-8"))
    assert client.income_calls == 0
    assert audit["income_statement_configured"] is False
    assert audit["income_statement_effective"] is False


# --- manage_run_state pre-checks ---------------------------------------------


def test_precheck_accepts_example_assets(capsys) -> None:
    rc = RUN_STATE.main(
        _precheck_args(
            ASSETS / "market-context.example.json",
            ASSETS / "global-sources.example.json",
        )
    )
    assert rc == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary == {
        "ok": True,
        "analysis_as_of": AS_OF,
        "market_context_as_of": "2026-08-22T12:00:00-07:00",
        "global_sources_checked": 6,
    }


def test_precheck_reports_all_temporal_and_resolution_violations(tmp_path: Path, capsys) -> None:
    sources = _load_asset("global-sources.example.json")
    sources[0]["retrieved_at"] = "2026-08-23T09:00:00-07:00"
    sources[1]["published_at"] = "2026-08-23T09:00:00-07:00"
    sources[2]["data_as_of"] = "2026-08-23T09:00:00-07:00"
    market_context = _load_asset("market-context.example.json")
    market_context["as_of"] = "2026-08-23T12:00:00-07:00"
    market_context["source_ids"] = [sources[0]["id"], "missing-source-id"]
    mc_path = _write_json(tmp_path / "market_context.json", market_context)
    gs_path = _write_json(tmp_path / "global_sources.json", sources)

    assert RUN_STATE.main(_precheck_args(mc_path, gs_path)) == 1
    err = capsys.readouterr().err
    assert "source 'quote-20260821'.retrieved_at is after analysis_as_of" in err
    assert "source 'macro-fed-20260822'.published_at is after analysis_as_of" in err
    assert "source 'macro-treasury-20260822'.data_as_of is after analysis_as_of" in err
    assert "market_context.as_of is after analysis_as_of" in err
    assert "do not resolve in global_sources: missing-source-id" in err


def test_precheck_rejects_missing_and_naive_timestamps_and_accepts_z(
    tmp_path: Path, capsys
) -> None:
    sources = _load_asset("global-sources.example.json")
    sources[0]["retrieved_at"] = "2026-08-22T09:00:00"
    del sources[1]["retrieved_at"]
    gs_path = _write_json(tmp_path / "global_sources_bad.json", sources)
    assert RUN_STATE.main(_precheck_args(ASSETS / "market-context.example.json", gs_path)) == 1
    err = capsys.readouterr().err
    assert "must include a timezone" in err
    assert "is required" in err

    sources = _load_asset("global-sources.example.json")
    sources[0]["retrieved_at"] = "2026-08-22T16:00:00Z"
    gs_path = _write_json(tmp_path / "global_sources_z.json", sources)
    assert RUN_STATE.main(_precheck_args(ASSETS / "market-context.example.json", gs_path)) == 0


def test_precheck_rejects_malformed_and_wrong_shapes(tmp_path: Path, capsys) -> None:
    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not json", encoding="utf-8")
    assert RUN_STATE.main(_precheck_args(ASSETS / "market-context.example.json", bad_json)) == 1
    assert "invalid JSON" in capsys.readouterr().err

    list_context = _write_json(tmp_path / "context_list.json", [])
    assert RUN_STATE.main(_precheck_args(list_context, ASSETS / "global-sources.example.json")) == 1
    assert "market_context must be a JSON object" in capsys.readouterr().err

    object_sources = _write_json(tmp_path / "sources_object.json", {})
    assert (
        RUN_STATE.main(_precheck_args(ASSETS / "market-context.example.json", object_sources)) == 1
    )
    assert "global_sources must be a JSON array" in capsys.readouterr().err


def test_precheck_rejects_naive_analysis_as_of_and_invalid_source_ids() -> None:
    market_context = _load_asset("market-context.example.json")
    global_sources = _load_asset("global-sources.example.json")
    errors = RUN_STATE._precheck_temporal("2026-08-22T14:00:00", market_context, global_sources)
    assert any("analysis_as_of must include a timezone" in error for error in errors)

    bad_list = copy.deepcopy(market_context)
    bad_list["source_ids"] = "not-a-list"
    errors = RUN_STATE._precheck_temporal(AS_OF, bad_list, global_sources)
    assert any("must be an array of source IDs" in error for error in errors)

    too_few = copy.deepcopy(market_context)
    too_few["source_ids"] = [global_sources[0]["id"]]
    errors = RUN_STATE._precheck_temporal(AS_OF, too_few, global_sources)
    assert any("at least two global source IDs" in error for error in errors)


def test_precheck_rejects_duplicate_conflicting_fmp_source_in_global_ledger(
    tmp_path: Path, capsys
) -> None:
    gs_path = _global_sources_with(tmp_path, [_fmp_entry("A"), _fmp_entry("B")])
    assert RUN_STATE.main(_precheck_args(ASSETS / "market-context.example.json", gs_path)) == 1
    assert (
        "global_sources has conflicting fmp-* source definitions for 'fmp-shared-20260822'"
        in capsys.readouterr().err
    )


def test_init_rejects_future_timestamp_without_creating_run_dir(tmp_path: Path, capsys) -> None:
    sources = _load_asset("global-sources.example.json")
    sources[0]["retrieved_at"] = "2026-08-23T09:00:00-07:00"
    gs_path = _write_json(tmp_path / "global_sources.json", sources)
    run = tmp_path / "run"
    assert _init_run(run, global_sources=gs_path) == 1
    assert not run.exists()
    assert "pre-check failed" in capsys.readouterr().err


def test_init_force_with_future_timestamp_leaves_prior_state(tmp_path: Path, capsys) -> None:
    run = tmp_path / "run"
    assert _init_run(run) == 0
    state_path = run / "run_state.json"
    before = state_path.read_bytes()
    sources = _load_asset("global-sources.example.json")
    sources[0]["retrieved_at"] = "2026-08-23T09:00:00-07:00"
    gs_path = _write_json(tmp_path / "global_sources.json", sources)
    assert _init_run(run, global_sources=gs_path, force=True) == 1
    assert state_path.read_bytes() == before
    assert "pre-check failed" in capsys.readouterr().err


def test_attach_rejects_stored_future_timestamp(tmp_path: Path, capsys) -> None:
    audit_path = _produce(tmp_path, eligible=True)
    run = tmp_path / "run"
    assert _init_run(run) == 0
    state_path = run / "run_state.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    state["market_context"]["as_of"] = "2026-08-23T12:00:00-07:00"
    state_path.write_text(json.dumps(state), encoding="utf-8")
    before = state_path.read_bytes()
    assert _attach(run, audit_path) == 1
    assert "market_context.as_of is after analysis_as_of" in capsys.readouterr().err
    assert state_path.read_bytes() == before


def test_assemble_rejects_stored_future_timestamp_without_writing(tmp_path: Path, capsys) -> None:
    run = _attached_run(tmp_path)
    assert _save_candidate(run, "AAA") == 0
    assert _save_candidate(run, "BBB") == 0
    state_path = run / "run_state.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    state["market_context"]["as_of"] = "2026-08-23T12:00:00-07:00"
    state_path.write_text(json.dumps(state), encoding="utf-8")
    output = tmp_path / "final.json"
    assert RUN_STATE.main(["assemble", "--run-dir", str(run), "--output", str(output)]) == 1
    assert not output.exists()
    assert "market_context.as_of is after analysis_as_of" in capsys.readouterr().err


def test_save_candidate_rejects_conflicting_fmp_source_against_global(
    tmp_path: Path, capsys
) -> None:
    audit_path = _produce(tmp_path, eligible=True)
    gs_path = _global_sources_with(tmp_path, [_fmp_entry("Shared")])
    run = tmp_path / "run"
    assert _init_run(run, global_sources=gs_path) == 0
    assert _attach(run, audit_path) == 0
    assert _save_candidate(run, "AAA", [_fmp_entry("Different")]) == 1
    assert (
        "shared fmp-* source 'fmp-shared-20260822' differs between global_sources and candidate AAA"
        in capsys.readouterr().err
    )
    assert not (run / "candidates" / "AAA.json").exists()
    assert _save_candidate(run, "AAA", [_fmp_entry("Shared")]) == 0


def test_save_candidate_rejects_conflict_between_candidates_and_allows_correction(
    tmp_path: Path, capsys
) -> None:
    run = _attached_run(tmp_path)
    assert _save_candidate(run, "AAA", [_fmp_entry("A")]) == 0
    assert _save_candidate(run, "BBB", [_fmp_entry("B")]) == 1
    assert (
        "shared fmp-* source 'fmp-shared-20260822' differs between candidate BBB and candidate AAA"
        in capsys.readouterr().err
    )
    assert not (run / "candidates" / "BBB.json").exists()
    assert _save_candidate(run, "AAA", [_fmp_entry("A2")]) == 0


def test_save_candidate_rejects_duplicate_conflicting_fmp_within_one_ledger(
    tmp_path: Path, capsys
) -> None:
    run = _attached_run(tmp_path)
    assert _save_candidate(run, "AAA", [_fmp_entry("A"), _fmp_entry("B")]) == 1
    assert (
        "candidate AAA has conflicting fmp-* source definitions for 'fmp-shared-20260822'"
        in capsys.readouterr().err
    )
    assert not (run / "candidates" / "AAA.json").exists()


def test_save_candidate_ignores_non_fmp_ids_and_accepts_key_order_difference(
    tmp_path: Path,
) -> None:
    run = _attached_run(tmp_path)
    custom_a = {"id": "custom-shared", "title": "A", "supports": ["identity.price"]}
    custom_b = {"supports": ["identity.price"], "title": "B", "id": "custom-shared"}
    assert _save_candidate(run, "AAA", [custom_a]) == 0
    assert _save_candidate(run, "BBB", [custom_b]) == 0

    entry_a = _fmp_entry("Same")
    entry_b = {key: entry_a[key] for key in reversed(list(entry_a))}
    second = tmp_path / "second"
    second.mkdir()
    run2 = _attached_run(second)
    assert _save_candidate(run2, "AAA", [entry_a]) == 0
    assert _save_candidate(run2, "BBB", [entry_b]) == 0


def test_assemble_rejects_fmp_conflict_with_global_ledger(tmp_path: Path, capsys) -> None:
    audit_path = _produce(tmp_path, eligible=True)
    gs_path = _global_sources_with(tmp_path, [_fmp_entry("Shared")])
    run = tmp_path / "run"
    assert _init_run(run, global_sources=gs_path) == 0
    assert _attach(run, audit_path) == 0
    assert _save_candidate(run, "AAA", [_fmp_entry("Shared")]) == 0
    candidate_path = run / "candidates" / "AAA.json"
    candidate = json.loads(candidate_path.read_text(encoding="utf-8"))
    candidate["sources"][0]["title"] = "Changed on disk"
    candidate_path.write_text(json.dumps(candidate), encoding="utf-8")
    output = tmp_path / "final.json"
    assert RUN_STATE.main(["assemble", "--run-dir", str(run), "--output", str(output)]) == 1
    assert not output.exists()
    assert (
        "shared fmp-* source 'fmp-shared-20260822' differs between global_sources and candidate AAA"
        in capsys.readouterr().err
    )


def test_assemble_rejects_fmp_conflict_across_stored_candidates(tmp_path: Path, capsys) -> None:
    run = _attached_run(tmp_path)
    assert _save_candidate(run, "AAA", [_fmp_entry("Same")]) == 0
    assert _save_candidate(run, "BBB", [_fmp_entry("Same")]) == 0
    candidate_path = run / "candidates" / "BBB.json"
    candidate = json.loads(candidate_path.read_text(encoding="utf-8"))
    candidate["sources"][0]["title"] = "Changed on disk"
    candidate_path.write_text(json.dumps(candidate), encoding="utf-8")
    output = tmp_path / "final.json"
    assert RUN_STATE.main(["assemble", "--run-dir", str(run), "--output", str(output)]) == 1
    assert not output.exists()
    assert "shared fmp-* source 'fmp-shared-20260822' differs" in capsys.readouterr().err


# --- temporal parity with research_contract ----------------------------------


def test_temporal_precheck_matches_research_contract_verdicts() -> None:
    base_sources = _load_asset("global-sources.example.json")
    base_context = _load_asset("market-context.example.json")
    config = {"max_market_context_age_days": 14}

    def verdicts(sources, context):
        precheck = RUN_STATE._precheck_temporal(AS_OF, context, sources)
        global_index, _, _, source_review = CONTRACT.validate_source_ledger(sources, [], AS_OF_DT)
        _, market_valid, _, market_review = CONTRACT.validate_market_context(
            context, global_index, AS_OF_DT, config
        )
        return bool(precheck), bool(source_review or market_review), market_valid

    assert verdicts(base_sources, base_context) == (False, False, True)

    future_retrieved = copy.deepcopy(base_sources)
    future_retrieved[0]["retrieved_at"] = "2026-08-23T09:00:00-07:00"
    assert verdicts(future_retrieved, base_context)[:2] == (True, True)

    missing_retrieved = copy.deepcopy(base_sources)
    del missing_retrieved[0]["retrieved_at"]
    assert verdicts(missing_retrieved, base_context)[:2] == (True, True)

    naive_retrieved = copy.deepcopy(base_sources)
    naive_retrieved[0]["retrieved_at"] = "2026-08-22T09:00:00"
    assert verdicts(naive_retrieved, base_context)[:2] == (True, True)

    future_published = copy.deepcopy(base_sources)
    future_published[0]["published_at"] = "2026-08-23T09:00:00-07:00"
    assert verdicts(future_published, base_context)[:2] == (True, True)

    future_data_as_of = copy.deepcopy(base_sources)
    future_data_as_of[0]["data_as_of"] = "2026-08-23T09:00:00-07:00"
    assert verdicts(future_data_as_of, base_context)[:2] == (True, True)

    future_context = copy.deepcopy(base_context)
    future_context["as_of"] = "2026-08-23T12:00:00-07:00"
    assert verdicts(base_sources, future_context)[:2] == (True, True)

    unresolved_context = copy.deepcopy(base_context)
    unresolved_context["source_ids"] = [base_sources[0]["id"], "missing-source-id"]
    assert verdicts(base_sources, unresolved_context)[:2] == (True, True)


@pytest.mark.parametrize("version", [None, "ug-selection-stale"])
def test_stale_checkpoint_blocks_resume_without_writes(tmp_path, capsys, version):
    run = _attached_run(tmp_path)
    for symbol in ("AAA", "BBB"):
        assert _save_candidate(run, symbol) == 0
    path = run / "run_state.json"
    state = json.loads(path.read_text(encoding="utf-8"))
    plan = state["screening_audit"]["deep_dive_plan"]
    payload = plan["commitment_payload"]
    if version is None:
        del payload["selection_logic_version"]
    else:
        payload["selection_logic_version"] = version
    plan["selected_set_sha256"] = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    _write_json(path, state)

    def contents():
        return {p: p.read_bytes() for p in run.rglob("*") if p.is_file()}

    before = contents()
    output = tmp_path / "invalid.json"
    capsys.readouterr()
    assert _save_candidate(run, "AAA", [_fmp_entry()]) == 1
    assert "rerun the broad screen" in capsys.readouterr().err
    for args in (
        ["set-status", "--run-dir", str(run), "complete"],
        ["assemble", "--run-dir", str(run), "--output", str(output)],
    ):
        assert RUN_STATE.main(args) == 1
        assert "selection_logic_version" in capsys.readouterr().err
    assert not output.exists()
    assert contents() == before


def test_source_minimum_counts_distinct_ids(tmp_path, capsys):
    context = _load_asset("market-context.example.json")
    sources = _load_asset("global-sources.example.json")
    context["source_ids"] = [context["source_ids"][0]] * 2
    path = _write_json(tmp_path / "duplicate.json", context)
    assert RUN_STATE.main(_precheck_args(path, ASSETS / "global-sources.example.json")) == 1
    assert "at least two global source IDs" in capsys.readouterr().err
    assert _init_run(tmp_path / "run", market_context=path) == 1
    assert not (tmp_path / "run").exists()
    index, _, _, _ = CONTRACT.validate_source_ledger(sources, [], AS_OF_DT)
    _, valid, _, review = CONTRACT.validate_market_context(context, index, AS_OF_DT, {})
    assert not valid
    assert any("market_context.source_ids" in message for message in review)


def test_stale_checkpoint_can_replace_audit_before_verification(tmp_path):
    run = _attached_run(tmp_path)
    path = run / "run_state.json"
    state = json.loads(path.read_text(encoding="utf-8"))
    del state["screening_audit"]["deep_dive_plan"]["commitment_payload"]["selection_logic_version"]
    _write_json(path, state)
    assert _attach(run, tmp_path / "screen" / "broad-screen-audit.json") == 0
    assert _save_candidate(run, "AAA") == 0
