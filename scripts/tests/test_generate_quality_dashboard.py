"""Tests for scripts/generate_quality_dashboard.py.

Verify the dashboard generator produces stable, schema-aware output built
only from committed artifacts, renders runtime metrics as "not yet measured"
rather than omitting them, and that --check correctly detects drift.
"""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS_DIR))

from generate_quality_dashboard import (  # noqa: E402
    DUAL_AXIS_METHOD,
    NOT_YET_MEASURED,
    _escape,
    compute_metrics,
    format_dual_axis_distribution,
    load_snapshot,
    main,
    render_page,
)

# ---------------------------------------------------------------------------
# Fixture builders
# ---------------------------------------------------------------------------

INDEX_YAML = """\
schema_version: 1
skills:
- id: alpha
  display_name: Alpha
  category: market-regime
  status: production
  integrations:
  - id: fmp
    type: api
    requirement: required
- id: beta-skill
  display_name: Beta Skill
  category: market-regime
  status: beta
  integrations:
  - id: finviz
    type: api
    requirement: recommended
- id: meta-skill
  display_name: Meta Skill
  category: market-regime
  status: production
  knowledge_only: true
  integrations: []
"""

POLICY_YAML = """\
schema_version: 1
aggregate_coverage:
  target: 75
  waiver:
    floor: 72
    target: 75
    expires_on: "2026-10-31"
    issue: 293
coverage:
  default_target: 70
allowed_failures: {}
"""

REPLAY_YAML = """\
schema_version: 1
covered:
  a:
    spec: a/replay.yaml
    variants:
    - required-only
  b:
    spec: b/replay.yaml
    variants:
    - full-path
deferred:
  c:
    issue: 294
    reason: Test deferral.
"""

SNAPSHOT_JSON = """\
{
  "schema_version": 1,
  "as_of": "2026-09-12T00:00:00Z",
  "per_skill_coverage_pct": { "alpha": 78.4 },
  "beta_since": { "beta-skill": "2026-01-10" },
  "dual_axis_score_distribution": "not-yet-measured",
  "open_high_severity_issues": "not-yet-measured",
  "last_successful_ci_timestamp": "not-yet-measured",
  "drift_status": { "package": "clean", "docs": "clean", "navigator": "clean" }
}
"""


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def make_project(root: Path, *, snapshot: bool = False, has_alpha_tests: bool = True) -> Path:
    """Create a minimal project tree and return the project root."""
    for rel, content in (
        ("skills-index.yaml", INDEX_YAML),
        ("config/ci-test-policy.yaml", POLICY_YAML),
        ("examples/workflows/replay-coverage.yaml", REPLAY_YAML),
    ):
        _write(root / rel, content)

    for sid in ("alpha", "beta-skill"):
        _write(root / "skills" / sid / "scripts/run.py", "")
    if has_alpha_tests:
        _write(
            root / "skills/alpha/scripts/tests/test_alpha.py",
            "def test_alpha():\n    assert True\n",
        )
    if snapshot:
        _write(root / "docs/assets/quality-dashboard-sources.json", SNAPSHOT_JSON)
    return root


# ---------------------------------------------------------------------------
# Loaders / metrics
# ---------------------------------------------------------------------------


