"""Generate `docs/en/quality-dashboard.md` and `docs/ja/quality-dashboard.md`.

The dashboard summarises the catalog's quality posture for the docs site. It
must read **only committed artifacts** so regeneration is deterministic in CI;
runtime/CI-derived metrics resolve from the committed snapshot
`docs/assets/quality-dashboard-sources.json`, and anything the snapshot does not
carry renders as the canonical string "not-yet-measured" rather than being
omitted.

Usage:
    python3 scripts/generate_quality_dashboard.py            # regenerate both pages
    python3 scripts/generate_quality_dashboard.py --check    # drift gate (exit 1 on drift)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

import yaml
from generate_catalog_from_index import _find_integration
from validate_skills_index import VERIFICATION_AXES

NOT_YET_MEASURED = "not-yet-measured"
DUAL_AXIS_METHOD = "dual_axis_auto_skip_tests"
DUAL_AXIS_BANDS = ("90-100", "80-89", "70-79", "below-70")

DEFAULT_SNAPSHOT_PATH = "docs/assets/quality-dashboard-sources.json"
PROVIDERS = ("fmp", "finviz", "alpaca")
# Mirror generate_catalog_from_index.py semantics: an integration that is
# listed but `not_required` is shown as "Not used" in the catalog, so it must
# not count as a provider dependency here.
USED_REQUIREMENTS = frozenset({"required", "recommended", "optional"})

# Integration types that pull data from an external network/data source
# (API, broker, screener, or web fetch). Integrations typed as local_file /
# image / calculation are treated as offline / pure-calculation.
EXTERNAL_TYPES = frozenset({"api", "market_data", "screener", "broker", "web"})


# ---------------------------------------------------------------------------
# Input loaders (committed artifacts only)
# ---------------------------------------------------------------------------


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_index(project_root: Path) -> dict[str, Any]:
    return _read_yaml(project_root / "skills-index.yaml")


def load_policy(project_root: Path) -> dict[str, Any]:
    return _read_yaml(project_root / "config/ci-test-policy.yaml")


def load_replay_coverage(project_root: Path) -> dict[str, Any]:
    return _read_yaml(project_root / "examples/workflows/replay-coverage.yaml")


def load_snapshot(project_root: Path) -> dict[str, Any]:
    path = project_root / DEFAULT_SNAPSHOT_PATH
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# Metric computation
# ---------------------------------------------------------------------------


def _parse_date(value: Any) -> date | None:
    """Parse an ISO date/datetime into a date; return None when not parseable."""
    if not isinstance(value, str):
        return None
    head = value[:10]
    if len(head) != 10 or head[4] != "-" or head[7] != "-":
        return None
    try:
        return date.fromisoformat(head)
    except ValueError:
        return None


def _is_executable(project_root: Path, skill_id: str) -> bool:
    """Mirror ci_test_matrix.executable_test_inventory for catalog skills."""
    scripts = project_root / "skills" / skill_id / "scripts"
    return any(
        p.is_file() and p.name != "__init__.py" and "tests" not in p.relative_to(scripts).parts
        for p in scripts.rglob("*.py")
    )


def _has_tests(project_root: Path, skill_id: str) -> bool:
    # Match ci_test_matrix discovery without requiring its packaging dependencies.
    skill = project_root / "skills" / skill_id
    return any(
        candidate.is_file()
        for directory in ("scripts/tests", "tests")
        for candidate in (skill / directory).glob("test_*.py")
    )


def catalog_fingerprint(project_root: Path) -> str:
    """Bind provenance to every static input consumed by this generator."""
    digest = hashlib.sha256()
    for relative in (
        "skills-index.yaml",
        "config/ci-test-policy.yaml",
        "examples/workflows/replay-coverage.yaml",
    ):
        path = project_root / relative
        digest.update(relative.encode() + b"\0")
        digest.update(path.read_bytes() if path.exists() else b"<missing>")
        digest.update(b"\0")
    for skill in load_index(project_root).get("skills", []):
        sid = skill["id"]
        digest.update(
            json.dumps(
                [sid, _is_executable(project_root, sid), _has_tests(project_root, sid)]
            ).encode()
        )
    return digest.hexdigest()


def verification_counts(skills: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    axes = {}
    for axis in sorted(VERIFICATION_AXES):
        axes[axis] = {
            status: sum(
                s.get("verification", {}).get(axis, "not_verified") == status
                for s in skills
                if s.get("status") == "production"
            )
            for status in ("passed", "not_verified", "not_applicable")
        }
    return axes


def compute_metrics(project_root: Path) -> dict[str, Any]:
    """Return all dashboard metrics, resolved from committed sources + snapshot."""
    index = load_index(project_root)
    policy = load_policy(project_root)
    replay = load_replay_coverage(project_root)
    snapshot = load_snapshot(project_root)

    skills = index.get("skills") or []
    provenance = dict(snapshot.get("input_provenance") or {})
    catalog_source = provenance.get("catalog") or {}
    if catalog_source.get("content_sha256") != catalog_fingerprint(project_root):
        # Static metrics below use the current files, not the historical snapshot.
        # Old snapshots without a fingerprint cannot attribute those current files.
        provenance.pop("catalog", None)

    # Verification and lifecycle counts must refer to the same catalog.
    provenance["production_verification_declarations"] = dict(
        provenance.get("catalog") or {"source": "skills-index.yaml"}
    )

    production = sum(1 for s in skills if s.get("status") == "production")
    beta = sum(1 for s in skills if s.get("status") == "beta")
    other_status = len(skills) - production - beta
    knowledge_only = sum(1 for s in skills if s.get("knowledge_only") is True)
    executable_ids = {s["id"] for s in skills if _is_executable(project_root, s["id"])}
    executable = len(executable_ids)
    has_tests_map = {s["id"]: _has_tests(project_root, s["id"]) for s in skills}
    executable_with_tests = sum(has_tests_map[sid] for sid in executable_ids)
    executable_without_tests = executable - executable_with_tests

    provider_counts = {"fmp": 0, "finviz": 0, "alpaca": 0, "other_external": 0, "offline": 0}
    for s in skills:
        uses_paid = False
        for p in PROVIDERS:
            entry = _find_integration(s, p)
            if entry is not None and entry.get("requirement", "unknown") in USED_REQUIREMENTS:
                provider_counts[p] += 1
                uses_paid = True
        if uses_paid:
            continue
        # A skill that does not use FMP/FINVIZ/Alpaca may still pull from an
        # external source (CoinGecko, WebSearch, yfinance, SEC EDGAR, ...) or be
        # fully offline. Distinguish the two so the "offline" count is accurate.
        uses_external = any(
            i.get("requirement", "unknown") in USED_REQUIREMENTS and i.get("type") in EXTERNAL_TYPES
            for i in (s.get("integrations") or [])
        )
        provider_counts["other_external" if uses_external else "offline"] += 1

    covered = replay.get("covered") or {}
    deferred = replay.get("deferred") or {}
    replay_total = len(covered) + len(deferred)
    replay_covered = len(covered)

    allowed_failures = policy.get("allowed_failures") or {}
    agg = policy.get("aggregate_coverage") or {}
    agg_target = agg.get("target")
    waiver = agg.get("waiver")
    agg_floor = waiver.get("floor") if waiver else agg_target

    as_of = snapshot.get("as_of", NOT_YET_MEASURED)
    as_of_date = _parse_date(as_of)

    per_skill_coverage = snapshot.get("per_skill_coverage_pct") or {}
    beta_since_raw = snapshot.get("beta_since") or {}

    days_in_beta: dict[str, Any] = {}
    for s in skills:
        sid = s.get("id", "")
        if s.get("status") != "beta":
            continue
        since = beta_since_raw.get(sid)
        since_date = _parse_date(since)
        if as_of_date is not None and since_date is not None and since_date <= as_of_date:
            days_in_beta[sid] = (as_of_date - since_date).days
        else:
            days_in_beta[sid] = NOT_YET_MEASURED

    def snapshot_value(key: str) -> Any:
        if key in snapshot:
            return snapshot[key]
        return NOT_YET_MEASURED

    drift = snapshot.get("drift_status") or {}

    skills_meta = []
    for s in skills:
        sid = s.get("id", "")
        is_knowledge = s.get("knowledge_only") is True
        skills_meta.append(
            {
                "id": sid,
                "display_name": s.get("display_name", sid),
                "status": s.get("status", ""),
                "knowledge_only": is_knowledge,
                "executable": sid in executable_ids,
                "has_tests": has_tests_map.get(sid, False),
            }
        )

    return {
        "as_of": as_of,
        "input_provenance": provenance,
        "verification_declarations": verification_counts(skills),
        "executed_smoke_count": snapshot_value("executed_smoke_count"),
        "latest_successful_live_sample": snapshot_value("latest_successful_live_sample"),
        "skills_meta": skills_meta,
        "total_skills": len(skills),
        "production": production,
        "beta": beta,
        "other_status": other_status,
        "knowledge_only": knowledge_only,
        "executable": executable,
        "executable_with_tests": executable_with_tests,
        "executable_without_tests": executable_without_tests,
        "has_tests": has_tests_map,
        "provider_counts": provider_counts,
        "replay_workflows_total": replay_total,
        "replay_workflows_covered": replay_covered,
        "workflow_replay": snapshot_value("workflow_replay"),
        "replay_deferred_count": len(deferred),
        "allowed_failures_count": len(allowed_failures),
        "allowed_failures": allowed_failures,
        "aggregate_coverage_target": agg_target,
        "aggregate_coverage_floor": agg_floor,
        "per_skill_coverage": per_skill_coverage,
        "days_in_beta": days_in_beta,
        "dual_axis_score_distribution": snapshot_value("dual_axis_score_distribution"),
        "open_high_severity_issues": snapshot_value("open_high_severity_issues"),
        "last_successful_ci_timestamp": snapshot_value("last_successful_ci_timestamp"),
        "drift_status": {
            "package": drift.get("package", NOT_YET_MEASURED),
            "docs": drift.get("docs", NOT_YET_MEASURED),
            "navigator": drift.get("navigator", NOT_YET_MEASURED),
        },
    }


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------


def _fmt_pct(value: Any) -> str:
    if value is NOT_YET_MEASURED or value is None or not isinstance(value, (int, float)):
        return "not yet measured"
    return f"{value:.1f}%"


def _fmt_replay(value: Any, source: dict[str, Any]) -> str:
    if not isinstance(value, dict) or not all(
        source.get(k) for k in ("commit", "measured_at", "source")
    ):
        return NOT_YET_MEASURED
    passed, covered = value.get("passed"), value.get("covered")
    if (
        type(passed) is not int
        or type(covered) is not int
        or not (0 <= passed <= covered and covered > 0)
    ):
        return NOT_YET_MEASURED
    return f"{passed} / {covered}"


def _fmt_days(value: Any) -> str:
    if value is NOT_YET_MEASURED or value is None or not isinstance(value, (int, float)):
        return "not yet measured"
    return f"{value} days"


def format_dual_axis_distribution(value: Any) -> str:
    """Format the deterministic auto-axis distribution or the unknown marker."""
    if not isinstance(value, dict) or value.get("method") != DUAL_AXIS_METHOD:
        return NOT_YET_MEASURED
    bands = value.get("bands")
    total = value.get("total")
    if not isinstance(bands, dict) or set(bands) != set(DUAL_AXIS_BANDS):
        return NOT_YET_MEASURED
    if isinstance(total, bool) or not isinstance(total, int) or total < 0:
        return NOT_YET_MEASURED
    counts: list[int] = []
    for key in DUAL_AXIS_BANDS:
        count = bands[key]
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            return NOT_YET_MEASURED
        counts.append(count)
    if sum(counts) != total:
        return NOT_YET_MEASURED
    return (
        f"90-100: {counts[0]}; 80-89: {counts[1]}; 70-79: {counts[2]}; "
        f"<70: {counts[3]} (n={total}; auto-axis, tests skipped)"
    )


def _escape(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("|", "\\|")
        .replace("*", "\\*")
        .replace("_", "\\_")
        .replace("`", "\\`")
        .replace("!", "\\!")
        .replace("[", "\\[")
        .replace("]", "\\]")
        .replace("\n", " ")
        .strip()
    )


def _frontmatter(lang: str) -> str:
    if lang == "en":
        return (
            "---\n"
            "layout: page\n"
            "parent: English\n"
            "title: Quality Dashboard\n"
            "nav_order: 3\n"
            "permalink: /en/quality-dashboard/\n"
            "lang_peer: /ja/quality-dashboard/\n"
            "generated: true\n"
            "---\n"
        )
    return (
        "---\n"
        "layout: page\n"
        "parent: 日本語\n"
        "title: 品質ダッシュボード\n"
        "nav_order: 3\n"
        "permalink: /ja/quality-dashboard/\n"
        "lang_peer: /en/quality-dashboard/\n"
        "generated: true\n"
        "---\n"
    )


L = {
    "en": {
        "title": "Quality Dashboard",
        "notice": "Auto-generated by `scripts/generate_quality_dashboard.py`. Do not edit by hand.",
        "as_of": "Snapshot as of:",
        "lifecycle": "Lifecycle",
        "coverage": "Test coverage",
        "replay": "End-to-end replay",
        "deps": "Dependencies",
        "beta_pipeline": "Beta pipeline",
        "per_skill": "Per-skill status",
        "runtime": "Runtime metrics (snapshot)",
        "total": "Total",
        "production": "production",
        "beta": "beta",
        "knowledge_only": "Knowledge-only",
        "executable": "Executable",
        "with_tests": "Executable with tests",
        "without_tests": "Executable without tests",
        "agg_target": "Aggregate coverage target",
        "agg_floor": "Aggregate coverage floor",
        "agg_waiver": "Aggregate waiver floor",
        "inventory_note": (
            "Knowledge-only is a catalog label. Executable skills contain Python code "
            "outside tests and package initializers. Test presence counts files matching "
            "`test_*.py` in `scripts/tests/` or `tests/`, regardless of test results."
        ),
        "test_share": "Executable skills with tests",
        "expires": "Expires",
        "unmeasured": "not yet measured",
        "allowed_failures": "Allowed failures",
        "target_zero": "target 0",
        "covered_workflows": "Workflows listed in replay inventory (not an execution measurement)",
        "passed_workflows": "Workflows passing both offline replays in CI (required-only and full-path)",
        "provider": "Provider",
        "count": "Count",
        "none_provider": "offline (no external data source)",
        "other_external_provider": "other external provider",
        "beta_skill": "Skill",
        "beta_days": "Days in beta",
        "skill": "Skill",
        "status": "Status",
        "exec_col": "Executable",
        "tests_col": "Tests",
        "coverage_col": "Coverage",
        "yes": "yes",
        "no": "no",
        "other": "other",
        "metric": "Metric",
        "value": "Value",
        "dual_axis": "Dual-axis score distribution",
        "issues": "Open high-severity issues",
        "last_ci": "Last successful CI",
        "pkg_drift": "Package drift",
        "docs_drift": "Docs drift",
        "nav_drift": "Navigator drift",
    },
    "ja": {
        "title": "品質ダッシュボード",
        "notice": "本セクションは `scripts/generate_quality_dashboard.py` により自動生成されます。手動編集しないでください。",
        "as_of": "スナップショット基準日:",
        "lifecycle": "ライフサイクル",
        "coverage": "テストカバレッジ",
        "replay": "E2E リプレイ",
        "deps": "依存関係",
        "beta_pipeline": "ベータパイプライン",
        "per_skill": "スキル別ステータス",
        "runtime": "ランタイム指標（スナップショット）",
        "total": "合計",
        "production": "本番",
        "beta": "ベータ",
        "knowledge_only": "知識のみ",
        "executable": "実行可能",
        "with_tests": "実行可能・テストあり",
        "without_tests": "実行可能・テストなし",
        "agg_target": "全体カバレッジ目標",
        "agg_floor": "全体カバレッジ下限",
        "agg_waiver": "全体カバレッジ免除下限",
        "inventory_note": (
            "「知識のみ」はカタログの分類です。実行可能なスキルにはテストとパッケージ初期化用ファイルを除く"
            "Python コードがあります。テストの有無は `scripts/tests/` または `tests/` 直下の "
            "`test_*.py` で判定します。合否はこの集計に含めません。"
        ),
        "test_share": "テストがある実行可能スキルの割合",
        "expires": "期限",
        "unmeasured": "未測定",
        "allowed_failures": "許容失敗",
        "target_zero": "目標 0",
        "covered_workflows": "リプレイ一覧のワークフロー数（実行結果の測定ではありません）",
        "passed_workflows": "CIで両方のオフラインリプレイ（必須手順のみ・全手順）に合格したワークフロー数",
        "provider": "プロバイダ",
        "count": "件数",
        "none_provider": "オフライン（外部データなし）",
        "other_external_provider": "その他の外部プロバイダ",
        "beta_skill": "スキル",
        "beta_days": "ベータ経過日数",
        "skill": "スキル",
        "status": "ステータス",
        "exec_col": "実行可能",
        "tests_col": "テスト",
        "coverage_col": "カバレッジ",
        "yes": "はい",
        "no": "いいえ",
        "other": "その他",
        "metric": "指標",
        "value": "値",
        "dual_axis": "Dual-axis スコア分布",
        "issues": "高深刻度の未解決 Issue",
        "last_ci": "直近の成功 CI",
        "pkg_drift": "パッケージ差分",
        "docs_drift": "ドキュメント差分",
        "nav_drift": "ナビゲータ差分",
    },
}


def _test_policy_lines(metrics: dict[str, Any], t: dict[str, str]) -> list[str]:
    total = metrics["executable"]
    tested = metrics["executable_with_tests"]
    share = f"{100 * tested / total:.1f}% ({tested}/{total})" if total else t["unmeasured"]
    lines = [
        f"- {t['test_share']}: {share}",
        f"- {t['allowed_failures']}: {metrics['allowed_failures_count']} ({t['target_zero']})",
    ]
    for entry, policy in sorted(metrics["allowed_failures"].items()):
        expiry = _parse_date(str(policy.get("expires_on")))
        deadline = expiry.isoformat() if expiry else t["unmeasured"]
        issue = policy.get("issue")
        reference = f" (#{issue})" if isinstance(issue, int) else ""
        lines.append(f"  - {_escape(entry)}{reference} — {t['expires']}: {deadline}")
    return lines


def render_page(metrics: dict[str, Any], lang: str) -> str:
    t = L[lang]
    buf: list[str] = []
    buf.append(_frontmatter(lang))
    buf.append("")
    buf.append(f"# {t['title']}")
    buf.append("")
    buf.append(f"> {t['notice']}")
    buf.append("")
    buf.append(f"{t['as_of']} `{_escape(str(metrics['as_of']))}`")
    buf.append("")

    # Lifecycle
    buf.append(f"## {t['lifecycle']}")
    buf.append("")
    buf.append(
        "| {total} | {production} | {beta} | {knowledge_only} | {executable} | {with_tests} | {without_tests} |".format(
            total=t["total"],
            production=t["production"],
            beta=t["beta"],
            knowledge_only=t["knowledge_only"],
            executable=t["executable"],
            with_tests=t["with_tests"],
            without_tests=t["without_tests"],
        )
    )
    buf.append("|---:|---:|---:|---:|---:|---:|---:|")
    buf.append(
        "| {total} | {production} | {beta} | {knowledge_only} | {executable} | {with_tests} | {without_tests} |".format(
            total=metrics["total_skills"],
            production=metrics["production"],
            beta=metrics["beta"],
            knowledge_only=metrics["knowledge_only"],
            executable=metrics["executable"],
            with_tests=metrics["executable_with_tests"],
            without_tests=metrics["executable_without_tests"],
        )
    )
    buf.append("")

    buf.extend([t["inventory_note"], ""])

    # Test coverage
    buf.append(f"## {t['coverage']}")
    buf.append("")
    buf.append(f"- {t['agg_target']}: {_fmt_pct(metrics['aggregate_coverage_target'])}")
    buf.append(f"- {t['agg_floor']}: {_fmt_pct(metrics['aggregate_coverage_floor'])}")
    buf.extend(_test_policy_lines(metrics, t))
    buf.append("")

    # End-to-end replay
    buf.append(f"## {t['replay']}")
    buf.append("")
    buf.append(
        f"- {t['covered_workflows']}: "
        f"{metrics['replay_workflows_covered']} / {metrics['replay_workflows_total']}"
    )
    result = _fmt_replay(
        metrics["workflow_replay"], metrics["input_provenance"].get("workflow_replay") or {}
    )
    buf.append(f"- {t['passed_workflows']}: {result}")
    buf.append("")

    # Dependencies
    buf.append(f"## {t['deps']}")
    buf.append("")
    buf.append(f"| {t['provider']} | {t['count']} |")
    buf.append("|---|---:|")
    for p in PROVIDERS:
        buf.append(f"| {p.upper()} | {metrics['provider_counts'][p]} |")
    buf.append(
        f"| {t['other_external_provider']} | {metrics['provider_counts']['other_external']} |"
    )
    buf.append(f"| {t['none_provider']} | {metrics['provider_counts']['offline']} |")
    buf.append("")

    # Beta pipeline
    buf.append(f"## {t['beta_pipeline']}")
    buf.append("")
    buf.append(
        "Days since the current beta period began on main, through the snapshot date (UTC)."
        if lang == "en"
        else "main で現在のベータ期間が始まった日から集計日までの経過日数です（UTC基準）。"
    )
    buf.append("")
    buf.append(f"| {t['beta_skill']} | {t['beta_days']} |")
    buf.append("|---|---:|")
    beta_days = metrics["days_in_beta"]
    for sid, days in sorted(beta_days.items()):
        buf.append(f"| `{sid}` | {_fmt_days(days)} |")
    buf.append("")

    # Per-skill status
    buf.append(f"## {t['per_skill']}")
    buf.append("")
    buf.append(
        "| {skill} | {status} | {exec_col} | {tests_col} | {coverage_col} |".format(
            skill=t["skill"],
            status=t["status"],
            exec_col=t["exec_col"],
            tests_col=t["tests_col"],
            coverage_col=t["coverage_col"],
        )
    )
    buf.append("|---|---|---|---|---|")
    for row in sorted(metrics["skills_meta"], key=lambda r: r["id"]):
        coverage = _fmt_pct(metrics["per_skill_coverage"].get(row["id"], NOT_YET_MEASURED))
        status = row["status"]
        if status == "production":
            status_disp = t["production"]
        elif status == "beta":
            status_disp = t["beta"]
        else:
            status_disp = f"{t['other']} ({_escape(status)})"
        exec_disp = t["yes"] if row["executable"] else t["no"]
        test_disp = t["yes"] if row["has_tests"] else t["no"]
        name = _escape(row["display_name"])
        buf.append(
            f"| **{name}** (`{row['id']}`) | {status_disp} | {exec_disp} | {test_disp} | {coverage} |"
        )
    buf.append("")

    # Input freshness is independent of generated-page drift.
    english = lang == "en"
    buf.append("## Input evidence" if english else "## 入力証跡")
    buf.append("")
    buf.append(
        "Collection time above is not the measurement time of every input. "
        "A matching generated page only proves reproducibility, not fresh evidence."
        if english
        else "上記の収集日時は各入力の測定日時とは異なります。生成ページの一致は再現性の確認であり、証跡の鮮度を保証しません。"
    )
    buf.append("")
    buf.append(
        "| Input | Measured commit | Measured / run updated at | Source |"
        if english
        else "| 入力 | 測定コミット | 測定 / 実行更新日時 | 出典 |"
    )
    buf.append("|---|---|---|---|")
    for key in (
        "catalog",
        "per_skill_coverage_pct",
        "beta_since",
        "dual_axis_score_distribution",
        "open_high_severity_issues",
        "last_successful_ci_timestamp",
        "drift_status",
        "production_verification_declarations",
        "executed_smoke_count",
        "workflow_replay",
        "latest_successful_live_sample",
    ):
        source = metrics["input_provenance"].get(key) or {}
        values = [source.get(k, NOT_YET_MEASURED) for k in ("commit", "measured_at", "source")]
        buf.append("| " + " | ".join(_escape(str(v)) for v in [key, *values]) + " |")
    buf.append("")
    buf.append("## Production verification declarations" if english else "## 本番スキルの検証宣言")
    buf.append("")
    buf.append(
        "Counts use the current production entries in skills-index.yaml. The generator does not repeat the audits."
        if english
        else "現在の skills-index.yaml で本番に指定されたスキルの検証宣言を集計しています。監査の再実行は行いません。"
    )
    buf.append("")
    buf.append("| Axis | passed | not_verified | not_applicable |")
    buf.append("|---|---:|---:|---:|")
    declarations = metrics["verification_declarations"]
    if not declarations:
        buf.append(
            f"| {NOT_YET_MEASURED} | {NOT_YET_MEASURED} | {NOT_YET_MEASURED} | {NOT_YET_MEASURED} |"
        )
    for axis, counts in sorted(declarations.items()):
        buf.append(
            "| "
            + " | ".join(
                _escape(str(v))
                for v in [
                    axis,
                    *(
                        counts.get(k, NOT_YET_MEASURED)
                        for k in ("passed", "not_verified", "not_applicable")
                    ),
                ]
            )
            + " |"
        )
    buf.append("")

    # Runtime metrics
    buf.append(f"## {t['runtime']}")
    buf.append("")
    buf.append(
        "High-severity count is a repository-wide P0/P1 title/label proxy, not per-skill release clearance."
        if english
        else "高深刻度件数はリポジトリ全体の P0/P1 タイトル・ラベルによる集計であり、各スキルのリリース承認ではありません。"
    )
    buf.append("")
    buf.append(
        "Drift rows show individual checks from the latest completed main push CI run. "
        "The smoke count includes executed commands in the latest completed nightly report, "
        "including failures and excluding skips."
        if english
        else "差分欄は main への push で直近に完了した CI の個別検査結果です。"
        "スモーク実行件数は直近に完了した夜間検査のコマンド数で、失敗を含み、スキップを除きます。"
    )
    buf.append("")
    buf.append(f"| {t['metric']} | {t['value']} |")
    buf.append("|---|---|")
    rows = [
        (t["as_of"], metrics["as_of"]),
        (t["dual_axis"], format_dual_axis_distribution(metrics["dual_axis_score_distribution"])),
        (t["issues"], metrics["open_high_severity_issues"]),
        (t["last_ci"], metrics["last_successful_ci_timestamp"]),
        (t["pkg_drift"], metrics["drift_status"]["package"]),
        (t["docs_drift"], metrics["drift_status"]["docs"]),
        (t["nav_drift"], metrics["drift_status"]["navigator"]),
        (
            "Executed smoke count" if english else "スモーク実行件数",
            metrics["executed_smoke_count"],
        ),
        (
            "Latest successful live-data sample" if english else "直近の成功ライブデータサンプル",
            metrics["latest_successful_live_sample"],
        ),
    ]
    for label, value in rows:
        buf.append(f"| {label} | {_escape(str(value))} |")
    buf.append("")

    if metrics["latest_successful_live_sample"] == NOT_YET_MEASURED:
        sample_issue = "https://github.com/tradermonty/claude-trading-skills/issues/506"
        buf.append(
            f"The [weekly live sample]({sample_issue}) needs a dated result from a successful "
            "provider run. CI and offline smoke tests cannot establish that date."
            if english
            else f"[週次ライブ検証]({sample_issue})の実測日は、外部データを取得して検証に成功した記録から集計します。"
            "CI やオフラインのスモークテストの成功日は使用しません。"
        )
        buf.append("")

    return "\n".join(buf)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _page_path(project_root: Path, lang: str) -> Path:
    return project_root / "docs" / lang / "quality-dashboard.md"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate the quality dashboard docs pages.")
    parser.add_argument(
        "--project-root",
        default=None,
        help="Repository root (defaults to the repo containing this script).",
    )
    parser.add_argument(
        "--lang",
        choices=("en", "ja", "all"),
        default="all",
        help="Which page(s) to regenerate (default: both).",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Exit 1 when the generated content differs from the on-disk pages.",
    )
    args = parser.parse_args(argv)

    root = Path(args.project_root) if args.project_root else Path(__file__).resolve().parents[1]
    if not (root / "skills-index.yaml").exists():
        print(f"error: skills-index.yaml not found under {root}", file=sys.stderr)
        return 1

    metrics = compute_metrics(root)
    langs = ("en", "ja") if args.lang == "all" else (args.lang,)

    drift: list[str] = []
    for lang in langs:
        # Normalize to exactly one trailing newline so the on-disk page matches
        # the generator output byte-for-byte (end-of-file-fixer strips extras).
        page = render_page(metrics, lang).rstrip("\n") + "\n"
        path = _page_path(root, lang)
        if args.check:
            if not path.exists():
                print(f"error: missing generated page: {path}", file=sys.stderr)
                drift.append(str(path))
            elif path.read_text(encoding="utf-8") != page:
                print(f"error: drift detected in {path}", file=sys.stderr)
                drift.append(str(path))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(page, encoding="utf-8")

    if drift:
        return 1
    if args.check:
        print("quality-dashboard: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
