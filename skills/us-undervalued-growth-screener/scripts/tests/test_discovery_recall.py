"""Offline recall over a compact recorded fixture and both real discovery writers."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).parent / "fixtures" / "discovery-recall"
GOLD = SCRIPTS.parent / "assets" / "discovery-gold-v1.yaml"
AS_OF = datetime(2026, 8, 29, 17, tzinfo=timezone.utc)


def _cli(run, gold=GOLD, *, code=0):
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "discovery_recall.py"),
            "--gold-set",
            str(gold),
            "--run-dir",
            str(run),
        ],
        text=True,
        capture_output=True,
    )
    assert result.returncode == code, result.stderr
    if code == 1:
        assert not result.stdout and result.stderr and "Traceback" not in result.stderr
        return result.stderr
    return json.loads(result.stdout)


def _historical(path, symbols, day="2026-08-29"):
    gold = path / "dated.yaml"
    gold.write_text(
        "version: test-v1\nkind: historical\nsymbols:\n"
        + "".join(f"  - {{symbol: {s}, as_of: '{day}', source: archived-case}}\n" for s in symbols)
    )
    return gold


def _recorded_run(tmp_path):
    """Complete the two recorded audit templates only inside the temporary run."""
    run = shutil.copytree(FIXTURE, tmp_path / "run")
    folder = run / "audit"
    symbols = "DECK EXEL NBIX CART EXLS ADMA SFM TSN".split()

    def digest(name, expected):
        raw = (folder / name).read_bytes()
        # Detect deleted, duplicated or reordered records before binding the files.
        assert [json.loads(line)["symbol"] for line in raw.splitlines()] == expected
        return hashlib.sha256(raw).hexdigest()

    provider_path = folder / "provider-prefilter-audit.json"
    provider = json.loads(provider_path.read_text())
    provider["artifact_sha256"] = digest("provider-prefilter-pool.jsonl", symbols[:4])
    provider["enriched_estimates_sha256"] = digest("enriched-estimates.jsonl", symbols[:6])
    provider_path.write_text(json.dumps(provider))

    path = folder / "broad-screen-audit.json"
    audit = json.loads(path.read_text())
    audit["candidate_pool"]["generation_audit"] = provider
    audit["candidate_pool"]["artifact_sha256"] = digest("broad-screen-results.jsonl", symbols[:4])
    audit["universe"]["artifact_sha256"] = digest("universe-audit-results.jsonl", symbols)
    plan = audit["deep_dive_plan"]
    payload = json.dumps(plan["commitment_payload"], sort_keys=True, separators=(",", ":"))
    plan["selected_set_sha256"] = hashlib.sha256(payload.encode()).hexdigest()
    path.write_text(json.dumps(audit))
    return run


def test_recorded_run_reports_missing_attempts_and_lanes(tmp_path):
    report = _cli(_recorded_run(tmp_path))
    assert report["gold_kind"] == "synthetic"
    assert report["eligible_count"] == 8
    assert report["recall_at_30"] == report["recall_at_50"] == 4 / 8
    assert report["false_exclusion_rate"] == 1 / 5
    assert report["lane_coverage"]["high_growth_exception"] == 2
    assert sum(report["lane_coverage"].values()) == 5  # Multi-lane DECK.
    rows = {row["symbol"]: row for row in report["symbols"]}
    assert rows["DECK"]["deep_dive"] and rows["DECK"]["pool_rank"] == 1
    assert rows["CART"]["top_30"] and not rows["CART"]["deep_dive"]
    assert rows["EXLS"]["false_exclusion"] and not rows["EXLS"]["provider_pool"]
    assert rows["ADMA"]["valid_estimate"] is False and not rows["ADMA"]["false_exclusion"]
    assert rows["SFM"]["seeded"] is False and rows["SFM"]["valid_estimate"] is None
    assert rows["DOCS"]["listed"] is False
    assert rows["TSN"]["status"] == "after_gold_as_of" and "pool_rank" not in rows["TSN"]


def test_later_audit_generation_disqualifies_backdated_screen(tmp_path):
    # Analysis date is still August 29 UTC, but the screen finished on August 30 UTC.
    run = _recorded_run(tmp_path)
    path = run / "audit/broad-screen-audit.json"
    audit = json.loads(path.read_text())
    audit["generated_at"] = "2026-08-29T23:30:00-04:00"
    path.write_text(json.dumps(audit))
    result = _cli(run, _historical(tmp_path, ["DECK"]), code=3)
    assert result["eligible_count"] == 0
    assert result["recall_at_30"] is result["false_exclusion_rate"] is None
    assert result["symbols"][0]["status"] == "after_gold_as_of"


@pytest.mark.parametrize(
    "rows",
    [
        "[]",
        "[{symbol: DECK}]",
        "[{symbol: DECK, as_of: 2026-02-30}]",
        "[{symbol: DECK, as_of: 2026-08-29}, {symbol: DECK, as_of: 2026-08-30}]",
        "[{symbol: DECK, as_of: 2026-08-29, as_of: 2026-08-30}]",
        "[{symbol: null, as_of: 2026-08-29}]",
    ],
)
def test_bad_gold_fails_closed(tmp_path, rows):
    gold = tmp_path / "bad.yaml"
    gold.write_text(f"version: v1\nkind: synthetic\nsymbols: {rows}\n")
    _cli(_recorded_run(tmp_path), gold, code=1)


@pytest.mark.parametrize(
    "field,value",
    [
        ("selected_symbols", ["CART"]),
        ("analysis_as_of", "2026-08-29T00:00:00"),
        ("estimate_seed_count", 7),
        ("valid_estimate_count", 4),
        ("status", "incomplete"),
        ("status", "no_candidates_in_marketwide_snapshot"),
        ("status", "no_candidates_in_scoped_pool"),
        ("enrichment_queue_count", 4),
        ("quality_probe_count", 0),
        ("estimate_acquisition_mode", "unknown"),
        ("ranking_scope", "final_marketwide"),
    ],
)
def test_inconsistent_run_is_not_scored(tmp_path, field, value):
    run = _recorded_run(tmp_path)
    path = run / "run-summary.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), field: value}))
    _cli(run, code=1)


@pytest.mark.parametrize(
    "name",
    [
        "provider-prefilter-pool.jsonl",
        "enriched-estimates.jsonl",
        "broad-screen-results.jsonl",
        "universe-audit-results.jsonl",
    ],
)
def test_changed_artifacts_fail_closed(tmp_path, name):
    run = _recorded_run(tmp_path)
    path = run / "audit" / name
    path.write_bytes(path.read_bytes() + b"\n")
    _cli(run, code=1)


@pytest.mark.parametrize("change", ["duplicate", "lane", "score", "order", "future_estimate"])
def test_bad_pool_rejected_even_after_rehashing(tmp_path, change):
    run = _recorded_run(tmp_path)
    path = run / "audit/provider-prefilter-pool.jsonl"
    rows = list(map(json.loads, path.read_text().splitlines()))
    if change == "duplicate":
        rows[1] = rows[0]
    elif change == "lane":
        rows[0]["provider_prefilter_lanes"] = ["made-up"]
    elif change == "score":
        rows[0]["provider_prefilter_best_score"] = True
    elif change == "future_estimate":
        rows[0]["forward_estimate_as_of"] = "2027-01-01T00:00:00+00:00"
    else:
        rows.reverse()
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    for filename in ("provider-prefilter-audit.json", "broad-screen-audit.json"):
        audit = path.parent / filename
        data = json.loads(audit.read_text())
        provider = data.get("candidate_pool", {}).get("generation_audit", data)
        provider["artifact_sha256"] = digest
        audit.write_text(json.dumps(data))
    _cli(run, code=1)


def test_rehashed_broad_decision_cannot_use_a_later_estimate(tmp_path):
    run = _recorded_run(tmp_path)
    path = run / "audit/broad-screen-results.jsonl"
    path.write_text(path.read_text().replace("2026-08-29", "2027-01-01", 1))
    audit = path.parent / "broad-screen-audit.json"
    data = json.loads(audit.read_text())
    data["candidate_pool"]["artifact_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    audit.write_text(json.dumps(data))
    _cli(run, code=1)


def test_actual_bounded_seed_does_not_count_unattempted_as_exclusions(tmp_path):
    from test_claude_code_pipeline import PIPELINE, FakePipelineClient

    class BoundedClient(FakePipelineClient):
        def get_analyst_estimates(self, symbol, **kwargs):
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
    client.symbol_rows = {f"B{i:02}": dict(template[i % 12], symbol=f"B{i:02}") for i in range(36)}
    cfg = PIPELINE.load_config(None)
    cfg["bulk_endpoints"]["analyst_estimates"] = None
    cfg.update(pre_enrichment_limit=20, provider_prefilter_minimum_pool=3)
    run = tmp_path / "bounded"
    PIPELINE.execute_pipeline(
        client, cfg, analysis_as_of=AS_OF, output_dir=run, include_packets=False
    )
    report = _cli(run, _historical(tmp_path, client.symbol_rows, "2099-12-31"))
    assert report["ranking_scope"] == "final_scoped"
    assert report["stage_counts"]["seeded"] == 20
    unseeded = [r for r in report["symbols"] if not r["seeded"]]
    assert len(unseeded) == 16 and all(not r["false_exclusion"] for r in unseeded)


def test_actual_bulk_output_at_both_rank_boundaries(tmp_path):
    from test_claude_code_pipeline import PIPELINE, FakePipelineClient

    client = FakePipelineClient()
    template = list(client.symbol_rows.values())
    client.symbol_rows = {f"M{i:02}": dict(template[i % 12], symbol=f"M{i:02}") for i in range(84)}
    cfg = PIPELINE.load_config(None)
    cfg.update(provider_prefilter_pool_size=60, provider_prefilter_per_lane=15)
    run = tmp_path / "bulk"
    PIPELINE.execute_pipeline(
        client, cfg, analysis_as_of=AS_OF, output_dir=run, include_packets=False
    )
    pool = [
        json.loads(line)["symbol"]
        for line in (run / "audit/provider-prefilter-pool.jsonl").read_text().splitlines()
    ]
    assert pool != sorted(pool) and len(pool) > 50
    subjects = [pool[i - 1] for i in (30, 31, 50, 51)]
    report = _cli(run, _historical(tmp_path, subjects, "2099-12-31"))
    assert report["recall_at_30"] == 0.25 and report["recall_at_50"] == 0.75
    assert [row["pool_rank"] for row in report["symbols"]] == [30, 31, 50, 51]


@pytest.mark.parametrize("valid", [True, False])
def test_verified_snapshot_uses_all_attempts_and_rejects_missing_provenance(tmp_path, valid):
    from test_snapshot_screening import PIPELINE, FakeScreenClient, _build_snapshot

    snapshot = _build_snapshot(tmp_path, now=AS_OF, with_estimates=valid)
    cfg = PIPELINE.load_config(None)
    prepared = PIPELINE.prepare_screen_full_snapshot(
        snapshot, analysis_as_of=AS_OF, screening_started_at=AS_OF, config=cfg
    )
    run = tmp_path / "snapshot-run"
    PIPELINE.execute_screen_full_snapshot(
        FakeScreenClient(),
        cfg,
        analysis_as_of=AS_OF,
        output_dir=run,
        include_packets=False,
        prepared_snapshot=prepared,
    )
    gold = _historical(tmp_path, ["S00"], "2099-12-31")
    result = _cli(run, gold)
    row = result["symbols"][0]
    assert row["seeded"] and row["valid_estimate"] is valid
    if not valid:
        assert result["false_exclusion_rate"] is None and result["recall_at_30"] == 0
    path = run / "audit/snapshot-verification.json"
    path.write_text("{}")
    _cli(run, gold, code=1)


def test_verified_normalization_after_cutoff_excludes_entire_snapshot(tmp_path):
    from test_snapshot_screening import PIPELINE, FakeScreenClient, _build_snapshot

    # The producer allows a small clock skew across UTC midnight. A point-in-time
    # gold date still cannot admit a later normalization or retrieval.
    screen_at = AS_OF.replace(hour=23, minute=59)
    collected = screen_at.replace(day=30, hour=0, minute=1)
    snapshot = _build_snapshot(tmp_path, now=collected)
    cfg = PIPELINE.load_config(None)
    prepared = PIPELINE.prepare_screen_full_snapshot(
        snapshot, analysis_as_of=screen_at, screening_started_at=screen_at, config=cfg
    )
    run = tmp_path / "snapshot-run"
    PIPELINE.execute_screen_full_snapshot(
        FakeScreenClient(),
        cfg,
        analysis_as_of=screen_at,
        output_dir=run,
        include_packets=False,
        prepared_snapshot=prepared,
    )
    path = run / "audit/broad-screen-audit.json"
    path.write_text(
        json.dumps({**json.loads(path.read_text()), "generated_at": screen_at.isoformat()})
    )
    result = _cli(run, _historical(tmp_path, ["S00"]), code=3)
    assert result["latest_evidence_at"] == collected.isoformat()
    assert result["eligible_count"] == 0


def test_historical_gold_requires_dated_source(tmp_path):
    gold = tmp_path / "bad.yaml"
    gold.write_text(GOLD.read_text().replace("kind: synthetic", "kind: historical"))
    assert "missing historical source" in _cli(_recorded_run(tmp_path), gold, code=1)