def test_load_snapshot_returns_empty_dict_when_missing(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    assert load_snapshot(root) == {}


def test_load_snapshot_parses_values(tmp_path: Path) -> None:
    root = make_project(tmp_path, snapshot=True)
    snap = load_snapshot(root)
    assert snap["as_of"] == "2026-09-12T00:00:00Z"
    assert snap["per_skill_coverage_pct"]["alpha"] == 78.4
    assert snap["drift_status"]["package"] == "clean"


def test_compute_metrics_counts_lifecycle_and_executable(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    m = compute_metrics(root)
    assert m["total_skills"] == 3
    assert m["production"] == 2
    assert m["beta"] == 1
    assert m["knowledge_only"] == 1
    assert m["executable"] == 2
    assert m["executable_with_tests"] == 1
    assert m["executable_without_tests"] == 1


def test_compute_metrics_provider_counts(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    m = compute_metrics(root)
    assert m["provider_counts"] == {
        "fmp": 1,
        "finviz": 1,
        "alpaca": 0,
        "other_external": 0,
        "offline": 1,
    }


def test_compute_metrics_replay_coverage(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    m = compute_metrics(root)
    assert m["replay_workflows_total"] == 3
    assert m["replay_workflows_covered"] == 2


def test_compute_metrics_allowed_failures_from_policy(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    m = compute_metrics(root)
    assert m["allowed_failures_count"] == 0
    assert m["aggregate_coverage_target"] == 75
    assert m["aggregate_coverage_floor"] == 72


def test_retired_aggregate_waiver_falls_back_to_target(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    _write(
        root / "config/ci-test-policy.yaml",
        "aggregate_coverage:\n  target: 75\n  waiver: null\nallowed_failures: {}\n",
    )
    m = compute_metrics(root)
    assert m["aggregate_coverage_target"] == 75
    assert m["aggregate_coverage_floor"] == 75
    assert "75.0%" in render_page(m, "en")


def test_missing_aggregate_metrics_render_not_yet_measured(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    _write(root / "config/ci-test-policy.yaml", "allowed_failures: {}\n")
    m = compute_metrics(root)
    assert m["aggregate_coverage_target"] is None
    assert m["aggregate_coverage_floor"] is None
    page = render_page(m, "en")
    assert "not yet measured" in page
    assert "None%" not in page


def test_format_dual_axis_distribution_renders_valid_bands() -> None:
    value = {
        "method": DUAL_AXIS_METHOD,
        "total": 4,
        "bands": {"90-100": 1, "80-89": 1, "70-79": 1, "below-70": 1},
    }
    assert format_dual_axis_distribution(value) == (
        "90-100: 1; 80-89: 1; 70-79: 1; <70: 1 (n=4; auto-axis, tests skipped)"
    )


@pytest.mark.parametrize(
    "value",
    [
        NOT_YET_MEASURED,
        None,
        {},
        {
            "method": "other",
            "total": 1,
            "bands": {"90-100": 1, "80-89": 0, "70-79": 0, "below-70": 0},
        },
        {
            "method": DUAL_AXIS_METHOD,
            "total": 1,
            "bands": {"90-100": 1, "80-89": 0, "70-79": 0},
        },
        {
            "method": DUAL_AXIS_METHOD,
            "total": 1,
            "bands": {
                "90-100": 1,
                "80-89": 0,
                "70-79": 0,
                "below-70": 0,
                "extra": 0,
            },
        },
        {
            "method": DUAL_AXIS_METHOD,
            "total": True,
            "bands": {"90-100": 1, "80-89": 0, "70-79": 0, "below-70": 0},
        },
        {
            "method": DUAL_AXIS_METHOD,
            "total": 1,
            "bands": {"90-100": True, "80-89": 0, "70-79": 0, "below-70": 0},
        },
        {
            "method": DUAL_AXIS_METHOD,
            "total": 1,
            "bands": {"90-100": 1.0, "80-89": 0, "70-79": 0, "below-70": 0},
        },
        {
            "method": DUAL_AXIS_METHOD,
            "total": 1,
            "bands": {"90-100": -1, "80-89": 2, "70-79": 0, "below-70": 0},
        },
        {
            "method": DUAL_AXIS_METHOD,
            "total": 2,
            "bands": {"90-100": 1, "80-89": 0, "70-79": 0, "below-70": 0},
        },
    ],
)
def test_format_dual_axis_distribution_falls_back_to_unknown(value) -> None:
    assert format_dual_axis_distribution(value) == NOT_YET_MEASURED


def test_dual_axis_distribution_renders_in_both_pages(tmp_path: Path) -> None:
    root = make_project(tmp_path, snapshot=True)
    snapshot_path = root / "docs/assets/quality-dashboard-sources.json"
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    snapshot["dual_axis_score_distribution"] = {
        "method": DUAL_AXIS_METHOD,
        "total": 2,
        "bands": {"90-100": 1, "80-89": 0, "70-79": 1, "below-70": 0},
    }
    snapshot_path.write_text(json.dumps(snapshot), encoding="utf-8")
    metrics = compute_metrics(root)
    for lang in ("en", "ja"):
        page = render_page(metrics, lang)
        assert "90-100: 1; 80-89: 0; 70-79: 1; &lt;70: 0" in page


def test_render_page_has_single_trailing_newline(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    m = compute_metrics(root)
    page = render_page(m, "en")
    assert page.endswith("\n")
    assert not page.endswith("\n\n")


# ---------------------------------------------------------------------------
# "not yet measured" fallback
# ---------------------------------------------------------------------------


def test_unknown_metrics_render_not_yet_measured_never_omitted(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    m = compute_metrics(root)
    page = render_page(m, "en")
    assert "not yet measured" in page
    assert NOT_YET_MEASURED in page
    for label in (
        "Snapshot as of:",
        "Dual-axis score distribution",
        "Open high-severity issues",
        "Last successful CI",
        "Package drift",
        "Docs drift",
        "Navigator drift",
    ):
        assert label in page


def test_snapshot_metrics_render_values(tmp_path: Path) -> None:
    root = make_project(tmp_path, snapshot=True)
    m = compute_metrics(root)
    assert m["as_of"] == "2026-09-12T00:00:00Z"
    assert m["per_skill_coverage"]["alpha"] == 78.4
    assert m["days_in_beta"]["beta-skill"] == 245
    assert m["drift_status"]["package"] == "clean"

    page = render_page(m, "en")
    assert "2026-09-12T00:00:00Z" in page
    assert "78.4%" in page
    assert "day".lower() in page.lower()
    assert "clean" in page


# ---------------------------------------------------------------------------
# Rendering — content
# ---------------------------------------------------------------------------


def test_provider_counts_split_external_from_offline(tmp_path: Path) -> None:
    """A skill using an external source other than FMP/FINVIZ/Alpaca (e.g.
    CoinGecko or WebSearch) must count as "other external", not "offline".
    Only skills with no external data source may count as offline."""
    custom_index = """\
schema_version: 1
skills:
- id: ext-coingecko
  display_name: Ext CoinGecko
  category: market-regime
  status: production
  integrations:
  - id: coingecko
    type: market_data
    requirement: required
- id: ext-websearch
  display_name: Ext WebSearch
  category: market-regime
  status: production
  integrations:
  - id: websearch
    type: web
    requirement: optional
- id: offline-calc
  display_name: Offline Calc
  category: market-regime
  status: production
  integrations:
  - id: local_calculation
    type: calculation
    requirement: not_required
- id: paid-fmp
  display_name: Paid FMP
  category: market-regime
  status: production
  integrations:
  - id: fmp
    type: api
    requirement: required
"""
    root = make_project(tmp_path)
    _write(root / "skills-index.yaml", custom_index)
    m = compute_metrics(root)
    assert m["provider_counts"]["fmp"] == 1
    assert m["provider_counts"]["finviz"] == 0
    assert m["provider_counts"]["alpaca"] == 0
    assert m["provider_counts"]["other_external"] == 2
    assert m["provider_counts"]["offline"] == 1


def test_public_csv_counts_as_external(tmp_path: Path) -> None:
    """A skill that fetches a public CSV over the network (public_csv, type web)
    must count as an external provider, never as offline."""
    custom_index = """\
schema_version: 1
skills:
- id: breadth
  display_name: Breadth
  category: market-regime
  status: production
  integrations:
  - id: public_csv
    type: web
    requirement: required
    note: TraderMonty public CSV; no API key required
- id: pure-math
  display_name: Pure Math
  category: market-regime
  status: production
  integrations:
  - id: local_calculation
    type: calculation
    requirement: not_required
"""
    root = make_project(tmp_path)
    _write(root / "skills-index.yaml", custom_index)
    m = compute_metrics(root)
    assert m["provider_counts"]["other_external"] == 1
    assert m["provider_counts"]["offline"] == 1
    assert m["provider_counts"]["fmp"] == 0


def test_generic_api_counts_as_external_unless_not_required(tmp_path: Path) -> None:
    custom_index = """\
schema_version: 1
skills:
- id: used-api
  display_name: Used API
  category: market-regime
  status: production
  integrations:
  - id: custom_provider
    type: api
    requirement: required
- id: unused-api
  display_name: Unused API
  category: market-regime
  status: production
  integrations:
  - id: optional_provider
    type: api
    requirement: not_required
- id: offline-calc
  display_name: Offline Calc
  category: market-regime
  status: production
  integrations:
  - id: local_calculation
    type: calculation
    requirement: required
"""
    root = make_project(tmp_path)
    _write(root / "skills-index.yaml", custom_index)

    m = compute_metrics(root)

    assert m["provider_counts"]["other_external"] == 1
    assert m["provider_counts"]["offline"] == 2


def test_escape_makes_markdown_table_specials_safe() -> None:
    text = " Back\\slash | *bold* _under_ `code` <img> & &lt; ![alt](url) [link](url)\n "

    assert _escape(text) == (
        r"Back\\slash \| \*bold\* \_under\_ \`code\` &lt;img&gt; &amp; &amp;lt; "
        r"\!\[alt\](url) \[link\](url)"
    )


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_render_escapes_markdown_specials_in_skill_display_name(tmp_path: Path, lang: str) -> None:
    root = make_project(tmp_path)
    _write(
        root / "skills-index.yaml",
        INDEX_YAML.replace(
            "display_name: Alpha",
            "display_name: 'Alpha | *Momentum* _Desk_ `Code` <img> & &lt; ![alt](url) [link](url)'",
        ),
    )

    page = render_page(compute_metrics(root), lang)

    status, yes = ("production", "yes") if lang == "en" else ("本番", "はい")
    row = next(line for line in page.splitlines() if "(`alpha`)" in line)
    assert row == (
        r"| **Alpha \| \*Momentum\* \_Desk\_ \`Code\` &lt;img&gt; &amp; &amp;lt; "
        r"\!\[alt\](url) \[link\](url)** (`alpha`) | "
        f"{status} | {yes} | {yes} | not yet measured |"
    )
    assert page.count("(`alpha`)") == 1


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_render_escapes_unknown_status(tmp_path: Path, lang: str) -> None:
    root = make_project(tmp_path)
    _write(
        root / "skills-index.yaml",
        INDEX_YAML.replace(
            "  status: production",
            "  status: |-\n"
            "    Future\\status | *bold* _under_ `code` <script> & &lt; ![alt](url) [link](url)\n"
            "    next",
            1,
        ),
    )
    page = render_page(compute_metrics(root), lang)
    other, yes = ("other", "yes") if lang == "en" else ("その他", "はい")
    row = next(line for line in page.splitlines() if "(`alpha`)" in line)
    assert row == (
        f"| **Alpha** (`alpha`) | {other} ("
        r"Future\\status \| \*bold\* \_under\_ \`code\` &lt;script&gt; &amp; &amp;lt; "
        r"\!\[alt\](url) \[link\](url) next) | "
        f"{yes} | {yes} | not yet measured |"
    )
    beta = "beta" if lang == "en" else "ベータ"
    assert f"| **Beta Skill** (`beta-skill`) | {beta} |" in page


def test_paid_provider_takes_precedence_over_generic_api(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    _write(
        root / "skills-index.yaml",
        """\
schema_version: 1
skills:
- id: mixed-provider
  display_name: Mixed Provider
  status: production
  integrations:
  - id: fmp
    type: api
    requirement: required
  - id: custom_provider
    type: api
    requirement: required
""",
    )
    assert compute_metrics(root)["provider_counts"] == {
        "fmp": 1,
        "finviz": 0,
        "alpaca": 0,
        "other_external": 0,
        "offline": 0,
    }


def test_render_english_includes_summary_and_skill_table(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    m = compute_metrics(root)
    page = render_page(m, "en")
    assert "## Lifecycle" in page
    assert "## Test coverage" in page
    assert "## End-to-end replay" in page
    assert "## Dependencies" in page
    assert "## Per-skill status" in page
    assert "`alpha`" in page
    assert "production" in page
    assert "beta" in page


def test_render_japanese_frontmatter_and_labels(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    m = compute_metrics(root)
    page = render_page(m, "ja")
    assert "parent: 日本語" in page
    assert "nav_order: 3" in page
    assert "permalink: /ja/quality-dashboard/" in page
    assert "lang_peer: /en/quality-dashboard/" in page
    assert "本セクションは" in page
    assert "ライフサイクル" in page
    assert "テストカバレッジ" in page
    assert "依存関係" in page
    assert "Alpha" in page
    assert "| production |" not in page
    assert "| 本番 |" in page


def test_render_english_frontmatter(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    m = compute_metrics(root)
    page = render_page(m, "en")
    assert "parent: English" in page
    assert "nav_order: 3" in page
    assert "permalink: /en/quality-dashboard/" in page
    assert "lang_peer: /ja/quality-dashboard/" in page
    assert "generated: true" in page


def test_render_metadata_never_omits_absolute_path(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    m = compute_metrics(root)
    for page in (render_page(m, "en"), render_page(m, "ja")):
        assert "/Users/" not in page


# ---------------------------------------------------------------------------
# CLI / drift
# ---------------------------------------------------------------------------


def _run_main(root: Path, *, check: bool = False) -> int:
    args = ["--project-root", str(root)]
    if check:
        args.append("--check")
    return main(args)


def test_main_generates_both_pages(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    rc = _run_main(root)
    assert rc == 0
    assert (root / "docs/en/quality-dashboard.md").is_file()
    assert (root / "docs/ja/quality-dashboard.md").is_file()


def test_check_passes_when_files_match(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    assert _run_main(root) == 0
    assert _run_main(root, check=True) == 0


def test_check_fails_when_files_drift(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    _run_main(root)
    (root / "docs/en/quality-dashboard.md").write_text(
        "intentionally wrong content", encoding="utf-8"
    )
    assert _run_main(root, check=True) == 1


def test_check_fails_when_target_missing(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    assert _run_main(root, check=True) == 1


# ---------------------------------------------------------------------------
# Determinism / date-leak resistance
# ---------------------------------------------------------------------------


def test_regeneration_is_byte_stable(tmp_path: Path) -> None:
    root = make_project(tmp_path, snapshot=True)
    _run_main(root)
    en1 = (root / "docs/en/quality-dashboard.md").read_text(encoding="utf-8")
    _run_main(root)
    en2 = (root / "docs/en/quality-dashboard.md").read_text(encoding="utf-8")
    assert en1 == en2


def test_page_does_not_leak_system_date(tmp_path: Path) -> None:
    """The page must never embed the machine's current date (date.today() leak)."""
    root = make_project(tmp_path, snapshot=True)
    # Use a snapshot as_of far from the system date so a leaked date.today()
    # would be detectable (the default 2026-09-12 coincides with the env date).
    snap = root / "docs/assets/quality-dashboard-sources.json"
    snap.write_text(
        SNAPSHOT_JSON.replace("2026-09-12T00:00:00Z", "2040-06-15T00:00:00Z"),
        encoding="utf-8",
    )
    _run_main(root)
    page = (root / "docs/en/quality-dashboard.md").read_text(encoding="utf-8")
    assert "2040-06-15T00:00:00Z" in page
    assert date.today().isoformat() not in page


def test_distinct_snapshot_dates_recompute_days_in_beta_only(
    tmp_path: Path,
) -> None:
    root = make_project(tmp_path, snapshot=True)
    _run_main(root)

    snap = root / "docs/assets/quality-dashboard-sources.json"
    snap.write_text(
        SNAPSHOT_JSON.replace("2026-09-12T00:00:00Z", "2026-09-19T00:00:00Z"),
        encoding="utf-8",
    )
    _run_main(root)
    page = (root / "docs/en/quality-dashboard.md").read_text(encoding="utf-8")
    # Deterministic sections must be unchanged; only the as_of label and the
    # diff-derived metric reflect the new snapshot date.
    assert "2026-09-19T00:00:00Z" in page
    assert "2026-09-12T00:00:00Z" not in page


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_input_evidence_does_not_relabel_historical_coverage(tmp_path: Path, lang: str) -> None:
    import json

    root = make_project(tmp_path, snapshot=True)
    path = root / "docs/assets/quality-dashboard-sources.json"
    snapshot = json.loads(path.read_text())
    snapshot["as_of"] = "2026-10-17T12:00:00Z"
    snapshot["input_provenance"] = {
        "per_skill_coverage_pct": {
            "commit": "a" * 40,
            "measured_at": "2026-10-10T12:00:00Z",
            "source": "CI | <untrusted>",
        }
    }
    snapshot["production_verification_declarations"] = {
        "unit_tests": {"passed": 0, "not_verified": 1, "not_applicable": 1}
    }
    path.write_text(json.dumps(snapshot))
    page = render_page(compute_metrics(root), lang)
    assert "2026-10-17T12:00:00Z" in page
    assert "2026-10-10T12:00:00Z" in page
    assert "a" * 40 in page
    assert r"CI \| &lt;untrusted&gt;" in page
    assert r"| unit\_tests | 0 | 2 | 0 |" in page
    assert "Executed smoke count" in page or "スモーク実行件数" in page
    assert "not-yet-measured" in page


@pytest.mark.parametrize(
    "changed",
    [
        "skills-index.yaml",
        "config/ci-test-policy.yaml",
        "examples/workflows/replay-coverage.yaml",
        "tests",
        "skills/alpha/scripts/run.py",
    ],
)
def test_changed_static_inputs_invalidate_catalog_attribution_only(
    tmp_path: Path, changed: str
) -> None:
    import json

    from generate_quality_dashboard import catalog_fingerprint

    root = make_project(tmp_path, snapshot=True)
    path = root / "docs/assets/quality-dashboard-sources.json"
    snapshot = json.loads(path.read_text())
    source = {"commit": "a" * 40, "measured_at": "2026-10-10T12:00:00Z", "source": "index"}
    snapshot["input_provenance"] = {
        "catalog": {**source, "content_sha256": catalog_fingerprint(root)},
        "production_verification_declarations": source,
    }
    path.write_text(json.dumps(snapshot))
    assert "catalog" in compute_metrics(root)["input_provenance"]
    if changed.endswith("/run.py"):
        (root / changed).unlink()
    elif changed == "tests":
        (root / "skills/alpha/scripts/tests/test_alpha.py").unlink()
    else:
        target = root / changed
        target.write_text(target.read_text() + "\n# changed input\n")
    metrics = compute_metrics(root)
    assert "catalog" not in metrics["input_provenance"]
    assert metrics["input_provenance"]["production_verification_declarations"] == {
        "source": "skills-index.yaml"
    }
    assert r"| catalog | not-yet-measured | not-yet-measured | not-yet-measured |" in render_page(
        metrics, "en"
    )


def test_beta_entry_after_snapshot_is_unknown(tmp_path):
    root = make_project(tmp_path, snapshot=True)
    path = root / "docs/assets/quality-dashboard-sources.json"
    path.write_text(SNAPSHOT_JSON.replace("2026-01-10", "2027-01-10"), encoding="utf-8")
    assert compute_metrics(root)["days_in_beta"]["beta-skill"] == NOT_YET_MEASURED


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_historical_replay_denominator_is_independent_of_inventory(tmp_path, lang):
    import json

    root = make_project(tmp_path)
    path = root / "docs/assets/quality-dashboard-sources.json"
    label = "Workflows passing both offline replays" if lang == "en" else "両方のオフラインリプレイ"

    def replay_line():
        page = render_page(compute_metrics(root), lang)
        assert "2 / 3" in page
        return next(line for line in page.splitlines() if label in line)

    assert NOT_YET_MEASURED in replay_line()
    data = {"workflow_replay": {"passed": 0, "covered": 1}}
    _write(path, json.dumps(data))
    assert NOT_YET_MEASURED in replay_line()
    data["input_provenance"] = {
        "workflow_replay": {
            "commit": "c" * 40,
            "measured_at": "2026-10-10T12:00:00Z",
            "source": "workflow-replay-report",
        }
    }
    _write(path, json.dumps(data))
    assert "0 / 1" in replay_line()
    assert "workflow-replay-report" in render_page(compute_metrics(root), lang)
    data["workflow_replay"]["passed"] = 2
    _write(path, json.dumps(data))
    assert NOT_YET_MEASURED in replay_line()


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_live_sample_gap_explained_only_while_unmeasured(tmp_path, lang):
    metrics = compute_metrics(make_project(tmp_path, snapshot=True))
    metrics["executed_smoke_count"] = 40
    metrics["last_successful_ci_timestamp"] = "2026-12-20T13:10:05Z"
    link = "https://github.com/tradermonty/claude-trading-skills/issues/506"
    page = render_page(metrics, lang)
    assert link in page
    label = (
        "Latest successful live-data sample" if lang == "en" else "直近の成功ライブデータサンプル"
    )
    assert f"| {label} | {NOT_YET_MEASURED} |" in page

    metrics["latest_successful_live_sample"] = "2026-12-18T13:10:05Z"
    page = render_page(metrics, lang)
    assert link not in page
    assert f"| {label} | 2026-12-18T13:10:05Z |" in page


def test_presence_follows_matrix_discovery(tmp_path: Path) -> None:
    root = make_project(tmp_path, has_alpha_tests=False)
    _write(root / "skills/alpha/scripts/tests/conftest.py", "")
    _write(root / "skills/alpha/scripts/tests/__init__.py", "")
    _write(root / "skills/beta-skill/tests/test_beta.py", "def test_beta(): pass")
    metrics = compute_metrics(root)
    assert metrics["has_tests"]["alpha"] is False
    assert metrics["has_tests"]["beta-skill"] is True
    for lang in ("en", "ja"):
        assert "50.0% (1/2)" in render_page(metrics, lang)


def test_no_executable_skills_have_no_test_percentage(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    _write(root / "skills-index.yaml", "skills: [{id: meta, knowledge_only: true}]\n")
    metrics = compute_metrics(root)
    assert "Executable skills with tests: not yet measured" in render_page(metrics, "en")
    assert "テストがある実行可能スキルの割合: 未測定" in render_page(metrics, "ja")


def test_allowed_failure_deadlines_in_both_languages(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    _write(
        root / "config/ci-test-policy.yaml",
        """
allowed_failures:
  beta-skill: {expires_on: '2027-02-01', issue: 22, reason: example}
  alpha: {expires_on: 2027-01-01, issue: 11, reason: example}
  repo-scripts: {issue: 33, reason: missing}
""",
    )
    metrics = compute_metrics(root)
    for lang, label, unknown in [("en", "Expires", "not yet measured"), ("ja", "期限", "未測定")]:
        page = render_page(metrics, lang)
        assert f"alpha (#11) — {label}: 2027-01-01" in page
        assert f"beta-skill (#22) — {label}: 2027-02-01" in page
        assert f"repo-scripts (#33) — {label}: {unknown}" in page


def test_contract_only_skill_is_not_executable(tmp_path: Path) -> None:
    from ci_test_matrix import executable_test_inventory

    root = make_project(tmp_path)
    (root / "skills/alpha/scripts/run.py").unlink()
    _write(root / "skills/alpha/scripts/__init__.py", "")
    metrics = compute_metrics(root)
    rows = metrics["skills_meta"]
    assert (
        {r["id"]: r["has_tests"] for r in rows if r["executable"]}
        == executable_test_inventory(root)
        == {"beta-skill": False}
    )
    assert metrics["has_tests"]["alpha"] is True
    assert "0.0% (0/1)" in render_page(metrics, "en")


def test_verification_counts_follow_current_production_set(tmp_path):
    root = make_project(tmp_path, snapshot=True)
    path = root / "skills-index.yaml"
    path.write_text(
        INDEX_YAML.replace(
            "status: beta", "status: production\n  verification:\n    unit_tests: passed"
        )
    )
    metrics = compute_metrics(root)
    counts = metrics["verification_declarations"]
    assert counts["unit_tests"] == {"passed": 1, "not_verified": 2, "not_applicable": 0}
    assert len(counts) == 8
    assert all(sum(row.values()) == 3 for row in counts.values())
