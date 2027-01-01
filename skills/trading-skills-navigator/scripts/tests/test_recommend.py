"""Trading Skills Navigator — golden + behavioral tests.

The 10-Question Contract (PROJECT_VISION.md §12 DoD made executable) is the
hard gate: each row asserts exact primary_workflow.id / secondary set /
skillset.id / honest_gap against the REAL repo SSoT.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import build_snapshot  # noqa: E402
from recommend import (  # noqa: E402
    PERSONAS,
    dumps,
    main,
    normalize_query,
    recommend,
    render_text,
    resolve_metadata,
    workflow_paid_api_reason,
)

# ---------------------------------------------------------------------------
# The 10-Question Contract
#   (num, query, primary, secondary_set, skillset, honest_gap, no_api_path,
#    manifest_status)
# no_api_path = the WHOLE recommended path works without paid API keys
# (PROJECT_VISION.md §12 / intent_routing.md "no-API" column). None on a
# honest gap (no path → contract column "—").
# manifest_status: "active" iff a skillsets/<skillset>.yaml manifest ships.
# Advanced Satellite remains a deliberate honest gap until a dedicated
# workflow and matching skillset are available.
# ---------------------------------------------------------------------------

CONTRACT: list[tuple[int, str, str | None, set[str], str, bool, bool | None, str]] = [
    (
        1,
        "I want to invest long term but swing trade only when the market is favorable",
        "market-regime-daily",
        {"swing-opportunity-daily"},
        "market-regime",
        False,
        False,  # path includes fmp-required swing-opportunity-daily
        "active",
    ),
    (
        2,
        "I have 15 minutes each morning and want to know whether I can take risk today",
        "market-regime-daily",
        set(),
        "market-regime",
        False,
        True,
        "active",
    ),
    (
        3,
        "I want to separate long-term holdings from short-term trading risk",
        "market-regime-daily",
        {"core-portfolio-weekly"},
        "market-regime",
        False,
        False,  # path includes alpaca-required core-portfolio-weekly
        "active",
    ),
    (
        4,
        "I want to review my holdings and dividend candidates this week",
        "core-portfolio-weekly",
        set(),
        "core-portfolio",
        False,
        False,  # core-portfolio-weekly → portfolio-manager needs Alpaca
        "active",
    ),
    (
        5,
        "I want to do swing trading",
        "swing-opportunity-daily",
        set(),
        "swing-opportunity",
        False,
        False,  # swing-opportunity-daily is fmp-required
        "active",
    ),
    (
        6,
        "I want to find dividend stocks",
        "core-portfolio-weekly",
        set(),
        "core-portfolio",
        False,
        False,
        "active",
    ),
    (
        7,
        "I want to use short strategies",
        None,
        set(),
        "advanced-satellite",
        True,
        None,
        "deferred",  # honest gap — no manifest
    ),
    (
        8,
        "I want to know what works without API keys",
        "market-regime-daily",
        {"trade-memory-loop", "monthly-performance-review"},
        "market-regime",
        False,
        True,  # MR + TM + MP are all no-api-basic
        "active",
    ),
    (
        9,
        "I want a beginner-friendly starting path",
        "market-regime-daily",
        set(),
        "market-regime",
        False,
        True,
        "active",
    ),
    (
        10,
        "I want to research and backtest new strategy ideas",
        "strategy-research-pipeline",
        set(),
        "strategy-research",
        False,
        True,
        "active",
    ),
]


@pytest.mark.parametrize(
    "num,query,exp_primary,exp_secondary,exp_skillset,exp_gap,exp_no_api_path,exp_manifest_status",
    CONTRACT,
    ids=[f"Q{row[0]}" for row in CONTRACT],
)
def test_ten_question_contract(
    repo_metadata: dict[str, Any],
    num: int,
    query: str,
    exp_primary: str | None,
    exp_secondary: set[str],
    exp_skillset: str,
    exp_gap: bool,
    exp_no_api_path: bool | None,
    exp_manifest_status: str,
) -> None:
    r = recommend(query, repo_metadata)
    primary_id = r["primary_workflow"]["id"] if r["primary_workflow"] else None
    secondary_ids = {w["id"] for w in r["secondary_workflows"]}
    assert primary_id == exp_primary, f"Q{num} primary"
    assert secondary_ids == exp_secondary, f"Q{num} secondary"
    assert r["skillset"]["id"] == exp_skillset, f"Q{num} skillset"
    assert r["honest_gap"] is exp_gap, f"Q{num} honest_gap"
    assert r["no_api_path"] == exp_no_api_path, f"Q{num} no_api_path"
    assert r["skillset"]["manifest_status"] == exp_manifest_status, f"Q{num} manifest_status"
    assert r["skillset"]["source"] == "skills-index.category"
    # PR-N3: active rows surface the on-disk manifest; deferred → null.
    manifest = r["skillset"]["manifest"]
    if exp_manifest_status == "active":
        ss = {s["id"]: s for s in repo_metadata["skillsets"]}[exp_skillset]
        assert manifest is not None, f"Q{num} manifest present"
        assert manifest["required_skills"] == ss["required_skills"], f"Q{num} manifest req"
    else:
        assert manifest is None, f"Q{num} manifest null on deferred"


@pytest.mark.parametrize(
    "query",
    [
        "I want to backtest a new strategy",
        "I want to back test a new strategy",
        "I want to back-test a new strategy",
        "新しい戦略をバックテストしたい",
    ],
)
def test_backtest_execution_request_explains_capability_gap(
    repo_metadata: dict[str, Any], query: str
) -> None:
    result = recommend(query, repo_metadata)
    assert result["primary_workflow"]["id"] == "strategy-research-pipeline"
    assert result["note"] and "does not execute a backtest" in result["note"]
    assert "separate backtest tool" in result["note"]
    assert "No-API path describes this workflow only" in result["note"]
    assert f"Note: {result['note']}" in render_text(result)
    assert result["note"] in dumps(result)


def test_research_request_without_backtest_execution_has_no_capability_note(
    repo_metadata: dict[str, Any],
) -> None:
    result = recommend("Build a strategy research workflow", repo_metadata)
    assert result["primary_workflow"]["id"] == "strategy-research-pipeline"
    assert result["note"] is None


@pytest.mark.parametrize(
    "query",
    [
        "adaptive-position-sizer",
        "Use Adaptive Position Sizer without an API key",
        "Backtest adaptive position sizing against fixed risk",
        "Can ML position sizing improve Sharpe after costs?",
        "機械学習でポジションサイズを調整した効果を検証したい",
        "動的ロット管理をバックテストしたい",
    ],
)
def test_adaptive_sizing_routes_to_research_only(
    repo_metadata: dict[str, Any], bundled_metadata: dict[str, Any], query: str
) -> None:
    result = recommend(query, repo_metadata)
    assert result == recommend(query, bundled_metadata)
    assert result["primary_workflow"] is None
    assert result["honest_gap"] is True
    assert result["skillset"]["id"] == "strategy-research"
    assert not any(result["setup_bundle"].values())
    assert [s["id"] for s in result["suggested_skills"]] == ["adaptive-position-sizer"]
    assert "position-sizing-calculator" not in result["routing_diagnostics"]["candidate_personas"]
    assert result["operational_roles"] == {"adaptive-position-sizer": {"type": "research_only"}}
    assert "offline" in result["note"]
    assert "fixed" in result["note"]


def test_adaptive_sizing_preserves_other_intents(repo_metadata: dict[str, Any]) -> None:
    query = "Monitor my forward test after adaptive-position-sizer"
    assert recommend(query, repo_metadata)["primary_workflow"]["id"] == "research-shadow-monitoring"
    result = recommend("Use position-sizer to calculate how many shares to buy", repo_metadata)
    assert [s["id"] for s in result["suggested_skills"]] == ["position-sizer"]
    skills = [s for s in repo_metadata["skills"] if s["id"] != "adaptive-position-sizer"]
    result = recommend("adaptive-position-sizer", {**repo_metadata, "skills": skills})
    assert result["suggested_skills"] == []
    assert "unavailable" in result["note"]


@pytest.mark.parametrize(
    "query",
    [
        "ai-judgment-backtester",
        "Use AI Judgment Backtester without an API key",
        "Backtest Jev judgments against a feature-only ranking",
        "Can I backtest AI judgments on point-in-time signals?",
        "AI判定をバックテストして費用控除後の結果を比較したい",
        "Jevの判定をバックテストしたい",
        "Jev判定をバックテストして、元のルールと比較して",
    ],
)
def test_ai_judgment_backtester_is_offline_standalone_research(
    repo_metadata: dict[str, Any], bundled_metadata: dict[str, Any], query: str
) -> None:
    result = recommend(query, repo_metadata)
    assert result == recommend(query, bundled_metadata)
    assert result["primary_workflow"] is None
    assert result["honest_gap"] is True
    assert not any(result["setup_bundle"].values())
    assert [s["id"] for s in result["suggested_skills"]] == ["ai-judgment-backtester"]
    assert result["operational_roles"] == {"ai-judgment-backtester": {"type": "research_only"}}
    assert "offline" in result["note"]
    assert "feature-only" in result["note"]


def test_ai_judgment_backtester_respects_forward_observation_and_missing_metadata(
    repo_metadata: dict[str, Any],
) -> None:
    query = "Monitor my forward test after AI Judgment Backtester"
    assert recommend(query, repo_metadata)["primary_workflow"]["id"] == "research-shadow-monitoring"
    skills = [s for s in repo_metadata["skills"] if s["id"] != "ai-judgment-backtester"]
    result = recommend("ai-judgment-backtester", {**repo_metadata, "skills": skills})
    assert result["suggested_skills"] == []
    assert "unavailable" in result["note"]


@pytest.mark.parametrize(
    "query",
    [
        "research-sequence-runner",
        "Resume an overnight study without reusing the holdout",
        "Resume my research after a genetic search",
        "中断した戦略研究を再開したい",
        "夜間の戦略検証を再開",
    ],
)
def test_research_sequence_route(repo_metadata, bundled_metadata, query):
    result = recommend(query, repo_metadata)
    assert result == recommend(query, bundled_metadata)
    assert result["primary_workflow"] is None
    assert result["operational_roles"] == {"research-sequence-runner": {"type": "research_only"}}
    assert [s["id"] for s in result["suggested_skills"]] == ["research-sequence-runner"]
    assert "explicit release" in result["note"]


@pytest.mark.parametrize(
    "query",
    [
        "genetic-strategy-search",
        "Genetic Strategy Search using point-in-time signals",
        "Compare genetic search with random search on a fixed trial budget",
        "Compare genetic and random searches for daily trading rules",
        "Genetic vs. random search on daily indicators",
        "Does evolving rules find better candidates than sampling them at random?",
        "Evolve trading rules and backtest them without API keys",
        "遺伝的アルゴリズムとランダム探索で戦略を比較したい",
        "遺伝的探索で日足のシグナルを検証したい",
    ],
)
def test_genetic_search_routes_to_standalone_research_only(
    repo_metadata: dict[str, Any], bundled_metadata: dict[str, Any], query: str
) -> None:
    result = recommend(query, repo_metadata)
    assert result == recommend(query, bundled_metadata)
    assert result["primary_workflow"] is None
    assert result["honest_gap"] is True
    assert result["goal_match"]["runnability"] == "unshipped"
    assert result["skillset"]["id"] == "strategy-research"
    assert result["skillset"]["manifest"] is None
    assert not any(result["setup_bundle"].values())
    assert [s["id"] for s in result["suggested_skills"]] == ["genetic-strategy-search"]
    assert result["operational_roles"] == {"genetic-strategy-search": {"type": "research_only"}}
    assert "strategy-signal-library" in result["note"]
    assert "random search" in result["note"]
    assert "genetic-strategy-search" in render_text(result)


def test_genetic_search_missing_from_snapshot_does_not_fall_back_to_signal_checks(
    repo_metadata: dict[str, Any],
) -> None:
    skills = [s for s in repo_metadata["skills"] if s["id"] != "genetic-strategy-search"]
    result = recommend("genetic-strategy-search", {**repo_metadata, "skills": skills})
    assert result["suggested_skills"] == []
    assert "unavailable" in result["note"]


@pytest.mark.parametrize(
    "query",
    [
        "trade-signal-monitor",
        "Use Trade Signal Monitor without an API key",
        "Track intraday watchlist changes by strategy",
        "監視銘柄の候補の変化を追いたい",
        "日中の候補の期限切れを確認したい",
    ],
)
def test_trade_monitor_routes_to_standalone_review(
    repo_metadata: dict[str, Any], bundled_metadata: dict[str, Any], query: str
) -> None:
    result = recommend(query, repo_metadata)
    assert result == recommend(query, bundled_metadata)
    assert result["primary_workflow"] is None
    assert result["honest_gap"] is True
    assert not any(result["setup_bundle"].values())
    assert [s["id"] for s in result["suggested_skills"]] == ["trade-signal-monitor"]
    assert result["operational_roles"] == {"trade-signal-monitor": {"type": "research_only"}}
    assert "rules-only" in result["note"]
    assert "live alerts" in result["note"]


def test_trade_monitor_respects_forward_observation_and_missing_metadata(
    repo_metadata: dict[str, Any],
) -> None:
    query = "Research shadow monitoring after Trade Signal Monitor"
    assert recommend(query, repo_metadata)["primary_workflow"]["id"] == "research-shadow-monitoring"
    skills = [s for s in repo_metadata["skills"] if s["id"] != "trade-signal-monitor"]
    result = recommend("trade-signal-monitor", {**repo_metadata, "skills": skills})
    assert result["suggested_skills"] == []
    assert "unavailable" in result["note"]


@pytest.mark.parametrize(
    "query",
    [
        "strategy-signal-library",
        "Strategy Signal Library for my backtest",
        "Can I evaluate point-in-time signals from daily OHLCV without API keys?",
        "判断時点のシグナルを日足から検証したい",
        "日足のシグナルを検証したい",
    ],
)
def test_signal_library_routes_to_standalone_research_only(
    repo_metadata: dict[str, Any], bundled_metadata: dict[str, Any], query: str
) -> None:
    result = recommend(query, repo_metadata)
    assert result == recommend(query, bundled_metadata)
    assert result["primary_workflow"] is None
    assert result["honest_gap"] is True
    assert result["goal_match"]["runnability"] == "unshipped"
    assert result["skillset"]["id"] == "strategy-research"
    assert result["skillset"]["manifest"] is None
    assert not any(result["setup_bundle"].values())
    assert [s["id"] for s in result["suggested_skills"]] == ["strategy-signal-library"]
    assert result["suggested_skills"][0]["status"] == "experimental"
    assert result["operational_roles"] == {"strategy-signal-library": {"type": "research_only"}}
    assert "OHLCV" in result["note"]
    assert "strategy-signal-library" in render_text(result)


def test_signal_library_missing_from_snapshot_does_not_suggest_other_skills(
    repo_metadata: dict[str, Any],
) -> None:
    skills = [s for s in repo_metadata["skills"] if s["id"] != "strategy-signal-library"]
    result = recommend("strategy-signal-library", {**repo_metadata, "skills": skills})
    assert result["suggested_skills"] == []
    assert "unavailable" in result["note"]


@pytest.mark.parametrize(
    "query",
    [
        "research-shadow-monitoring",
        "Monitor my forward test after a backtest",
        "Monitor my forward test after a genetic strategy search",
        "バックテスト後のシャドー観測を確認したい",
        "フォワードテストの観測記録を照合したい",
    ],
)
def test_shadow_monitoring_uses_only_forward_observation_skills(
    repo_metadata: dict[str, Any], bundled_metadata: dict[str, Any], query: str
) -> None:
    result = recommend(query, repo_metadata, no_api=True)
    assert result == recommend(query, bundled_metadata, no_api=True)
    assert result["primary_workflow"]["id"] == "research-shadow-monitoring"
    assert result["goal_match"]["workflow"] == result["primary_workflow"]
    assert result["no_api_path"] is True
    assert result["setup_bundle"] == {
        "required": [
            "trading-strategy-auditor",
            "strategy-research-journal",
            "forward-test-designer",
        ],
        "recommended": [],
        "optional": [],
        "sources": ["workflow:research-shadow-monitoring"],
    }
    assert "SHADOW_REVIEW_CANDIDATE" in result["note"]
    assert "prior human approval" in result["note"]
    assert "never places or authorizes orders" in result["note"]


@pytest.mark.parametrize(
    "query",
    [
        "post-trade coaching",
        "post-trade coach",
        "trade coach",
        "trade coaching",
        "performance coach",
        "トレードコーチ",
        "取引後レビュー",
    ],
    ids=[
        "en-post-trade-coaching",
        "en-post-trade-coach",
        "en-trade-coach",
        "en-trade-coaching",
        "en-performance-coach",
        "ja-トレードコーチ",
        "ja-取引後レビュー",
    ],
)
def test_post_trade_coaching_routes_to_trade_memory_loop(
    repo_metadata: dict[str, Any], query: str
) -> None:
    """Regression (2026-05-25 PR-G review):
    post-trade coaching entry terms must route to trade-memory-loop with
    trade-performance-coach surfaced in the setup_bundle.recommended list.
    Before PR-G's recommend.py update, these queries fell back to the
    beginner persona (market-regime-daily).
    """
    r = recommend(query, repo_metadata)
    assert r["primary_workflow"] is not None
    assert r["primary_workflow"]["id"] == "trade-memory-loop", (
        f"query {query!r} should route to trade-memory-loop, got {r['primary_workflow']['id']!r}"
    )
    bundle = r["setup_bundle"]
    # trade-performance-coach is in the workflow's optional_skills and the
    # skillset's recommended_skills; it must appear in the setup bundle.
    bundle_skills = set(bundle.get("recommended", []))
    bundle_skills.update(bundle.get("required", []))
    bundle_skills.update(bundle.get("optional", []))
    assert "trade-performance-coach" in bundle_skills, (
        f"query {query!r} setup_bundle missing trade-performance-coach; "
        f"bundle keys = {sorted(bundle.keys())}, recommended = "
        f"{bundle.get('recommended')}"
    )


# ---------------------------------------------------------------------------
# Shapiro COT contrarian pipeline (Issue #244 rebase review)
# ---------------------------------------------------------------------------

_SHAPIRO_REQUIRED_SKILLS = {
    "cot-contrarian-detector",
    "news-reaction-failure-analyzer",
    "technical-analyst",
    "contrarian-setup-gate",
    "futures-position-sizer",
    "trader-memory-core",
}


@pytest.mark.parametrize(
    "query",
    [
        "I want to fade a crowded futures position",
        "help me screen COT data for contrarian setups",
        "shapiro style contrarian futures trading",
        "コミットメントオブトレーダーズで逆張りしたい",
        "先物の逆張りをしたい",
        "シャピロ式の逆張り手法を使いたい",
        # Regression (accept-test review): natural JA sentences using the
        # crowded VERB forms (混み合った/混み合っている), not just the noun
        # form (混雑ポジション) — the original persona missed these.
        "COTで混み合った先物ポジションを逆張りしたい",
        "建玉が混み合っている先物を逆張りしたい",
    ],
    ids=[
        "en-fade-crowded-futures",
        "en-cot-contrarian",
        "en-shapiro-style",
        "ja-cot-contrarian",
        "ja-futures-contrarian",
        "ja-shapiro-style",
        "ja-cot-crowded-verb-form",
        "ja-crowded-futures-teiru-form",
    ],
)
def test_shapiro_contrarian_routes_with_full_bundle(
    repo_metadata: dict[str, Any], query: str
) -> None:
    """Regression (Issue #244 rebase review): before the shapiro-contrarian
    persona was added, these EN/JA queries (Shapiro/COT/crowded-futures
    intent) fell through to the unmapped beginner default
    (market-regime-daily). Adding the persona alone was not enough either:
    cot-contrarian-detector (shapiro-contrarian's first required skill) has
    category=market-regime, which collides with the market-regime-daily
    skillset manifest — that manifest was purpose-built for a DIFFERENT,
    3-skill workflow, so it would have silently dropped 5 of
    shapiro-contrarian's 6 required skills from setup_bundle. The fix gates
    a skillset manifest's "active" status on it actually naming the primary
    workflow in `related_workflows` (see _skillset()'s docstring); an
    unrelated manifest now defers instead of leaking into the bundle.
    """
    r = recommend(query, repo_metadata)
    assert r["primary_workflow"] is not None, f"query {query!r} did not route to a workflow"
    assert r["primary_workflow"]["id"] == "shapiro-contrarian", (
        f"query {query!r} should route to shapiro-contrarian, got {r['primary_workflow']['id']!r}"
    )
    assert r["honest_gap"] is False
    assert not (r["note"] and "did not match" in r["note"]), (
        f"query fell through to unmapped default: {query!r}"
    )
    # The unrelated market-regime manifest must NOT silently supply the
    # bundle -- shapiro-contrarian has no purpose-built skillset yet.
    assert r["skillset"]["manifest_status"] == "deferred"
    assert r["skillset"]["manifest"] is None
    bundle_required = set(r["setup_bundle"]["required"])
    assert bundle_required == _SHAPIRO_REQUIRED_SKILLS, (
        f"query {query!r} setup_bundle.required = {bundle_required}, "
        f"expected exactly {_SHAPIRO_REQUIRED_SKILLS}"
    )


def test_skillset_can_be_deferred_for_a_shipped_non_gap_workflow(
    repo_metadata: dict[str, Any],
) -> None:
    """Before this fix, `manifest_status: deferred` only ever occurred on an
    honest-gap category (no manifest ships for that category at all — see
    test_skillset_deferred_without_manifest). shapiro-contrarian is the
    first case where a manifest DOES exist for the workflow's dominant
    category (market-regime) but doesn't cover this specific workflow,
    proving manifest_status is workflow-aware, not just
    category-existence-aware."""
    r = recommend("shapiro style contrarian futures trading", repo_metadata)
    assert r["honest_gap"] is False
    assert r["primary_workflow"]["id"] == "shapiro-contrarian"
    assert r["skillset"]["id"] == "market-regime"
    assert r["skillset"]["manifest_status"] == "deferred"


# ---------------------------------------------------------------------------
# Kanchi dividend candidate sourcing (Issue #260)
# ---------------------------------------------------------------------------

_KANCHI_EXPECTED_REQUIRED = {"kanchi-dividend-sop", "trader-memory-core"}
_KANCHI_EXPECTED_RECOMMENDED = {
    "value-dividend-screener",
    "dividend-growth-pullback-screener",
}
_KANCHI_EXPECTED_OPTIONAL = {
    "kanchi-dividend-us-tax-accounting",
    "kanchi-dividend-review-monitor",
}


@pytest.mark.parametrize(
    "query",
    [
        "I want to use Kanchi to screen high-yield dividend stocks",
        "kanchi dividend screening this week",
        "help me underwrite dividend candidates Kanchi-style",
        "run a kanchi high-dividend screen",
        "かんち式で高配当株スクリーニングしたい",
        "かんちさんのやり方で配当株スクリーニングしたい",
        "高配当株を探したい",
    ],
    ids=[
        "en-kanchi-high-yield",
        "en-kanchi-dividend-screening",
        "en-underwrite-kanchi-style",
        "en-kanchi-high-dividend-screen",
        "ja-kanchi-style-screening",
        "ja-kanchisan-screening",
        "ja-high-yield-search",
    ],
)
def test_kanchi_dividend_weekly_routes_with_full_bundle(
    repo_metadata: dict[str, Any], query: str
) -> None:
    """Regression (Issue #260): Kanchi-intent EN/JA queries must route to
    kanchi-dividend-weekly, not fall through to core-portfolio-weekly
    (existing-holdings maintenance) via the broad dividend-long-term-investor
    persona. The workflow's first required skill (kanchi-dividend-sop) is in
    the dividend-income category, whose skillsets/dividend-income.yaml
    manifest names kanchi-dividend-weekly in related_workflows, so the
    skillset is active and the bundle comes from the manifest tiers."""
    r = recommend(query, repo_metadata)
    assert r["primary_workflow"] is not None, f"query {query!r} did not route to a workflow"
    assert r["primary_workflow"]["id"] == "kanchi-dividend-weekly", (
        f"query {query!r} should route to kanchi-dividend-weekly, got "
        f"{r['primary_workflow']['id']!r}"
    )
    assert r["honest_gap"] is False
    assert r["skillset"]["id"] == "dividend-income"
    assert r["skillset"]["manifest_status"] == "active"
    sb = r["setup_bundle"]
    assert set(sb["required"]) == _KANCHI_EXPECTED_REQUIRED, (
        f"query {query!r} setup_bundle.required = {sb['required']}"
    )
    assert set(sb["recommended"]) == _KANCHI_EXPECTED_RECOMMENDED, (
        f"query {query!r} setup_bundle.recommended = {sb['recommended']}"
    )
    assert set(sb["optional"]) == _KANCHI_EXPECTED_OPTIONAL, (
        f"query {query!r} setup_bundle.optional = {sb['optional']}"
    )
    assert sb["sources"] == ["skillset:dividend-income"]


# ---------------------------------------------------------------------------
# Earnings momentum weekly routine (Issue #216)
# ---------------------------------------------------------------------------

_EARNINGS_EXPECTED_REQUIRED = {
    "earnings-trade-analyzer",
    "pead-screener",
    "drawdown-circuit-breaker",
    "technical-analyst",
    "position-sizer",
    "trader-memory-core",
    "pre-trade-discipline-gate",
}


@pytest.mark.parametrize(
    "query",
    [
        "Run my weekly earnings momentum routine",
        "I want to screen post-earnings drift setups",
        "Find PEAD candidates after earnings",
        "Score this week's earnings reactions",
        "決算モメンタムを毎週確認したい",
        "決算後のドリフトを狙いたい",
        "PEADの候補を探したい",
        "今週の決算反応を採点したい",
    ],
    ids=[
        "en-weekly-routine",
        "en-post-earnings-drift",
        "en-pead",
        "en-earnings-reactions",
        "ja-momentum-weekly",
        "ja-drift",
        "ja-pead",
        "ja-reaction-scoring",
    ],
)
def test_earnings_weekly_routes_with_its_workflow_bundle(
    repo_metadata: dict[str, Any], query: str
) -> None:
    """EN/JA earnings-momentum intents route to earnings-weekly with its seven
    required skills. The workflow's first required skill is in the
    advanced-satellite category, which has no manifest, so the skillset
    defers and the bundle comes from the workflow. It is fmp-required, so it
    is not a no-API path."""
    r = recommend(query, repo_metadata)
    assert r["primary_workflow"] is not None, f"query {query!r} did not route to a workflow"
    assert r["primary_workflow"]["id"] == "earnings-weekly", (
        f"query {query!r} routed to {r['primary_workflow']['id']!r}"
    )
    assert r["honest_gap"] is False
    assert r["skillset"]["id"] == "advanced-satellite"
    assert r["skillset"]["manifest_status"] == "deferred"
    assert r["no_api_path"] is False
    sb = r["setup_bundle"]
    assert set(sb["required"]) == _EARNINGS_EXPECTED_REQUIRED
    assert sb["optional"] == []
    assert sb["sources"] == ["workflow:earnings-weekly"]


@pytest.mark.parametrize(
    "query,expected",
    [
        ("post-earnings analysis of my closed trade", "trade-memory-loop"),
        ("post-earnings review of my closed trade", "trade-memory-loop"),
        ("今月の決算反応の振り返り", "trade-memory-loop"),
        ("決算反応を振り返りたい", "trade-memory-loop"),
        ("journal my earnings season trades", "trade-memory-loop"),
        ("earnings season calendar", "market-regime-daily"),
        ("show upcoming earnings season dates", "market-regime-daily"),
        ("決算シーズンの日程を知りたい", "market-regime-daily"),
        ("options strategy around earnings season", "market-regime-daily"),
        ("options earnings season straddle", "market-regime-daily"),
        ("決算反応のオプション戦略", "market-regime-daily"),
        ("earnings reaction short", "market-regime-daily"),
        ("post-earnings gap fade short", "market-regime-daily"),
        ("決算反応のショートを狙いたい", "market-regime-daily"),
    ],
)
def test_earnings_persona_keeps_journal_calendar_options_and_short_intents_out(
    repo_metadata: dict[str, Any], query: str, expected: str
) -> None:
    """These routed to trade-memory-loop / the market-regime fallback before the
    earnings persona existed; its broad terms must not capture them."""
    r = recommend(query, repo_metadata)
    assert r["primary_workflow"]["id"] == expected, query
    assert r["honest_gap"] is False
    assert "earnings-momentum-trader" not in (
        r["routing_diagnostics"].get("candidate_personas") or []
    ), query


@pytest.mark.parametrize(
    "query,expected",
    [
        ("Classify Day 1 episodic pivot candidates after earnings", "stockbee-ep-daily"),
        ("決算後のDay 1エピソディックピボット候補を分類したい", "stockbee-ep-daily"),
        ("Find ordinary swing trade setups", "swing-opportunity-daily"),
        ("I want to find dividend stocks", "core-portfolio-weekly"),
    ],
    ids=["en-ep", "ja-ep", "swing", "dividend"],
)
def test_earnings_persona_does_not_swallow_neighbouring_intents(
    repo_metadata: dict[str, Any], query: str, expected: str
) -> None:
    r = recommend(query, repo_metadata)
    assert r["primary_workflow"]["id"] == expected


def test_kanchi_persona_does_not_regress_core_portfolio_routing(
    repo_metadata: dict[str, Any],
) -> None:
    """Regression (Issue #260 plan R1, highest risk): the new
    kanchi-dividend-investor persona sits BEFORE dividend-long-term-investor
    in PERSONAS (first-match-wins), so it must not change routing for
    existing core-portfolio-weekly queries -- including CONTRACT Q4's
    "...dividend candidates..." and Q6's "dividend stocks", the two
    highest-risk collision targets the plan flagged."""
    protected = [
        "I want to review my holdings and dividend candidates this week",  # CONTRACT Q4
        "I want to find dividend stocks",  # CONTRACT Q6 / skillset test
        "配当株を探したい",  # JA pinned (:783)
        "I want to see my portfolio allocation",
        "I want to rebalance my holdings",
    ]
    for q in protected:
        r = recommend(q, repo_metadata)
        assert r["primary_workflow"] is not None, f"{q!r} lost its routing entirely"
        assert r["primary_workflow"]["id"] == "core-portfolio-weekly", (
            f"kanchi persona regressed routing for {q!r}: got {r['primary_workflow']['id']!r}"
        )


def test_kanchi_persona_terms_do_not_collide_with_pinned_queries() -> None:
    """D4 mandatory gate (Issue #260 plan): every kanchi-dividend-investor
    any_term must never appear as a substring of any EXISTING pinned query
    string in this file (the golden 10-question CONTRACT plus the other
    named regression parametrize lists) -- matches() (recommend.py) is
    unguarded substring containment with no word boundaries, so an overly
    broad term could silently hijack another persona's routing. This is the
    mechanical, always-on version of the one-off pre-implementation dry-run
    the plan required before writing any_terms."""
    kanchi = next(p for p in PERSONAS if p.name == "kanchi-dividend-investor")
    protected_queries = [row[1] for row in CONTRACT] + [
        # test_post_trade_coaching_routes_to_trade_memory_loop
        "post-trade coaching",
        "post-trade coach",
        "trade coach",
        "trade coaching",
        "performance coach",
        "トレードコーチ",
        "取引後レビュー",
        # test_skillset_manifest_active_for_shipped_categories /
        # test_skillset_deferred_without_manifest
        "I want to do swing trading",
        "I want to find dividend stocks",
        "I have 15 minutes each morning can I take risk today",
        "I want to use short strategies",
        "I want to research and backtest new strategy ideas",
        # test_japanese_queries_route
        "API キー無しで使えるものを教えて",
        "スイングトレードをしたい",
        "配当株を探したい",
        "初心者だけどどこから始めればいい",
        "ショート戦略を使いたい",
        "新しい戦略をバックテストしたい",
        "毎朝15分で今日リスクを取れるか知りたい",
    ]
    for term in kanchi.any_terms:
        term_norm = normalize_query(term)
        for q in protected_queries:
            assert term_norm not in normalize_query(q), (
                f"kanchi persona term {term!r} is a substring of pinned "
                f"query {q!r} -- would hijack its routing"
            )


def test_honest_gap_returns_suggested_skills(repo_metadata: dict[str, Any]) -> None:
    for query, cat in [
        ("I want to use short strategies", "advanced-satellite"),
    ]:
        r = recommend(query, repo_metadata)
        assert r["honest_gap"] is True
        assert r["primary_workflow"] is None
        assert r["secondary_workflows"] == []
        assert r["skillset"]["id"] == cat
        assert r["suggested_skills"], f"{cat}: suggested_skills must be non-empty"
        ids = [s["id"] for s in r["suggested_skills"]]
        assert ids == sorted(ids), "suggested_skills must be id-sorted (stable)"
        for s in r["suggested_skills"]:
            assert s["category"] == cat
        assert r["note"] and "deferred" in r["note"]


@pytest.mark.parametrize(
    "query",
    [
        "I want to short",
        "I want to short a stock",
        "how to short a stock",
        "short TSLA",
        "I want to short sell",
        "help me short TSLA with 1% of my portfolio at risk",
        "I want to short stocks in my portfolio",
        "short selling TSLA",
        "Short TSLA",
        "short $TSLA",
        "short $tsla",
        "I would like to short Tesla",
        "I'd like to short",
        "how do you short a stock",
        "short-sell NVDA",
        "I want to sell short",
        "best stocks to short",
        "should I short NVDA here",
        "let's short NVDA",
        "Short BRK.B",
        "short sale of NVDA",
    ],
)
def test_plain_short_requests_reach_the_short_strategy_gap(
    repo_metadata: dict[str, Any], query: str
) -> None:
    r = recommend(query, repo_metadata)
    assert r["routing_diagnostics"]["selected_persona"] == "short-strategy-trader"
    assert r["routing_diagnostics"]["candidate_personas"][0] == "short-strategy-trader"
    assert r["primary_workflow"] is None
    assert r["honest_gap"] is True


# "short" used as an adjective or inside a compound must keep the route that
# origin/main gives (None = no persona matched, so the default regime route).
_SHORT_ADJECTIVE_ROUTES = [
    ("I want a short list of dividend stocks", "dividend-long-term-investor"),
    ("I need a short list of dividend stocks", "dividend-long-term-investor"),
    ("I want a short summary of my portfolio", "dividend-long-term-investor"),
    ("I need a short answer on dividends", "dividend-long-term-investor"),
    ("we short listed three dividend stocks", "dividend-long-term-investor"),
    ("long story short I want swing trades", "swing-trader"),
    ("can short holding periods work for swing trades", "swing-trader"),
    ("how short should my holding period be for swing trades", "swing-trader"),
    ("we need a short checklist before earnings", None),
    ("when short interest is high which stocks squeeze", None),
    ("how short is the weekly review", None),
    ("give me a short RSI summary of my portfolio", "dividend-long-term-investor"),
    ("I want a short ESG report on my dividend portfolio", "dividend-long-term-investor"),
    ("a short P/E summary of my portfolio", "dividend-long-term-investor"),
    ("a short SPY summary for swing trades", "swing-trader"),
    ("short PDF report of my portfolio", "dividend-long-term-investor"),
    ("give me a short PDF of my dividend portfolio", "dividend-long-term-investor"),
    ("short ETF list", None),
    ("short AND simple", None),
    ("short FOMC summary", None),
    ("short US treasuries duration for my core portfolio", None),
    ("I need a short ETF list for my core portfolio", None),
    ("I want a short-term plan", None),
    ("sell short-dated options", None),
    ("short interest", None),
    ("earnings reaction short", None),
    ("SHORT SUMMARY PLEASE", None),
    ("I WANT A SHORT TERM PLAN", None),
    ("I want to short list candidates", None),
    ("due to short interest in the sector which stocks are interesting", None),
    ("the short circuit in my script", None),
    ("a short change in plan", None),
    ("are you short on time for the dividend review", "dividend-long-term-investor"),
    ("I short of ideas for swing trades", "swing-trader"),
    ("give you short notes on swing trades", "swing-trader"),
    ("to short answers only: is my portfolio ok", "dividend-long-term-investor"),
    # Object, qualifier, acronym, COT and non-native uses (third review).
    ("Short stock market summary", None),
    ("Short IT sector summary", None),
    ("Short this week's earnings calendar", None),
    ("Short stock primer for beginners", "beginner-onramp"),
    ("Short NVDA stock summary", None),
    ("Short NVDA and AMD comparison", None),
    ("Short SPY next week outlook", None),
    ("short MA and long MA crossover strategy", None),
    ("short MA or EMA for swing entries", "swing-trader"),
    ("cot contrarian setup when specs are net short NG", "shapiro-contrarian-futures-trader"),
    ("COT report: funds net short ES", "shapiro-contrarian-futures-trader"),
    ("should I rotate from dividend stocks to short Treasuries", "dividend-long-term-investor"),
    ("how sensitive are dividend stocks to short rates", "dividend-long-term-investor"),
    ("rotate from stocks to short treasuries", None),
    ("I want to short time trade", None),
    ("I like to short time swing trade", "swing-trader"),
    ("can you short summarize NVDA earnings", None),
    ("a short sales growth summary for NVDA", None),
    ("sell short OTM puts on SPY", None),
    ("I want to short–term trade", None),
    ("I need to short my screen time", None),
    ("Keep it short AAPL?", None),
    # Preposition, options, acronym and report-noun uses (second review).
    ("I want to stick to short holding periods for swing trades", "swing-trader"),
    ("switch to short timeframes for swing trades", "swing-trader"),
    ("move from long to short time frames in my swing trading", "swing-trader"),
    ("compared to short DTE options, are swing trades better", "swing-trader"),
    ("I prefer long to short holding periods for dividend stocks", "dividend-long-term-investor"),
    ("roll my long puts to short puts on my portfolio", "dividend-long-term-investor"),
    ("access to short dated options on my dividend stocks", "dividend-long-term-investor"),
    ("can you keep to short sentences about my dividend portfolio", "dividend-long-term-investor"),
    ("exposure to short duration bonds in my core portfolio", None),
    ("thanks to short covering the market rallied, what regime is it", None),
    (
        "we short staffed this week so give me a quick portfolio review",
        "dividend-long-term-investor",
    ),
    ("am I short gamma in my portfolio", "dividend-long-term-investor"),
    ("are we short volatility in my portfolio", "dividend-long-term-investor"),
    ("a short YTD performance summary of my portfolio", "dividend-long-term-investor"),
    ("give me a short P&L summary of my portfolio", "dividend-long-term-investor"),
    ("a short S&P 500 summary for my portfolio", "dividend-long-term-investor"),
    ("give me a short AAPL dividend history for my portfolio", "dividend-long-term-investor"),
    ("write a short TSLA trade journal entry", "trade-journaler"),
    ("short RSI period for swing trades", "swing-trader"),
    ("short ATR stop for swing trades", "swing-trader"),
    ("short OTM puts on my dividend stocks", "dividend-long-term-investor"),
    ("short KPI dashboard for my portfolio", "dividend-long-term-investor"),
    ("short T-bills in my core portfolio", None),
    ("short TSLA earnings recap", None),
    ("I sell short puts for income", None),
    ("selling short strangles on my portfolio", "dividend-long-term-investor"),
    ("short sell-off recap for my portfolio", "dividend-long-term-investor"),
    ("short stocks list for my dividend portfolio", "dividend-long-term-investor"),
    ("short this list of dividend stocks", "dividend-long-term-investor"),
]


@pytest.mark.parametrize(("query", "expected"), _SHORT_ADJECTIVE_ROUTES)
def test_short_as_adjective_keeps_the_pre_existing_route(query: str, expected: str | None) -> None:
    from recommend import match_personas

    matches = [p.name for p in match_personas(query)]
    assert (matches[0] if matches else None) == expected
    assert "short-strategy-trader" not in matches


def test_short_term_phrases_keep_their_neighbouring_routes(repo_metadata: dict[str, Any]) -> None:
    for query, workflow in [
        ("Separate portfolio risk from short-term trading", "market-regime-daily"),
        ("I want to short-term trade", "market-regime-daily"),
        ("Plan a short-term swing", "swing-opportunity-daily"),
    ]:
        r = recommend(query, repo_metadata)
        assert "short-strategy-trader" not in r["routing_diagnostics"]["candidate_personas"]
        assert r["primary_workflow"]["id"] == workflow


# ---------------------------------------------------------------------------
# Credential-aware --no-api filter
# ---------------------------------------------------------------------------


def test_no_api_excludes_fmp_required_swing(repo_metadata: dict[str, Any]) -> None:
    r = recommend("I want to find swing candidates", repo_metadata, no_api=True)
    assert r["primary_workflow"] is None
    assert r["goal_match"]["workflow"]["id"] == "swing-opportunity-daily"
    assert r["goal_match"]["runnability"] == "blocked"
    assert r["alternative_workflow"]["workflow"]["id"] == "market-regime-daily"
    assert r["alternative_workflow"]["relationship"] == "different_goal"
    assert "portfolio" not in r["alternative_workflow"]["explanation"]
    assert r["honest_gap"] is True
    assert r["routing_diagnostics"]["status"] == "unavailable"
    assert r["setup_bundle"]["required"] == []
    assert r["no_api_path"] is None
    assert r["no_api"] is True
    assert any("fmp-required" in x for x in r["rationale"])


def test_no_api_excludes_alpaca_required_core_portfolio(
    repo_metadata: dict[str, Any],
) -> None:
    # The full brokerage workflow has an explicit Alpaca requirement even
    # though the skill also exposes a separate offline mode.
    r = recommend("I want to review holdings this week", repo_metadata, no_api=True)
    assert r["primary_workflow"] is None
    assert r["goal_match"]["workflow"]["id"] == "core-portfolio-weekly"
    assert r["goal_match"]["runnability"] == "blocked"
    assert any("core-portfolio-weekly" in x and "alpaca" in x for x in r["rationale"])


def test_csv_portfolio_routes_to_limited_offline_workflow(repo_metadata: dict[str, Any]) -> None:
    result = recommend("Review my portfolio from a CSV file", repo_metadata, no_api=True)
    assert result["honest_gap"] is False
    assert result["primary_workflow"]["id"] == "portfolio-holdings-review"
    assert result["goal_match"]["persona"] == "dividend-long-term-investor"
    assert result["goal_match"]["workflow"]["id"] == "portfolio-holdings-review"
    assert result["goal_match"]["runnability"] == "eligible"
    assert result["goal_match"]["missing_requirements"] == []
    assert result["no_api_path"] is True
    assert result["alternative_workflow"] is None
    assert result["setup_bundle"] == {
        "required": ["portfolio-manager"],
        "recommended": [],
        "optional": [],
        "sources": ["workflow:portfolio-holdings-review"],
    }
    assert "--as-of" in result["note"]
    assert "not read or validate" in result["note"]
    assert "account risk" in result["note"]


def test_csv_portfolio_cli_json_and_text(capsys: pytest.CaptureFixture[str]) -> None:
    args = ["--query", "Review my portfolio from a CSV file", "--no-api"]
    assert main([*args, "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["goal_match"]["runnability"] == "eligible"
    assert payload["primary_workflow"]["id"] == "portfolio-holdings-review"
    assert main([*args, "--format", "text"]) == 0
    output = capsys.readouterr().out
    assert "portfolio-holdings-review" in output
    assert "--as-of" in output
    assert "Different-goal alternative" not in output


def test_csv_path_in_prose_is_not_file_validation(repo_metadata: dict[str, Any]) -> None:
    result = recommend("Review my portfolio from a CSV file at /tmp/holdings.csv", repo_metadata)
    assert result["goal_match"]["runnability"] == "eligible"
    assert result["primary_workflow"]["id"] == "portfolio-holdings-review"
    assert "not read or validate" in result["note"]


@pytest.mark.parametrize("no_api", [False, True])
def test_csv_workflow_missing_from_metadata_still_fails_closed(
    repo_metadata: dict[str, Any], no_api: bool
) -> None:
    metadata = dict(repo_metadata)
    metadata["workflows"] = [
        workflow
        for workflow in metadata["workflows"]
        if workflow["id"] != "portfolio-holdings-review"
    ]
    result = recommend("Review my portfolio from a CSV file", metadata, no_api=no_api)
    assert result["primary_workflow"] is None
    assert result["goal_match"]["runnability"] == "blocked"
    assert result["honest_gap"] is True
    assert "unsupported_capability" in {
        item["kind"] for item in result["goal_match"]["missing_requirements"]
    }


def test_no_api_phrase_is_constraint_on_portfolio_goal(repo_metadata: dict[str, Any]) -> None:
    result = recommend("Review my portfolio without API", repo_metadata)
    assert result["no_api"] is True
    assert result["goal_match"]["persona"] == "dividend-long-term-investor"
    assert result["goal_match"]["workflow"]["id"] == "core-portfolio-weekly"
    assert result["goal_match"]["runnability"] == "blocked"
    assert result["routing_diagnostics"]["status"] == "unavailable"
    assert result["alternative_workflow"]["relationship"] == "limited_alternative"
    swing = recommend("Find swing candidates without API", repo_metadata)
    assert swing["goal_match"]["workflow"]["id"] == "swing-opportunity-daily"
    assert swing["goal_match"]["runnability"] == "blocked"
    standalone = recommend("I need a no API path", repo_metadata)
    assert standalone["goal_match"]["persona"] == "no-api-path"
    assert standalone["primary_workflow"]["id"] == "market-regime-daily"


def test_eligible_exact_and_unmatched_goal_metadata(repo_metadata: dict[str, Any]) -> None:
    exact = recommend("I want to review holdings this week", repo_metadata)
    assert exact["goal_match"]["runnability"] == "eligible"
    assert exact["goal_match"]["workflow"]["id"] == "core-portfolio-weekly"
    assert exact["routing_diagnostics"]["status"] == "exact"
    assert "runnability=eligible" in render_text(exact)
    unmatched = recommend("asdf qwer zxcv 12345", repo_metadata)
    assert unmatched["goal_match"]["runnability"] == "unmatched"
    assert unmatched["goal_match"]["workflow"] is None


def test_no_api_keeps_no_api_basic_workflow(repo_metadata: dict[str, Any]) -> None:
    wf = {w["id"]: w for w in repo_metadata["workflows"]}
    skills = {s["id"]: s for s in repo_metadata["skills"]}
    # market-regime-daily: no-api-basic + public_csv "required" (NOT paid).
    assert workflow_paid_api_reason(wf["market-regime-daily"], skills) is None
    # swing-opportunity-daily: api_profile fmp-required.
    assert workflow_paid_api_reason(wf["swing-opportunity-daily"], skills) is not None


def test_credential_rule_isolated(write_index, write_workflow) -> None:
    """public_csv 'required' must NOT count as paid; fmp 'required' must."""
    from recommend import normalize_skill, normalize_workflow

    skills = {
        "csv-skill": normalize_skill(
            {
                "id": "csv-skill",
                "display_name": "CSV Skill",
                "category": "market-regime",
                "status": "production",
                "summary": "x",
                "integrations": [
                    {"id": "public_csv", "type": "local_file", "requirement": "required"}
                ],
            }
        ),
        "fmp-skill": normalize_skill(
            {
                "id": "fmp-skill",
                "display_name": "FMP Skill",
                "category": "swing-opportunity",
                "status": "production",
                "summary": "x",
                "integrations": [{"id": "fmp", "type": "market_data", "requirement": "required"}],
            }
        ),
    }
    free_wf = normalize_workflow(
        {"id": "free-wf", "api_profile": "no-api-basic", "required_skills": ["csv-skill"]}
    )
    paid_wf = normalize_workflow(
        {"id": "paid-wf", "api_profile": "mixed", "required_skills": ["fmp-skill"]}
    )
    assert workflow_paid_api_reason(free_wf, skills) is None
    assert workflow_paid_api_reason(paid_wf, skills) is not None


# ---------------------------------------------------------------------------
# experience / time-budget tie-break
# ---------------------------------------------------------------------------


def test_time_budget_filters_long_secondary(repo_metadata: dict[str, Any]) -> None:
    # Q8 secondary: trade-memory-loop (30m) + monthly-performance-review (90m).
    full = recommend("what works without API keys", repo_metadata)
    assert {w["id"] for w in full["secondary_workflows"]} == {
        "trade-memory-loop",
        "monthly-performance-review",
    }
    budget = recommend("what works without API keys", repo_metadata, time_budget="30m")
    assert [w["id"] for w in budget["secondary_workflows"]] == ["trade-memory-loop"]


def test_secondary_ordering_is_deterministic(repo_metadata: dict[str, Any]) -> None:
    r = recommend("what works without API keys", repo_metadata)
    ids = [w["id"] for w in r["secondary_workflows"]]
    # Sorted by estimated_minutes asc: trade-memory-loop(30) < mpr(90).
    assert ids == ["trade-memory-loop", "monthly-performance-review"]


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------


def test_empty_query_exits_one(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--query", "   "]) == 1
    assert "must not be empty" in capsys.readouterr().err


def test_gibberish_graceful_beginner_default(repo_metadata: dict[str, Any]) -> None:
    r = recommend("asdf qwer zxcv 12345", repo_metadata)
    assert r["primary_workflow"]["id"] == "market-regime-daily"
    assert r["honest_gap"] is False
    assert r["suggested_skills"] == []
    assert r["note"] and "did not match" in r["note"]


def test_json_schema_keys_present(repo_metadata: dict[str, Any]) -> None:
    r = recommend("I want to do swing trading", repo_metadata)
    assert set(r) == {
        "query",
        "primary_workflow",
        "secondary_workflows",
        "skillset",
        "setup_bundle",
        "suggested_skills",
        "operational_roles",
        "no_api",
        "no_api_path",
        "honest_gap",
        "note",
        "rationale",
        "routing_diagnostics",
        "dropped_secondary_workflows",
        "goal_match",
        "alternative_workflow",
        "setup_path_ref",
    }
    assert set(r["routing_diagnostics"]) == {
        "status",
        "selected_persona",
        "candidate_personas",
        "explanation",
    }
    pw = r["primary_workflow"]
    assert set(pw) >= {
        "id",
        "display_name",
        "cadence",
        "estimated_minutes",
        "api_profile",
        "difficulty",
        "required_skills",
        "optional_skills",
        "prerequisite_workflows",
    }
    assert set(r["skillset"]) == {"id", "source", "manifest_status", "manifest"}
    assert set(r["skillset"]["manifest"]) == {
        "display_name",
        "required_skills",
        "recommended_skills",
        "optional_skills",
        "related_workflows",
    }  # swing query → active manifest
    assert set(r["setup_bundle"]) == {
        "required",
        "recommended",
        "optional",
        "sources",
    }
    assert r["setup_path_ref"] == "references/setup_paths.md"


def test_operational_roles_cover_normal_setup_bundle(repo_metadata: dict[str, Any]) -> None:
    r = recommend("I want to do swing trading", repo_metadata)
    bundle_ids = set(r["setup_bundle"]["required"])
    bundle_ids.update(r["setup_bundle"]["recommended"])
    bundle_ids.update(r["setup_bundle"]["optional"])

    assert set(r["operational_roles"]) == bundle_ids
    assert all(
        role["type"]
        in {
            "standalone",
            "workflow_step",
            "internal_component",
            "research_only",
        }
        for role in r["operational_roles"].values()
    )
    rendered = render_text(r)
    assert "Operational roles:" in rendered
    assert all(f"  - {skill_id}:" in rendered for skill_id in bundle_ids)


def test_operational_roles_cover_honest_gap_and_text(repo_metadata: dict[str, Any]) -> None:
    r = recommend("I want to use short strategies", repo_metadata)
    suggested_ids = {skill["id"] for skill in r["suggested_skills"]}

    assert set(r["operational_roles"]) == suggested_ids
    rendered = render_text(r)
    assert "Operational roles:" in rendered
    assert all(f"  - {skill_id}:" in rendered for skill_id in suggested_ids)


def test_json_output_is_idempotent(repo_metadata: dict[str, Any]) -> None:
    q = "I want to invest long term but swing trade only when the market is favorable"
    assert dumps(recommend(q, repo_metadata)) == dumps(recommend(q, repo_metadata))


def test_ambiguous_route_explains_all_candidates_without_changing_winner(
    repo_metadata: dict[str, Any],
) -> None:
    result = recommend(
        "I want to invest long term but swing trade only when the market is favorable",
        repo_metadata,
    )
    diagnostics = result["routing_diagnostics"]
    assert diagnostics == {
        "status": "ambiguous",
        "selected_persona": "part-time-swing-trader-regime-gated",
        "candidate_personas": [
            "part-time-swing-trader-regime-gated",
            "swing-trader",
        ],
        "explanation": (
            "Multiple personas matched; selected the first ordered persona "
            "'part-time-swing-trader-regime-gated'."
        ),
    }
    assert result["primary_workflow"]["id"] == "market-regime-daily"
    assert "Routing: ambiguous" in render_text(result)


def test_fallback_route_is_explicit_in_json_and_text(repo_metadata: dict[str, Any]) -> None:
    result = recommend("asdf qwer zxcv", repo_metadata)
    assert result["routing_diagnostics"] == {
        "status": "fallback",
        "selected_persona": None,
        "candidate_personas": [],
        "explanation": "No persona matched; used the universal beginner fallback.",
    }
    assert result["primary_workflow"]["id"] == "market-regime-daily"
    assert "Routing: fallback" in render_text(result)


# ---------------------------------------------------------------------------
# no_api_path (the contract "no-API" column — distinct from request `no_api`)
# ---------------------------------------------------------------------------


def test_no_api_path_true_for_pure_no_api_recommendation(
    repo_metadata: dict[str, Any],
) -> None:
    # Q2 / Q9: recommend market-regime-daily only, no --no-api flag passed.
    for q in (
        "I have 15 minutes each morning, can I take risk today",
        "I want a beginner-friendly starting path",
    ):
        r = recommend(q, repo_metadata)
        assert r["primary_workflow"]["id"] == "market-regime-daily"
        assert r["no_api"] is False, "no flag passed → request mode stays False"
        assert r["no_api_path"] is True, "but the recommended path IS no-API"


def test_no_api_path_false_when_path_needs_paid_api(
    repo_metadata: dict[str, Any],
) -> None:
    r = recommend("I want to do swing trading", repo_metadata)
    assert r["primary_workflow"]["id"] == "swing-opportunity-daily"
    assert r["no_api_path"] is False  # fmp-required


def test_no_api_path_none_on_honest_gap(repo_metadata: dict[str, Any]) -> None:
    r = recommend("I want to use short strategies", repo_metadata)
    assert r["honest_gap"] is True
    assert r["no_api_path"] is None


# ---------------------------------------------------------------------------
# PR-N2: skillset manifest consumption (manifest_status active/deferred)
# ---------------------------------------------------------------------------

SHIPPED_SKILLSETS = {
    "market-regime",
    "core-portfolio",
    "dividend-income",
    "swing-opportunity",
    "trade-memory",
    "strategy-research",
}


def _skill_md_advertised_counts(repo_root: Path) -> tuple[int, int]:
    text = (repo_root / "skills" / "trading-skills-navigator" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    match = re.search(r"A new user faces (\d+) skills \+ (\d+) workflows", text)
    assert match, "SKILL.md must advertise the current skill/workflow counts"
    return int(match.group(1)), int(match.group(2))


def test_skill_md_advertised_counts_match_metadata(
    repo_root: Path, repo_metadata: dict[str, Any], bundled_metadata: dict[str, Any]
) -> None:
    advertised = _skill_md_advertised_counts(repo_root)
    repo_counts = (len(repo_metadata["skills"]), len(repo_metadata["workflows"]))
    snapshot_counts = (
        len(bundled_metadata["skills"]),
        len(bundled_metadata["workflows"]),
    )
    assert advertised == repo_counts
    assert snapshot_counts == repo_counts


def test_metadata_carries_skillsets(
    repo_metadata: dict[str, Any], bundled_metadata: dict[str, Any]
) -> None:
    ssot_ids = {s["id"] for s in repo_metadata["skillsets"]}
    snap_ids = {s["id"] for s in bundled_metadata["skillsets"]}
    assert ssot_ids == SHIPPED_SKILLSETS
    assert snap_ids == SHIPPED_SKILLSETS  # snapshot mirrors the SSoT


@pytest.mark.parametrize(
    "query,exp_skillset",
    [
        ("I want to do swing trading", "swing-opportunity"),
        ("I want to find dividend stocks", "core-portfolio"),
        ("I have 15 minutes each morning can I take risk today", "market-regime"),
    ],
    ids=["swing", "dividend", "regime"],
)
def test_skillset_manifest_active_for_shipped_categories(
    repo_metadata: dict[str, Any], query: str, exp_skillset: str
) -> None:
    r = recommend(query, repo_metadata)
    assert r["skillset"]["id"] == exp_skillset
    assert r["skillset"]["manifest_status"] == "active"


@pytest.mark.parametrize(
    "query,exp_skillset",
    [
        ("I want to use short strategies", "advanced-satellite"),
    ],
    ids=["short-gap"],
)
def test_skillset_deferred_without_manifest(
    repo_metadata: dict[str, Any], query: str, exp_skillset: str
) -> None:
    r = recommend(query, repo_metadata)
    assert r["skillset"]["id"] == exp_skillset
    assert r["honest_gap"] is True
    assert r["skillset"]["manifest_status"] == "deferred"


def test_skillset_deferred_when_no_skillsets_in_metadata(
    repo_metadata: dict[str, Any],
) -> None:
    # Strip skillsets → every recommendation must fall back to "deferred"
    # (proves manifest_status is driven by metadata, not hardcoded active).
    stripped = {**repo_metadata, "skillsets": []}
    r = recommend("I want to do swing trading", stripped)
    assert r["skillset"]["id"] == "swing-opportunity"
    assert r["skillset"]["manifest_status"] == "deferred"


# ---------------------------------------------------------------------------
# PR-N3: skillset.manifest surface + setup_bundle (manifest-driven setup)
# ---------------------------------------------------------------------------

# (query, expected primary skillset, secondary workflow ids, their required skills)
_SECONDARY_DROP_CASES = [
    (
        "I want to invest long term but swing trade only when the market is favorable",
        "market-regime",
        {"swing-opportunity-daily"},
    ),
    (
        "I want to separate long-term holdings from short-term trading risk",
        "market-regime",
        {"core-portfolio-weekly"},
    ),
    (
        "I want to know what works without API keys",
        "market-regime",
        {"trade-memory-loop", "monthly-performance-review"},
    ),
]


@pytest.mark.parametrize(
    "query,exp_skillset,exp_secondary",
    _SECONDARY_DROP_CASES,
    ids=["Q1", "Q3", "Q8"],
)
def test_setup_bundle_does_not_drop_secondary_skills(
    repo_metadata: dict[str, Any],
    query: str,
    exp_skillset: str,
    exp_secondary: set[str],
) -> None:
    """The High-finding gate: setup_bundle.required must include the primary
    skillset's required skills AND every secondary workflow's required skills
    (e.g. Q1 must keep vcp-screener from swing-opportunity-daily)."""
    wf = {w["id"]: w for w in repo_metadata["workflows"]}
    ss = {s["id"]: s for s in repo_metadata["skillsets"]}
    r = recommend(query, repo_metadata)
    sb = r["setup_bundle"]
    req = set(sb["required"])

    assert set(ss[exp_skillset]["required_skills"]) <= req
    sec_ids = {w["id"] for w in r["secondary_workflows"]}
    assert sec_ids == exp_secondary
    for wid in sec_ids:
        assert set(wf[wid]["required_skills"]) <= req, f"{wid} required dropped"

    # No skill appears in two tiers.
    assert not (set(sb["required"]) & set(sb["recommended"]))
    assert not (set(sb["required"]) & set(sb["optional"]))
    assert not (set(sb["recommended"]) & set(sb["optional"]))

    # sources: primary skillset first, then each secondary workflow.
    assert sb["sources"][0] == f"skillset:{exp_skillset}"
    assert set(sb["sources"][1:]) == {f"workflow:{w}" for w in exp_secondary}


def test_setup_bundle_deterministic_and_ordered(repo_metadata: dict[str, Any]) -> None:
    q = "I want to invest long term but swing trade only when the market is favorable"
    a = recommend(q, repo_metadata)["setup_bundle"]
    b = recommend(q, repo_metadata)["setup_bundle"]
    assert a == b  # deterministic
    # Primary skillset's required skills come before the secondary's.
    req = a["required"]
    assert req.index("market-breadth-analyzer") < req.index("vcp-screener")


def test_skillset_manifest_contents_match_yaml(
    repo_metadata: dict[str, Any], repo_root: Path
) -> None:
    y = yaml.safe_load((repo_root / "skillsets" / "swing-opportunity.yaml").read_text())
    m = recommend("I want to do swing trading", repo_metadata)["skillset"]["manifest"]
    assert m is not None
    assert m["display_name"] == y["display_name"]
    assert m["required_skills"] == y["required_skills"]
    assert m["recommended_skills"] == y["recommended_skills"]
    assert m["optional_skills"] == y["optional_skills"]
    assert m["related_workflows"] == y["related_workflows"]


@pytest.mark.parametrize(
    "query",
    [
        "I want to use short strategies",
    ],
    ids=["short-gap"],
)
def test_setup_bundle_empty_on_honest_gap(repo_metadata: dict[str, Any], query: str) -> None:
    r = recommend(query, repo_metadata)
    assert r["honest_gap"] is True
    assert r["skillset"]["manifest"] is None
    assert r["setup_bundle"] == {
        "required": [],
        "recommended": [],
        "optional": [],
        "sources": [],
    }
    assert r["suggested_skills"], "suggested_skills is the gap install list"


def test_manifest_null_when_no_skillsets_falls_back_to_workflows(
    repo_metadata: dict[str, Any],
) -> None:
    # No skillsets → manifest None; setup_bundle must still be built from the
    # primary + secondary workflows (metadata-driven, not hardcoded).
    stripped = {**repo_metadata, "skillsets": []}
    r = recommend(
        "I want to invest long term but swing trade only when the market is favorable",
        stripped,
    )
    assert r["skillset"]["manifest"] is None
    sb = r["setup_bundle"]
    assert "market-breadth-analyzer" in sb["required"]  # primary workflow
    assert "vcp-screener" in sb["required"]  # secondary workflow
    assert sb["sources"][0] == "workflow:market-regime-daily"


def test_render_text_active_lists_manifest_and_bundle(
    repo_metadata: dict[str, Any],
) -> None:
    txt = render_text(
        recommend(
            "I want to invest long term but swing trade only when the market is favorable",
            repo_metadata,
        )
    )
    assert "Skillset manifest: Market Regime" in txt
    assert "Setup bundle:" in txt
    assert "vcp-screener" in txt  # secondary skill surfaced
    assert "Sources:" in txt
    assert "skillset:market-regime" in txt


def test_render_text_honest_gap_no_bundle(repo_metadata: dict[str, Any]) -> None:
    txt = render_text(recommend("I want to use short strategies", repo_metadata))
    assert "Suggested skills:" in txt
    assert "Setup bundle: (use suggested skills above)" in txt
    assert "Skillset manifest:" not in txt


# ---------------------------------------------------------------------------
# Bilingual (Japanese) routing — SKILL.md advertises JA triggers
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "query,exp_primary,exp_gap,exp_skillset",
    [
        # reviewer's three regression examples
        ("API キー無しで使えるものを教えて", "market-regime-daily", False, "market-regime"),
        ("スイングトレードをしたい", "swing-opportunity-daily", False, "swing-opportunity"),
        ("配当株を探したい", "core-portfolio-weekly", False, "core-portfolio"),
        # a few more JA personas
        ("初心者だけどどこから始めればいい", "market-regime-daily", False, "market-regime"),
        ("ショート戦略を使いたい", None, True, "advanced-satellite"),
        (
            "新しい戦略をバックテストしたい",
            "strategy-research-pipeline",
            False,
            "strategy-research",
        ),
        ("毎朝15分で今日リスクを取れるか知りたい", "market-regime-daily", False, "market-regime"),
    ],
    ids=[
        "ja-no-api",
        "ja-swing",
        "ja-dividend",
        "ja-beginner",
        "ja-short-gap",
        "ja-research-workflow",
        "ja-morning",
    ],
)
def test_japanese_queries_route(
    repo_metadata: dict[str, Any],
    query: str,
    exp_primary: str | None,
    exp_gap: bool,
    exp_skillset: str,
) -> None:
    r = recommend(query, repo_metadata)
    primary_id = r["primary_workflow"]["id"] if r["primary_workflow"] else None
    assert primary_id == exp_primary, f"JA route: {query}"
    assert r["honest_gap"] is exp_gap
    assert r["skillset"]["id"] == exp_skillset
    # JA queries must NOT fall through to the unmapped beginner default note.
    assert not (r["note"] and "did not match" in r["note"]), (
        f"JA query fell through to unmapped default: {query}"
    )


# ---------------------------------------------------------------------------
# Snapshot parity (Web App fallback must be byte-identical to the SSoT path)
# ---------------------------------------------------------------------------

PARITY_QUERIES = [row[1] for row in CONTRACT] + ["asdf qwer zxcv"]


@pytest.mark.parametrize("query", PARITY_QUERIES)
def test_ssot_snapshot_parity(
    repo_metadata: dict[str, Any], bundled_metadata: dict[str, Any], query: str
) -> None:
    assert dumps(recommend(query, repo_metadata)) == dumps(recommend(query, bundled_metadata))


def test_snapshot_not_drifted_from_ssot(repo_root: Path) -> None:
    rc = build_snapshot.main(["--project-root", str(repo_root), "--check"])
    assert rc == 0, "metadata_snapshot.json is out of sync — run build_snapshot.py"


def test_resolve_metadata_prefers_ssot(repo_root: Path) -> None:
    md, source = resolve_metadata(repo_root)
    assert source == "ssot"
    # Expect at least 5 workflows; new workflows can be added without churning this test.
    assert len(md["workflows"]) >= 5


def test_resolve_metadata_falls_back_to_snapshot(tmp_path: Path) -> None:
    # tmp_path has no skills-index.yaml/workflows -> must use bundled snapshot.
    md, source = resolve_metadata(tmp_path)
    assert source == "snapshot"
    assert len(md["workflows"]) >= 5


# ---------------------------------------------------------------------------
# Persona table sanity
# ---------------------------------------------------------------------------


def test_persona_targets_resolve(repo_metadata: dict[str, Any]) -> None:
    wf_ids = {w["id"] for w in repo_metadata["workflows"]}
    cats = {s["category"] for s in repo_metadata["skills"]}
    for p in PERSONAS:
        if p.gap_category is not None:
            assert p.gap_category in cats, p.name
        else:
            assert p.primary in wf_ids, p.name
            for sid in p.secondary:
                assert sid in wf_ids, f"{p.name}:{sid}"


@pytest.mark.parametrize(
    "query",
    [
        "weekly portfolio review with Alpaca, export a csv",
        "Review my portfolio, export the results to csv",
        "Alpacaのポートフォリオを見直したい、CSVで出力もしたい",
        "ポートフォリオを見直したい、結果はCSVに出力したい",
        "weekly portfolio review with Alpaca, then send me the csv file afterwards",
        "Review my portfolio with Alpaca, not from a CSV file",
        "weekly portfolio review, give me results as a csv",
        "weekly portfolio review, put the results into a csv",
        "Alpaca portfolio review, download the report as csv",
    ],
)
def test_csv_export_mention_is_not_csv_input_gap(repo_metadata: dict[str, Any], query: str) -> None:
    result = recommend(query, repo_metadata)
    assert result["goal_match"]["workflow"]["id"] == "core-portfolio-weekly"
    assert result["goal_match"]["runnability"] == "eligible"
    assert result["honest_gap"] is False
    assert result["primary_workflow"]["id"] == "core-portfolio-weekly"
    assert result["goal_match"]["missing_requirements"] == []


@pytest.mark.parametrize(
    "query",
    [
        "Review my portfolio from a CSV file",
        "Review my portfolio using a broker csv export",
        "Review the holdings in holdings.csv",
        "CSVからポートフォリオを見直したい",
        "CSVの保有銘柄を取り込んで見直したい",
        "Review my portfolio, I have a csv",
        "download the csv from my broker and review my portfolio",
        "download the csv and review my portfolio",
        "review my portfolio from the csv, then export results to csv",
        "portfolio review csv",
        "CSV portfolio review",
        "review my portfolio, data is csv",
        "portfolio review with csv",
        "my positions are stored as csv, do a weekly portfolio review",
        "CSVファイルで管理しているポートフォリオを見直したい",
        "I don't use Alpaca, I have a CSV, review my portfolio",
        "Review my portfolio without Alpaca, I have a CSV",
        "Review my portfolio from a CSV file, not Alpaca",
        "Review my portfolio with Alpaca, import my CSV and export results to csv",
    ],
)
def test_csv_as_portfolio_source_routes_to_limited_review(
    repo_metadata: dict[str, Any], query: str
) -> None:
    result = recommend(query, repo_metadata)
    assert result["goal_match"]["runnability"] == "eligible"
    assert result["primary_workflow"]["id"] == "portfolio-holdings-review"
    assert result["honest_gap"] is False
    assert result["no_api_path"] is True


_NO_API_SWING_QUERY = (
    "I'm a part-time swing trader and only trade when the market regime is favorable"
)


def test_no_api_reports_dropped_paid_secondary(repo_metadata: dict[str, Any]) -> None:
    with_api = recommend(_NO_API_SWING_QUERY, repo_metadata)
    assert with_api["dropped_secondary_workflows"] == []
    assert [w["id"] for w in with_api["secondary_workflows"]] == ["swing-opportunity-daily"]

    result = recommend(_NO_API_SWING_QUERY, repo_metadata, no_api=True)
    assert result["secondary_workflows"] == []
    assert result["goal_match"]["missing_requirements"] == []
    assert result["honest_gap"] is False
    dropped = result["dropped_secondary_workflows"]
    assert [d["id"] for d in dropped] == ["swing-opportunity-daily"]
    assert dropped[0]["reason"].startswith("requires paid API")
    assert "Dropped secondary" in render_text(result)
    assert "swing-opportunity-daily" in render_text(result)


def test_no_api_dropped_secondary_cli_json_and_text(capsys: pytest.CaptureFixture[str]) -> None:
    args = ["--query", _NO_API_SWING_QUERY, "--no-api"]
    assert main([*args, "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert [d["id"] for d in payload["dropped_secondary_workflows"]] == ["swing-opportunity-daily"]
    assert main([*args, "--format", "text"]) == 0
    assert "Dropped secondary (no-API)" in capsys.readouterr().out


def test_blocked_text_output_names_skillset(repo_metadata: dict[str, Any]) -> None:
    result = recommend("Review my portfolio from a CSV file", repo_metadata)
    assert f"Skillset: {result['skillset']['id']}" in render_text(result)


def test_documented_japanese_csv_confirmation_routes_offline(repo_metadata: dict[str, Any]) -> None:
    """The exact Japanese portfolio guide example must select its promised path."""
    result = recommend("CSVからポートフォリオを確認", repo_metadata, no_api=True)
    assert result["primary_workflow"]["id"] == "portfolio-holdings-review"
    assert result["goal_match"]["runnability"] == "eligible"
    assert result["no_api_path"] is True
    assert result["setup_bundle"]["required"] == ["portfolio-manager"]


@pytest.mark.parametrize(
    "query",
    [
        "review my portfolio, don't use a CSV",
        "review my portfolio, I don't have a CSV",
        "review my portfolio without using a CSV",
        "review my portfolio, do not import a CSV",
        "CSVは使わずポートフォリオを確認",
        "CSVなしでポートフォリオを確認",
        "CSVではなくポートフォリオを確認",
    ],
)
def test_negated_csv_is_not_the_portfolio_source(repo_metadata: dict[str, Any], query: str) -> None:
    result = recommend(query, repo_metadata)
    assert result["primary_workflow"]["id"] == "core-portfolio-weekly"


@pytest.mark.parametrize(
    "query",
    [
        "review my portfolio from a saved Alpaca positions json",
        "Review my holdings from a saved positions snapshot",
        "review my holdings in positions.json",
        "保有銘柄をAlpacaのJSONから確認",
        "保存済みのポジションでポートフォリオを確認",
    ],
)
@pytest.mark.parametrize("no_api", [False, True])
def test_saved_positions_route_to_limited_review(
    repo_metadata: dict[str, Any], query: str, no_api: bool
) -> None:
    result = recommend(query, repo_metadata, no_api=no_api)
    assert result["primary_workflow"]["id"] == "portfolio-holdings-review"
    assert result["goal_match"]["runnability"] == "eligible"
    assert "--input-format alpaca-json" in result["note"]
    assert "not read or validate" in result["note"]


@pytest.mark.parametrize(
    "query",
    [
        "Review my portfolio with Alpaca and export results to json",
        "Review my portfolio with Alpaca, not from a saved positions json",
    ],
)
def test_json_output_or_negation_keeps_full_route(
    repo_metadata: dict[str, Any], query: str
) -> None:
    result = recommend(query, repo_metadata)
    assert result["primary_workflow"]["id"] == "core-portfolio-weekly"


@pytest.mark.parametrize(
    "query",
    [
        "I don't have Alpaca. Review my holdings",
        "Alpacaなしで保有銘柄を確認したい",
        "Review my portfolio without API",
    ],
)
def test_blocked_holdings_goal_names_limited_offline_alternative(
    repo_metadata: dict[str, Any], query: str
) -> None:
    result = recommend(query, repo_metadata, no_api=True)
    assert result["primary_workflow"] is None
    assert result["goal_match"]["workflow"]["id"] == "core-portfolio-weekly"
    assert result["goal_match"]["runnability"] == "blocked"
    alternative = result["alternative_workflow"]
    assert alternative["workflow"]["id"] == "portfolio-holdings-review"
    assert alternative["relationship"] == "limited_alternative"
    assert alternative["no_api_path"] is True
    assert "not a full" in alternative["explanation"]
    text = render_text(result)
    assert "Limited alternative: Offline Holdings Review" in text
    assert "Different-goal alternative" not in text


def test_dividend_search_does_not_offer_the_holdings_alternative(
    repo_metadata: dict[str, Any],
) -> None:
    result = recommend("find dividend stocks", repo_metadata, no_api=True)
    assert result["goal_match"]["workflow"]["id"] == "core-portfolio-weekly"
    assert result["alternative_workflow"]["workflow"]["id"] == "market-regime-daily"
    assert result["alternative_workflow"]["relationship"] == "different_goal"


def test_limited_alternative_absent_from_metadata_falls_back(repo_metadata: dict[str, Any]) -> None:
    metadata = dict(repo_metadata)
    metadata["workflows"] = [
        workflow
        for workflow in metadata["workflows"]
        if workflow["id"] != "portfolio-holdings-review"
    ]
    result = recommend("I don't have Alpaca. Review my holdings", metadata, no_api=True)
    assert result["alternative_workflow"]["workflow"]["id"] == "market-regime-daily"


@pytest.mark.parametrize(
    "query",
    [
        "review my portfolio holdings; no need for csv",
        "review my portfolio holdings, csv not needed",
        "review my portfolio holdings, don't want to upload a csv",
        "review my portfolio holdings, I lack a csv",
        "review my portfolio holdings, I haven't got a csv",
        "review my portfolio holdings, csv is not available",
        "review my portfolio holdings, instead of a csv use alpaca",
        "review my portfolio holdings, I don't have to use a csv",
        "portfolio holdings review, no saved positions",
        "保有ポートフォリオを確認。CSVの用意がない",
        "保有ポートフォリオを確認。CSVは持っていません",
        "保有ポートフォリオを確認。CSVは不要",
        "保有ポートフォリオを確認。CSV以外で",
        "保有ポートフォリオを確認。CSVを使いたくない",
        "保有ポートフォリオを確認。保存済みポジションは使わない",
        "保有ポートフォリオを確認。保存したポジションはない",
    ],
)
def test_more_negated_sources_keep_full_route(repo_metadata: dict[str, Any], query: str) -> None:
    result = recommend(query, repo_metadata)
    assert result["primary_workflow"]["id"] == "core-portfolio-weekly"


@pytest.mark.parametrize(
    "query",
    [
        "review my portfolio holdings by pulling live positions from the Alpaca API as json",
        "portfolio holdings review from json api",
        "weekly portfolio review, then export holdings to holdings.json",
        "portfolio holdings review; saved alerts for my positions",
        "review my portfolio from the JSON feed of Alpaca",
    ],
)
def test_live_or_output_json_is_not_a_saved_file(repo_metadata: dict[str, Any], query: str) -> None:
    result = recommend(query, repo_metadata)
    assert result["primary_workflow"]["id"] == "core-portfolio-weekly"


@pytest.mark.parametrize(
    "query",
    [
        "I don't have Alpaca so use my CSV to review my portfolio",
        "Review my portfolio without Alpaca, from a CSV",
        "No API, review my portfolio from my csv",
    ],
)
def test_negating_alpaca_does_not_negate_the_file(
    repo_metadata: dict[str, Any], query: str
) -> None:
    result = recommend(query, repo_metadata, no_api=True)
    assert result["primary_workflow"]["id"] == "portfolio-holdings-review"


def test_user_without_a_file_is_not_offered_the_file_workflow(
    repo_metadata: dict[str, Any],
) -> None:
    result = recommend("review my portfolio, I don't have a CSV", repo_metadata, no_api=True)
    assert result["goal_match"]["runnability"] == "blocked"
    assert result["alternative_workflow"]["relationship"] == "different_goal"


COMBINED_SAVED_JSON_QUERIES = [
    "review my holdings in positions.json and export the review to JSON",
    "保存済みのポジションでポートフォリオを確認してJSONに出力",
    "Review my portfolio from a saved Alpaca positions JSON and export the review to JSON",
    "Export the review to JSON, using saved Alpaca positions to review my portfolio",
    "Review my portfolio from positions.json and export the review to JSON",
    "Review my portfolio from a saved positions JSON without API and export to JSON",
    "Review my portfolio from a saved positions JSON exported from Alpaca API and export to JSON",
    "保有銘柄を保存済みのポジションJSONから確認してJSONに出力",
    "JSONに出力して、保有銘柄を保存済みのポジションJSONから確認",
    "保有銘柄をAlpacaのJSONから確認してJSONに出力",
]


def assert_offline_saved_json_result(result: dict[str, Any]) -> None:
    assert result["primary_workflow"]["id"] == "portfolio-holdings-review"
    assert result["goal_match"]["workflow"]["id"] == "portfolio-holdings-review"
    assert result["goal_match"]["runnability"] == "eligible"
    assert result["goal_match"]["missing_requirements"] == []
    assert result["no_api_path"] is True
    assert result["setup_bundle"] == {
        "required": ["portfolio-manager"],
        "recommended": [],
        "optional": [],
        "sources": ["workflow:portfolio-holdings-review"],
    }
    assert "--input-format alpaca-json" in result["note"]
    assert "not read or validate" in result["note"]


@pytest.mark.parametrize("query", COMBINED_SAVED_JSON_QUERIES)
@pytest.mark.parametrize("no_api", [False, True])
def test_saved_json_input_wins_over_output(
    repo_metadata: dict[str, Any], query: str, no_api: bool
) -> None:
    assert_offline_saved_json_result(recommend(query, repo_metadata, no_api=no_api))


@pytest.mark.parametrize("query", [COMBINED_SAVED_JSON_QUERIES[2], COMBINED_SAVED_JSON_QUERIES[7]])
@pytest.mark.parametrize("no_api", [False, True])
@pytest.mark.parametrize("stdio_encoding", ["utf-8", "cp1252"])
@pytest.mark.parametrize("output_format", ["json", "text"])
def test_saved_json_output_public_cli(
    query: str, no_api: bool, stdio_encoding: str, output_format: str
) -> None:
    args = [
        sys.executable,
        str(Path(__file__).resolve().parents[1] / "recommend.py"),
        "--query",
        query,
        "--format",
        output_format,
    ]
    if no_api:
        args.append("--no-api")
    completed = subprocess.run(
        args,
        check=True,
        capture_output=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONIOENCODING": stdio_encoding},
    )
    if output_format == "json":
        result = json.loads(completed.stdout)
        assert result["query"] == query
        assert_offline_saved_json_result(result)
    else:
        assert f"Query: {query}\n" in completed.stdout
        assert "portfolio-holdings-review" in completed.stdout
        assert "--input-format alpaca-json" in completed.stdout


@pytest.mark.parametrize(
    "query",
    [
        "Review my portfolio, not from a saved Alpaca positions JSON, and export to JSON",
        "Review my portfolio; saved Alpaca positions JSON is not available; export to JSON",
        "Review my portfolio; saved Alpaca positions JSON is unavailable; export to JSON",
        "Review my portfolio and export saved positions to JSON",
        "Review my portfolio and export to holdings.json",
        "Review my portfolio from the Alpaca API and export to holdings.json",
        "Review my portfolio from the JSON feed of Alpaca and export to JSON",
        "Export my portfolio positions from Alpaca to JSON",
        "Review my portfolio from Alpaca to JSON",
        "Review my portfolio from my account to JSON",
        "Review my portfolio from my broker account to JSON",
        "保有銘柄を確認してJSONに出力",
        "保有銘柄を保存済みのポジションJSONは使わずに確認してJSONに出力",
    ],
)
@pytest.mark.parametrize("no_api", [False, True])
def test_json_output_keeps_full_route_without_positive_saved_input(
    repo_metadata: dict[str, Any], query: str, no_api: bool
) -> None:
    result = recommend(query, repo_metadata, no_api=no_api)
    assert result["goal_match"]["workflow"]["id"] == "core-portfolio-weekly"
    if no_api:
        assert result["primary_workflow"] is None
        assert result["goal_match"]["runnability"] == "blocked"
    else:
        assert result["primary_workflow"]["id"] == "core-portfolio-weekly"
        assert result["no_api_path"] is False


@pytest.mark.parametrize(
    "source",
    [
        "not from a saved Alpaca positions JSON",
        "saved Alpaca positions JSON is not available",
        "saved Alpaca positions JSON is unavailable",
    ],
)
def test_negated_alpaca_saved_input_without_output(
    repo_metadata: dict[str, Any], source: str
) -> None:
    result = recommend("Review my portfolio; " + source, repo_metadata)
    assert result["primary_workflow"]["id"] == "core-portfolio-weekly"


@pytest.mark.parametrize(
    "query",
    [
        "Review my portfolio and save JSON in holdings.json",
        "Review my portfolio and output JSON in positions.json",
        "保有銘柄を確認し保存したポジションJSONで出力",
    ],
)
def test_json_output_destination_is_not_an_input(repo_metadata: dict[str, Any], query: str) -> None:
    result = recommend(query, repo_metadata)
    assert result["primary_workflow"]["id"] == "core-portfolio-weekly"


# ---------------------------------------------------------------------------
# Position-sizing calculator routing (Issue #1101)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "query,expected_id,expected_status,expected_no_api",
    [
        (
            "How many shares can I buy given my entry and stop?",
            "position-sizer",
            "production",
            False,
        ),
        (
            "先物の枚数を損切り幅から計算したい",
            "futures-position-sizer",
            "production",
            False,
        ),
        (
            "価格CSVから目標ボラティリティに合わせて保有比率を決めたい",
            "volatility-target-sizer",
            "experimental",
            False,
        ),
        (
            "Size a stock position with no API key",
            "position-sizer",
            "production",
            True,
        ),
        ("position-sizer", "position-sizer", "production", False),
        ("futures-position-sizer", "futures-position-sizer", "production", False),
        ("volatility-target-sizer", "volatility-target-sizer", "experimental", False),
    ],
    ids=[
        "en-equity-entry-stop",
        "ja-futures-stop-distance",
        "ja-vol-target-csv",
        "en-stock-no-api-constraint",
        "direct-id-position-sizer",
        "direct-id-futures-position-sizer",
        "direct-id-volatility-target-sizer",
    ],
)
def test_sizing_queries_and_ids_route_to_standalone_calculator(
    repo_metadata: dict[str, Any],
    bundled_metadata: dict[str, Any],
    query: str,
    expected_id: str,
    expected_status: str,
    expected_no_api: bool,
) -> None:
    result = recommend(query, repo_metadata)
    assert dumps(result) == dumps(recommend(query, bundled_metadata))
    assert result["primary_workflow"] is None
    assert result["secondary_workflows"] == []
    assert result["honest_gap"] is True
    assert result["no_api"] is expected_no_api
    assert result["no_api_path"] is None
    assert result["goal_match"]["persona"] == "position-sizing-calculator"
    assert result["goal_match"]["workflow"] is None
    assert result["goal_match"]["runnability"] == "unshipped"
    assert result["goal_match"]["missing_requirements"] == []
    assert result["skillset"]["id"] == "trade-planning"
    assert result["skillset"]["manifest_status"] == "deferred"
    assert result["setup_bundle"] == {
        "required": [],
        "recommended": [],
        "optional": [],
        "sources": [],
    }
    assert result["suggested_skills"]
    first = result["suggested_skills"][0]
    assert first["id"] == expected_id
    assert first["status"] == expected_status
    assert set(result["operational_roles"]) == {s["id"] for s in result["suggested_skills"]}
    assert result["note"] and "required inputs:" in result["note"]
    if expected_status == "experimental":
        assert "experimental" in result["note"]

    rendered = render_text(result)
    assert "Suggested skills:" in rendered
    suggested_lines = [line for line in rendered.splitlines() if line.startswith("  - ")]
    assert f"({expected_id})" in suggested_lines[0]
    if expected_status == "experimental":
        assert "[experimental]" in suggested_lines[0]


@pytest.mark.parametrize(
    "query",
    [
        "How should I size my position?",
        "I need a position sizing calculator",
        "ポジションサイズを計算したい",
        "Compare position-sizer and futures-position-sizer",
        "How many ES contracts can I trade given my entry and stop?",
        "How many contracts can I trade given my entry and stop?",
        "何枚買うか損切り幅から計算したい",
        "How many contracts should I buy with an ATR stop?",
    ],
    ids=[
        "en-ambiguous-position-size",
        "en-ambiguous-calculator",
        "ja-ambiguous-position-size",
        "en-two-direct-ids",
        "en-contract-unit-with-symbol-and-stop",
        "en-contract-unit-with-stop",
        "ja-contract-unit-with-stop",
        "en-contract-unit-with-atr",
    ],
)
def test_ambiguous_sizing_intent_shows_short_comparison(
    repo_metadata: dict[str, Any], bundled_metadata: dict[str, Any], query: str
) -> None:
    result = recommend(query, repo_metadata)
    assert dumps(result) == dumps(recommend(query, bundled_metadata))
    assert result["honest_gap"] is True
    assert result["primary_workflow"] is None
    assert result["goal_match"]["persona"] == "position-sizing-calculator"
    assert result["goal_match"]["runnability"] == "unshipped"
    assert [s["id"] for s in result["suggested_skills"]] == [
        "position-sizer",
        "futures-position-sizer",
        "volatility-target-sizer",
    ]
    vol_item = result["suggested_skills"][2]
    assert vol_item["status"] == "experimental"
    assert set(result["operational_roles"]) == {
        "position-sizer",
        "futures-position-sizer",
        "volatility-target-sizer",
    }
    note = result["note"] or ""
    assert "equity shares" in note and "stop distance or ATR" in note
    assert "futures contracts" in note and "tick and multiplier" in note
    assert "holding weight" in note and "annual volatility target" in note
    assert "experimental" in note
    assert "required inputs:" in note

    rendered = render_text(result)
    assert "Volatility Target Sizer (volatility-target-sizer) [experimental]" in rendered


def test_sizing_cli_json_and_text_preserve_first_calculator(
    capsys: pytest.CaptureFixture[str],
) -> None:
    args = ["--query", "How many shares can I buy given my entry and stop?"]
    assert main([*args, "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["suggested_skills"][0]["id"] == "position-sizer"
    assert payload["primary_workflow"] is None
    assert payload["honest_gap"] is True
    assert main([*args, "--format", "text"]) == 0
    output = capsys.readouterr().out
    assert "Position Sizer (position-sizer)" in output


@pytest.mark.parametrize(
    "query,expected_workflow",
    [
        (
            "I want to research and backtest a volatility target strategy",
            "strategy-research-pipeline",
        ),
        ("Review my portfolio from a CSV file", "portfolio-holdings-review"),
        (
            "Review my portfolio and calculate how many shares put 1% of my portfolio at risk.",
            "core-portfolio-weekly",
        ),
        ("Review my holdings and dividend candidates this week", "core-portfolio-weekly"),
        ("I want to fade a crowded futures position", "shapiro-contrarian"),
        ("Shapiro contrarian futures workflow with position sizing", "shapiro-contrarian"),
        ("シャピロ式の先物逆張りワークフローでサイズまで見たい", "shapiro-contrarian"),
    ],
    ids=[
        "research-preserved",
        "csv-portfolio-preserved",
        "explicit-review-with-risk-budget-preserved",
        "core-portfolio-preserved",
        "shapiro-crowded-futures-preserved",
        "shapiro-with-sizing-preserved",
        "ja-shapiro-preserved",
    ],
)
def test_sizing_persona_preserves_research_portfolio_and_shapiro_workflows(
    repo_metadata: dict[str, Any], query: str, expected_workflow: str
) -> None:
    result = recommend(query, repo_metadata)
    assert result["primary_workflow"] is not None
    assert result["primary_workflow"]["id"] == expected_workflow
    assert result["honest_gap"] is False


@pytest.mark.parametrize(
    "query,expected_id",
    [
        (
            "How many futures contracts can I trade with 1% of my portfolio at risk?",
            "futures-position-sizer",
        ),
        ("position-sizer with 1% of my portfolio at risk", "position-sizer"),
    ],
    ids=["futures-risk-budget", "direct-id-risk-budget"],
)
def test_portfolio_risk_budget_keeps_sizing_routing(
    repo_metadata: dict[str, Any], bundled_metadata: dict[str, Any], query: str, expected_id: str
) -> None:
    result = recommend(query, repo_metadata)
    assert dumps(result) == dumps(recommend(query, bundled_metadata))
    assert result["goal_match"]["persona"] == "position-sizing-calculator"
    assert result["goal_match"]["workflow"] is None
    assert result["goal_match"]["runnability"] == "unshipped"
    assert result["primary_workflow"] is None
    assert result["secondary_workflows"] == []
    assert result["honest_gap"] is True
    assert [s["id"] for s in result["suggested_skills"]] == [expected_id]


@pytest.mark.parametrize(
    "query",
    [
        "How many futures contracts can I trade if 1% of my portfolio is at risk?",
        "How many futures contracts can I trade if 1% of my portfolio will be at risk?",
        "What position size should I use with 1% of my portfolio at risk?",
        "How many contracts can I trade with 1% of my portfolio at risk?",
    ],
    ids=["copula-is", "copula-will-be", "position-size-term", "how-many-contracts"],
)
def test_portfolio_risk_budget_variants_route_to_sizing(
    repo_metadata: dict[str, Any], bundled_metadata: dict[str, Any], query: str
) -> None:
    result = recommend(query, repo_metadata)
    assert dumps(result) == dumps(recommend(query, bundled_metadata))
    assert result["goal_match"]["persona"] == "position-sizing-calculator"


@pytest.mark.parametrize(
    "query",
    [
        "Is 1% of my portfolio at risk with a high-ATR stock?",
        "Is 1% of my portfolio at risk with futures exposure?",
        "Should I cut position size now that 5% of my portfolio is at risk from a market top?",
        "Is 5% of my portfolio at risk from concentration? How many shares should I trim?",
        "How many contracts for a SPY put 1% of my portfolio at risk?",
    ],
    ids=[
        "high-atr-substring",
        "futures-exposure",
        "risk-state-not-budget",
        "risk-question-then-trim",
        "put-option-keeps-route",
    ],
)
def test_portfolio_risk_question_without_sizing_persona_stays_dividend(
    repo_metadata: dict[str, Any], bundled_metadata: dict[str, Any], query: str
) -> None:
    result = recommend(query, repo_metadata)
    assert dumps(result) == dumps(recommend(query, bundled_metadata))
    assert result["goal_match"]["persona"] == "dividend-long-term-investor"


@pytest.mark.parametrize(
    "query",
    [
        "Review my portfolio",
        "Review my portfolio allocation",
        "Review my portfolio with 1% at risk",
        "Review my portfolio and calculate how many shares put 1% of my portfolio at risk.",
    ],
    ids=["plain", "allocation", "no-sizing-intent", "explicit-review-with-risk-budget"],
)
def test_portfolio_reviews_keep_dividend_persona(
    repo_metadata: dict[str, Any], bundled_metadata: dict[str, Any], query: str
) -> None:
    result = recommend(query, repo_metadata)
    assert dumps(result) == dumps(recommend(query, bundled_metadata))
    assert result["goal_match"]["persona"] == "dividend-long-term-investor"
    assert result["primary_workflow"]["id"] == "core-portfolio-weekly"
    assert result["honest_gap"] is False


@pytest.mark.parametrize(
    "query",
    [
        "How many contracts for a SPY put 1% of my portfolio at risk?",
        "How many shares do I need for a SPY put 1% of my portfolio at risk?",
    ],
    ids=["put-contract-risk-budget", "hedge-shares-risk-budget"],
)
def test_option_intent_excludes_portfolio_risk_budget_sizing(
    repo_metadata: dict[str, Any], bundled_metadata: dict[str, Any], query: str
) -> None:
    result = recommend(query, repo_metadata)
    assert dumps(result) == dumps(recommend(query, bundled_metadata))
    assert result["goal_match"]["persona"] != "position-sizing-calculator"
    assert result["suggested_skills"] == []


@pytest.mark.parametrize(
    "query",
    [
        "How many shares should I buy if I risk 1% of my account?",
        "How many shares should I buy if I put 1% of my account at risk?",
        "Calculate my equity position size with a 2 dollar stop distance; I put 1% at risk.",
        "How many shares can I buy if I can only put $100 at risk?",
        "How many shares should I buy if I am willing to put 0.5% of my account at risk?",
        "How many shares should I buy if I am willing to put 1% of my portfolio at risk?",
        "How many shares should I buy if I risk 1% of my portfolio?",
        "How many shares can I buy if my stop puts 1% of my account at risk?",
        "How many shares should I buy with 1% of my account put at risk?",
        "How many shares should I buy if 1% is put at risk?",
        "I want to put my stop at $95. How many shares should I buy?",
        "How many shares should I buy if I call my broker?",
        "Put my stop at $95 and calculate how many shares I should buy.",
        "Please put the stop loss at $95, then calculate how many shares I can buy.",
        "Calculate how many shares I should buy. Put a stop at $95.",
        "How many shares should I buy if she puts her stop at $95?",
        "How many shares should I buy if my stop puts $100 at risk?",
        "Calculate how many shares I can buy before my broker calls me.",
        "Calculate how many shares I can buy before our brokers call us.",
        "How many shares should I buy? Call the adviser before placing the trade.",
        "Call my broker, put my stop at $95, then calculate how many shares I can buy.",
        "Put the stop at $95, calculate how many shares I can buy, then call my broker.",
        "How many shares can I buy if she calls me after I put 1% at risk?",
        "How many shares can I buy if I put 1% at risk before the broker calls me?",
        "How many shares should I buy if I need to put $100 at risk?",
        "How many shares can I buy before my broker calls me about the stop?",
        "How many shares can I buy before the adviser calls us to discuss the entry?",
        "How many shares can I buy if I hedge currency risk? Call my broker.",
        "Calculate how many shares I can buy before my broker calls me in five minutes.",
        "Calculate how many shares I can buy before my colleague calls me in 20 minutes.",
        "Calculate how many shares I can buy before our brokers call us within an hour.",
        "Call my broker tomorrow and calculate how many shares I should buy.",
        "Call my broker tomorrow morning and calculate how many shares I should buy.",
        "Call my broker later and calculate how many shares I should buy.",
        "Call my broker in a few minutes and calculate how many shares I should buy.",
        "Call my broker within fifteen minutes and calculate how many shares I should buy.",
        "Call my broker in twenty-five minutes and calculate how many shares I should buy.",
        "Call my broker next Tuesday and calculate how many shares I should buy.",
        "Call my broker on Monday and calculate how many shares I should buy.",
        "Call my broker this afternoon and calculate how many shares I should buy.",
        "Call my broker at 9:30 am tomorrow and calculate how many shares I should buy.",
        "Calculate how many shares I should buy and call my broker.",
        "Calculate how many shares I should buy then call my broker tomorrow.",
        "Calculate how many shares I can sell and call my broker.",
        "Calculate how many shares I can sell then call my broker tomorrow.",
        "Calculate how many shares I can hedge and call my broker.",
        "Calculate how many shares I should buy please call my broker.",
        "Calculate how many shares I should buy and put my stop at $95.",
    ],
)
def test_equity_sizing_with_ordinary_verbs(
    query: str, repo_metadata: dict[str, Any], bundled_metadata: dict[str, Any]
) -> None:
    result = recommend(query, repo_metadata, no_api=True)
    assert dumps(result) == dumps(recommend(query, bundled_metadata, no_api=True))
    assert result["goal_match"]["persona"] == "position-sizing-calculator"
    assert [s["id"] for s in result["suggested_skills"]] == ["position-sizer"]
    assert result["primary_workflow"] is None
    assert result["honest_gap"] is True
    assert set(result["operational_roles"]) == {"position-sizer"}
    assert "Position Sizer (position-sizer)" in render_text(result)


@pytest.mark.parametrize(
    "query",
    [
        "How many options contracts should I buy?",
        "How many call contracts should I buy?",
        "How many put contracts can I trade?",
        "How many contracts for SPY puts?",
        "How many contracts for a SPY put if I put 1% at risk?",
        "How many contracts for a SPY put 1% out of the money?",
        "How many shares do I need for a SPY put at risk of assignment?",
        "How many contracts for a SPY $500 put at risk of assignment?",
        "If I put 1% at risk, how many shares do I need to hedge a put?",
        "How many contracts for a SPY call?",
        "Call my broker, then calculate how many shares I need to hedge a SPY call.",
        "How many shares do I need to hedge a SPY call before I call my broker?",
        "Put my stop at $95 and calculate how many contracts for a SPY put.",
        "How many contracts for a SPY put? Put my stop at $95.",
        "How many shares do I need for covered calls before the broker calls me?",
        "The broker calls me: how many shares do I need for covered calls?",
        "How many shares hedge a put if I put 1% at risk and call my broker?",
        "Call my broker, put 1% at risk, and calculate how many shares hedge a put.",
        "How many shares do I need for a SPY put 1% of my portfolio at risk?",
        "How many shares do I need for a SPY $500 put 1% at risk?",
        "How many shares do I need to hedge the call?",
        "How many shares do I need to hedge puts?",
        "Calculate how many shares I need for put contracts before I call the broker.",
        "Calculate how many shares I need for call options before the broker calls me.",
        "Put my stop at $95. SPYのコールの枚数を計算したい",
        "Call my broker. プットの枚数計算",
        "How many shares do I need to hedge exposure to puts?",
        "How many shares do I need to hedge exposure to calls?",
        "How many shares do I need to hedge exposure to a put?",
        "How many shares do I need to hedge exposure to a call?",
        "How many shares can calls hedge?",
        "How many shares could puts hedge?",
        "How many shares do I need to hedge a SPY call my broker sold?",
        "How many shares do I need to hedge calls my broker sold?",
        "How many shares do I need to hedge calls you sold?",
        "How many shares do I need to hedge calls my adviser recommended?",
        "How many shares do I need to hedge calls my broker at the firm sold?",
        "Call my broker, then calculate how many shares hedge exposure to puts.",
        "How many shares hedge exposure to calls? Call my broker.",
        "Put my stop at $95 and calculate how many shares hedge calls my broker sold.",
        "How many shares hedge a SPY call you sold before I put my stop at $95?",
        "Calculate how many shares offset calls my broker tomorrow sells.",
        "Calculate how many shares offset calls you yesterday sold.",
        "Calculate how many shares offset calls my broker in five minutes sells.",
        "Calculate how many shares offset calls my broker at the firm sold.",
        "How many shares hedge calls my broker in five minutes will sell?",
        "Call my broker tomorrow and calculate how many shares hedge exposure to puts.",
        "How many shares hedge a SPY call you sold? Call my broker in five minutes.",
        "How many shares should I buy to hedge SPY calls my broker sold?",
        "Calculate how many shares I should buy and call my broker; I need to hedge a put.",
        "How many shares hedge SPY calls my broker sold? Buy shares and call my broker.",
        "Calculate how many shares I should buy then call my broker tomorrow about the calls you sold.",
        "How many contracts for a SPY put can I trade given my entry and stop?",
        "プットを何枚買うか損切り幅から計算したい",
        "How many contracts should I buy for an iron condor?",
        "How many contracts should I buy for a bull call debit spread?",
        "SPYのコールの枚数を計算したい",
        "プットの枚数計算",
        "アイアンコンドルの枚数を計算したい",
        "What is a futures contract?",
        "オプションの枚数を計算したい",
    ],
)
def test_non_futures_sizing_intent(
    query: str,
    repo_metadata: dict[str, Any],
    bundled_metadata: dict[str, Any],
) -> None:
    result = recommend(query, repo_metadata)
    assert dumps(result) == dumps(recommend(query, bundled_metadata))
    assert result["goal_match"]["persona"] != "position-sizing-calculator"
    assert result["suggested_skills"] == []


@pytest.mark.parametrize(
    "query,expected_id",
    [
        ("position-sizer with a protective put", "position-sizer"),
        ("futures-position-sizer before I call my broker", "futures-position-sizer"),
        ("volatility-target-sizer and call options", "volatility-target-sizer"),
    ],
)
def test_direct_sizing_ids_keep_explicit_override(
    query: str, expected_id: str, repo_metadata: dict[str, Any], bundled_metadata: dict[str, Any]
) -> None:
    result = recommend(query, repo_metadata)
    assert dumps(result) == dumps(recommend(query, bundled_metadata))
    assert result["goal_match"]["persona"] == "position-sizing-calculator"
    assert [s["id"] for s in result["suggested_skills"]] == [expected_id]


@pytest.mark.parametrize(
    "query,expected_id",
    [
        (
            "How many futures contracts can I trade given my entry and stop?",
            "futures-position-sizer",
        ),
        ("How many shares can I buy given my entry and stop?", "position-sizer"),
        ("何株買うか損切り幅から計算したい", "position-sizer"),
        ("Size an equity position with an ATR stop; contract details follow.", "position-sizer"),
        (
            "futures-position-sizer for contract sizing from entry and stop",
            "futures-position-sizer",
        ),
        ("volatility-target-sizer for contracts with an ATR stop", "volatility-target-sizer"),
        ("position-sizer for contracts given my entry and stop", "position-sizer"),
        (
            "How many contracts should I trade with an ATR stop and a target volatility?",
            "volatility-target-sizer",
        ),
        (
            "Calculate my position size from entry and stop; contractual limits apply.",
            "position-sizer",
        ),
    ],
)
def test_contract_unit_keeps_explicit_calculator(
    query: str, expected_id: str, repo_metadata: dict[str, Any], bundled_metadata: dict[str, Any]
) -> None:
    result = recommend(query, repo_metadata)
    assert dumps(result) == dumps(recommend(query, bundled_metadata))
    assert result["goal_match"]["persona"] == "position-sizing-calculator"
    assert [s["id"] for s in result["suggested_skills"]] == [expected_id]


@pytest.mark.parametrize(
    "query,is_equity",
    [
        ("Put my stop at $95 and calculate how many shares I should buy.", True),
        ("Calculate how many shares I can buy before my broker calls me.", True),
        ("How many shares hedge a SPY put before I put my stop at $95?", False),
        ("Call my broker. How many shares hedge a SPY call?", False),
    ],
)
def test_sizing_verb_cli_json_and_text(
    query: str, is_equity: bool, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["--query", query, "--no-api"]
    assert main([*args, "--format", "json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert [s["id"] for s in result["suggested_skills"]] == (
        ["position-sizer"] if is_equity else []
    )
    assert main([*args, "--format", "text"]) == 0
    rendered = capsys.readouterr().out
    assert ("Position Sizer (position-sizer)" in rendered) is is_equity


@pytest.mark.parametrize(
    "query,expected_id,expected_status",
    [
        ("futures-position-sizer with an ATR stop", "futures-position-sizer", "production"),
        ("先物の枚数をATRで計算したい", "futures-position-sizer", "production"),
        (
            "volatility-target-sizer with a trend multiplier",
            "volatility-target-sizer",
            "experimental",
        ),
        ("How many futures contracts should I buy?", "futures-position-sizer", "production"),
    ],
    ids=[
        "direct-futures-id-beats-atr",
        "ja-futures-beats-atr",
        "direct-vol-id-beats-trend-multiplier",
        "explicit-futures-contracts",
    ],
)
def test_explicit_sizing_id_and_instrument_beat_modifiers(
    repo_metadata: dict[str, Any],
    bundled_metadata: dict[str, Any],
    query: str,
    expected_id: str,
    expected_status: str,
) -> None:
    result = recommend(query, repo_metadata)
    assert dumps(result) == dumps(recommend(query, bundled_metadata))
    assert result["goal_match"]["persona"] == "position-sizing-calculator"
    assert result["suggested_skills"]
    first = result["suggested_skills"][0]
    assert first["id"] == expected_id
    assert first["status"] == expected_status

    rendered = render_text(result)
    suggested_lines = [line for line in rendered.splitlines() if line.startswith("  - ")]
    assert f"({expected_id})" in suggested_lines[0]
    if expected_status == "experimental":
        assert "[experimental]" in suggested_lines[0]


@pytest.mark.parametrize(
    "query",
    [
        "How many contracts should I buy?",
        "枚数を計算したい",
    ],
    ids=[
        "en-generic-contract-count",
        "ja-generic-contract-count",
    ],
)
def test_ambiguous_generic_contract_count_shows_comparison(
    repo_metadata: dict[str, Any],
    bundled_metadata: dict[str, Any],
    query: str,
) -> None:
    result = recommend(query, repo_metadata)
    assert dumps(result) == dumps(recommend(query, bundled_metadata))
    assert result["goal_match"]["persona"] == "position-sizing-calculator"
    assert len(result["suggested_skills"]) == 3
    assert [s["id"] for s in result["suggested_skills"]] == [
        "position-sizer",
        "futures-position-sizer",
        "volatility-target-sizer",
    ]
    assert result["note"] and "ambiguous" in result["note"]
