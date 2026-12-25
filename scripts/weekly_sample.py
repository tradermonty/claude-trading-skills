#!/usr/bin/env python3
"""Validate, classify, render and check weekly live skill sample bundles (issue #506)."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from datetime import date
from html import escape
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "config/weekly-sample-manifest.json"
MAX_MANIFEST_BYTES = 64 * 1024
MAX_BUNDLE_BYTES = 256 * 1024
MAX_COUNT = 1_000_000
SCHEMA_VERSION = 1
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
FIELD_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")
ENUM_VALUE_RE = re.compile(r"^[A-Za-z0-9 _().+-]{1,80}$")
NAV_ORDER = 16
TOP_LEVEL_KEYS = {"schema_version", "sample_date", "skills"}
SKILL_REQUIRED_KEYS = {"skill", "prerequisites_available", "exit_code"}
SKILL_OPTIONAL_KEYS = {
    "as_of",
    "universe_size",
    "fetched_count",
    "required_field_coverage",
    "result_count",
    "result",
}
SKILL_KEYS = SKILL_REQUIRED_KEYS | SKILL_OPTIONAL_KEYS
MANIFEST_KEYS = {"schema_version", "issue", "sample_skills", "excluded_personal_skills"}
SKILL_MANIFEST_KEYS = {
    "skill",
    "command",
    "forbid_env",
    "allowed_data_sources",
    "max_age_days",
    "min_required_field_coverage",
    "result_fields",
}
STATUS_LABELS = {
    "PASSED": ("PASSED", "PASSED (合格)"),
    "NO_MATCHES": ("NO_MATCHES", "NO_MATCHES (該当なし)"),
    "DEGRADED": ("DEGRADED", "DEGRADED (一部不良)"),
    "SKIPPED": ("SKIPPED", "SKIPPED (スキップ)"),
    "FAILED": ("FAILED", "FAILED (失敗)"),
}
REASON_LABELS = {
    "prerequisites_missing": ("Prerequisites missing", "前提条件が不足"),
    "nonzero_exit": ("Non-zero exit", "非ゼロ終了"),
    "provider_failure": ("Provider returned no data", "データ取得なし"),
    "stale_data": ("Data is stale", "データが古い"),
    "low_coverage": ("Coverage below threshold", "カバレッジ不足"),
    "partial_fetch": ("Partial fetch", "一部取得"),
    "not_evaluable": ("Not evaluable", "評価不能"),
}


class ValidationError(Exception):
    """Validation failure carrying fixed JSON pointers and rule IDs only."""

    def __init__(self, issues: list[tuple[str, str]]) -> None:
        super().__init__("validation failed")
        self.issues = sorted(set(issues))


class DocsIssuesError(Exception):
    """Existing weekly sample data has issues that block a safe render."""

    def __init__(self, issues: list[str]) -> None:
        super().__init__("weekly sample docs have issues")
        self.issues = issues


class _DuplicateKey(Exception):
    pass


class _BadConstant(Exception):
    pass


def _pairs_no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateKey
        result[key] = value
    return result


def _reject_constant(_value: str) -> Any:
    raise _BadConstant


def _load_json(path: Path, max_bytes: int) -> Any:
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise ValidationError([("/", "unreadable_file")]) from exc
    if size > max_bytes:
        raise ValidationError([("/", "file_too_large")])
    try:
        text = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ValidationError([("/", "invalid_json")]) from exc
    try:
        return json.loads(
            text,
            object_pairs_hook=_pairs_no_duplicates,
            parse_constant=_reject_constant,
        )
    except _DuplicateKey as exc:
        raise ValidationError([("/", "duplicate_key")]) from exc
    except _BadConstant as exc:
        raise ValidationError([("/", "non_finite_number")]) from exc
    except (json.JSONDecodeError, ValueError) as exc:
        raise ValidationError([("/", "invalid_json")]) from exc


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    return isinstance(value, float) and math.isfinite(value)


def _is_safe_text(value: str) -> bool:
    return not any(ord(char) < 0x20 or char in "\x7f" for char in value)


def _parse_date(value: Any) -> date | None:
    if not isinstance(value, str) or not DATE_RE.fullmatch(value):
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.isoformat() == value else None


def _validate_field_spec(spec: Any, path: str, issues: list[tuple[str, str]]) -> None:
    if not isinstance(spec, dict):
        issues.append((path, "invalid_manifest"))
        return
    kind = spec.get("type")
    if kind == "number":
        if set(spec) != {"type", "min", "max", "nullable"}:
            issues.append((path, "invalid_manifest"))
            return
        if not _is_number(spec["min"]) or not _is_number(spec["max"]):
            issues.append((path, "invalid_manifest"))
        elif spec["min"] > spec["max"] or not isinstance(spec["nullable"], bool):
            issues.append((path, "invalid_manifest"))
    elif kind == "enum":
        values = spec.get("values")
        if set(spec) != {"type", "values"} or not isinstance(values, list) or not values:
            issues.append((path, "invalid_manifest"))
            return
        if not all(isinstance(value, str) and ENUM_VALUE_RE.fullmatch(value) for value in values):
            issues.append((path, "invalid_manifest"))
        elif len(set(values)) != len(values):
            issues.append((path, "invalid_manifest"))
    elif kind == "text":
        pattern = spec.get("pattern")
        max_length = spec.get("max_length")
        if set(spec) != {"type", "pattern", "max_length"}:
            issues.append((path, "invalid_manifest"))
            return
        if not isinstance(pattern, str) or not isinstance(max_length, int):
            issues.append((path, "invalid_manifest"))
            return
        if isinstance(max_length, bool) or not 1 <= max_length <= 200:
            issues.append((path, "invalid_manifest"))
            return
        try:
            re.compile(pattern)
        except re.error:
            issues.append((path, "invalid_manifest"))
    else:
        issues.append((path, "invalid_manifest"))


def _validate_manifest_command(
    command: Any, path: str, root: Path, issues: list[tuple[str, str]]
) -> None:
    if (
        not isinstance(command, list)
        or len(command) < 2
        or not all(isinstance(part, str) and part for part in command)
        or command[0] != "python3"
    ):
        issues.append((path, "invalid_manifest"))
        return
    script = (root / command[1]).resolve()
    if not script.is_relative_to(root.resolve()) or not script.is_file():
        issues.append((path, "invalid_manifest"))


def _validate_manifest_entry(
    entry: Any,
    index: int,
    root: Path,
    excluded: list[str],
    seen: set[str],
    issues: list[tuple[str, str]],
) -> None:
    path = f"/sample_skills/{index}"
    if not isinstance(entry, dict) or set(entry) != SKILL_MANIFEST_KEYS:
        issues.append((path, "invalid_manifest"))
        return
    skill = entry["skill"]
    if not isinstance(skill, str) or not skill:
        issues.append((path, "invalid_manifest"))
        return
    if skill in seen or skill in excluded:
        issues.append((path, "duplicate_skill"))
    seen.add(skill)
    _validate_manifest_command(entry["command"], path, root, issues)
    for list_key in ("forbid_env", "allowed_data_sources"):
        value = entry[list_key]
        if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
            issues.append((path, "invalid_manifest"))
    max_age = entry["max_age_days"]
    if not _is_int(max_age) or not 1 <= max_age <= 30:
        issues.append((path, "invalid_manifest"))
    min_coverage = entry["min_required_field_coverage"]
    if not _is_number(min_coverage) or not 0 <= min_coverage <= 1:
        issues.append((path, "invalid_manifest"))
    result_fields = entry["result_fields"]
    if not isinstance(result_fields, dict) or not result_fields:
        issues.append((path, "invalid_manifest"))
        return
    for field, spec in result_fields.items():
        if not isinstance(field, str) or not FIELD_NAME_RE.fullmatch(field):
            issues.append((path, "invalid_manifest"))
            continue
        _validate_field_spec(spec, f"{path}/result_fields/{field}", issues)
    data_source = result_fields.get("data_source")
    allowed_sources = entry["allowed_data_sources"]
    if not isinstance(data_source, dict) or data_source.get("type") != "enum":
        issues.append((path, "invalid_manifest"))
        return
    values = data_source.get("values")
    if (
        isinstance(allowed_sources, list)
        and all(isinstance(item, str) for item in allowed_sources)
        and isinstance(values, list)
        and all(isinstance(item, str) for item in values)
        and not set(values) <= set(allowed_sources)
    ):
        issues.append((path, "invalid_manifest"))


def validate_manifest(manifest: Any, root: Path = ROOT) -> list[tuple[str, str]]:
    issues: list[tuple[str, str]] = []
    if not isinstance(manifest, dict):
        return [("/", "invalid_manifest")]
    if set(manifest) != MANIFEST_KEYS:
        return [("/", "invalid_manifest")]
    if manifest["schema_version"] != SCHEMA_VERSION or not _is_int(manifest["schema_version"]):
        issues.append(("/schema_version", "unsupported_version"))
    if not _is_int(manifest["issue"]):
        issues.append(("/issue", "invalid_manifest"))
    sample_skills = manifest["sample_skills"]
    excluded = manifest["excluded_personal_skills"]
    if not isinstance(sample_skills, list) or not sample_skills:
        issues.append(("/sample_skills", "invalid_manifest"))
        return issues
    if not isinstance(excluded, list) or not all(isinstance(item, str) for item in excluded):
        issues.append(("/excluded_personal_skills", "invalid_manifest"))
        excluded = []
    if len(set(excluded)) != len(excluded):
        issues.append(("/excluded_personal_skills", "duplicate_skill"))
    seen: set[str] = set()
    for index, entry in enumerate(sample_skills):
        _validate_manifest_entry(entry, index, root, excluded, seen, issues)
    return issues


def load_manifest(path: Path = MANIFEST_PATH, root: Path = ROOT) -> dict[str, Any]:
    manifest = _load_json(path, MAX_MANIFEST_BYTES)
    issues = validate_manifest(manifest, root)
    if issues:
        raise ValidationError(issues)
    return manifest


def _validate_result(
    result: Any,
    fields: dict[str, Any],
    path: str,
    issues: list[tuple[str, str]],
) -> None:
    if not isinstance(result, dict):
        issues.append((path, "result_type"))
        return
    keys = set(result)
    expected = set(fields)
    if keys - expected:
        issues.append((path, "result_unknown_field"))
    if expected - keys:
        issues.append((path, "result_missing_field"))
    for field in sorted(keys & expected):
        value = result[field]
        spec = fields[field]
        kind = spec["type"]
        if kind == "number":
            if value is None:
                if not spec["nullable"]:
                    issues.append((path, "result_null_not_allowed"))
                continue
            if not _is_number(value):
                issues.append((path, "result_type"))
            elif not spec["min"] <= value <= spec["max"]:
                issues.append((path, "result_out_of_range"))
        elif kind == "enum":
            if not isinstance(value, str) or value not in spec["values"]:
                issues.append((path, "result_not_allowed"))
        elif kind == "text":
            if not isinstance(value, str):
                issues.append((path, "result_type"))
            elif len(value) > spec["max_length"] or not _is_safe_text(value):
                issues.append((path, "result_format"))
            elif not re.fullmatch(spec["pattern"], value):
                issues.append((path, "result_format"))


def _validate_entry_types(entry: dict[str, Any], path: str, issues: list[tuple[str, str]]) -> bool:
    if set(entry) - SKILL_KEYS:
        issues.append((path, "unknown_field"))
    if SKILL_REQUIRED_KEYS - set(entry):
        issues.append((path, "missing_field"))
    if not isinstance(entry.get("skill"), str):
        issues.append((path, "wrong_type"))
    if not isinstance(entry.get("prerequisites_available"), bool):
        issues.append((path, "wrong_type"))
    exit_code = entry.get("exit_code")
    if exit_code is not None and (not _is_int(exit_code) or not 0 <= exit_code <= 255):
        issues.append((path, "wrong_type"))
    if entry.get("prerequisites_available") is True and exit_code is None:
        issues.append((path, "wrong_type"))
    as_of = entry.get("as_of")
    if as_of is not None and _parse_date(as_of) is None:
        issues.append((path, "invalid_date"))
    for key in ("universe_size", "fetched_count", "result_count"):
        value = entry.get(key)
        if value is not None and (not _is_int(value) or not 0 <= value <= MAX_COUNT):
            issues.append((path, "invalid_count"))
    coverage = entry.get("required_field_coverage")
    if coverage is not None and (not _is_number(coverage) or not 0 <= coverage <= 1):
        issues.append((path, "invalid_coverage"))
    result = entry.get("result")
    if result is not None and not isinstance(result, dict):
        issues.append((path, "result_type"))
    return not issues


def _validate_entry_consistency(
    entry: dict[str, Any],
    spec: dict[str, Any],
    path: str,
    issues: list[tuple[str, str]],
) -> None:
    optional_values = {key: entry.get(key) for key in SKILL_OPTIONAL_KEYS}
    if not entry["prerequisites_available"]:
        if entry["exit_code"] is not None or any(
            value is not None for value in optional_values.values()
        ):
            issues.append((path, "field_consistency"))
        return
    if entry["exit_code"] != 0:
        if any(value is not None for value in optional_values.values()):
            issues.append((path, "field_consistency"))
        return
    if any(
        entry.get(key) is None
        for key in (
            "as_of",
            "universe_size",
            "fetched_count",
            "required_field_coverage",
            "result_count",
        )
    ):
        issues.append((path, "missing_field"))
        return
    universe = entry["universe_size"]
    fetched = entry["fetched_count"]
    result_count = entry["result_count"]
    if fetched > universe or result_count > fetched:
        issues.append((path, "counter_consistency"))
    show_result = fetched > 0 and universe > 0 and result_count > 0
    result = entry.get("result")
    if show_result:
        if result is None:
            issues.append((path, "missing_result"))
        else:
            _validate_result(result, spec["result_fields"], f"{path}/result", issues)
    elif result is not None:
        issues.append((path, "unexpected_result"))


def _validate_skill_entry(
    entry: dict[str, Any], spec: dict[str, Any], index: int
) -> tuple[list[tuple[str, str]], dict[str, Any] | None]:
    path = f"/skills/{index}"
    issues: list[tuple[str, str]] = []
    if not _validate_entry_types(entry, path, issues):
        return issues, None
    _validate_entry_consistency(entry, spec, path, issues)
    return issues, spec


def validate_bundle(bundle: Any, manifest: dict[str, Any]) -> list[tuple[str, str]]:
    issues: list[tuple[str, str]] = []
    if not isinstance(bundle, dict):
        return [("/", "wrong_type")]
    if set(bundle) != TOP_LEVEL_KEYS:
        issues.append(("/", "unknown_field" if set(bundle) - TOP_LEVEL_KEYS else "missing_field"))
        return issues
    if bundle["schema_version"] != SCHEMA_VERSION or not _is_int(bundle["schema_version"]):
        issues.append(("/schema_version", "unsupported_version"))
    sample_date = _parse_date(bundle["sample_date"])
    if sample_date is None:
        issues.append(("/sample_date", "invalid_date"))
    skills = bundle["skills"]
    if not isinstance(skills, list):
        issues.append(("/skills", "wrong_type"))
        return issues
    specs = {entry["skill"]: entry for entry in manifest["sample_skills"]}
    personal = set(manifest["excluded_personal_skills"])
    seen: set[str] = set()
    for index, entry in enumerate(skills):
        path = f"/skills/{index}"
        if not isinstance(entry, dict):
            issues.append((path, "wrong_type"))
            continue
        skill = entry.get("skill")
        if not isinstance(skill, str):
            issues.append((path, "wrong_type"))
            continue
        if skill in personal:
            issues.append((path, "personal_skill"))
            continue
        if skill not in specs:
            issues.append((path, "unknown_skill"))
            continue
        if skill in seen:
            issues.append((path, "duplicate_skill"))
            continue
        seen.add(skill)
        entry_issues, _ = _validate_skill_entry(entry, specs[skill], index)
        issues.extend(entry_issues)
        if sample_date is not None and isinstance(entry.get("as_of"), str):
            as_of = _parse_date(entry["as_of"])
            if as_of is not None and as_of > sample_date:
                issues.append((path, "date_after_sample"))
    if set(specs) - seen:
        issues.append(("/skills", "missing_skill"))
    return issues


def _require_valid(bundle: Any, manifest: dict[str, Any]) -> None:
    issues = validate_bundle(bundle, manifest)
    if issues:
        raise ValidationError(issues)


def classify_skill(
    entry: dict[str, Any], spec: dict[str, Any], sample_date: date
) -> tuple[str, str | None]:
    if not entry["prerequisites_available"]:
        return "SKIPPED", "prerequisites_missing"
    if entry["exit_code"] != 0:
        return "FAILED", "nonzero_exit"
    if entry["fetched_count"] == 0 or entry["universe_size"] == 0:
        return "FAILED", "provider_failure"
    as_of = _parse_date(entry["as_of"])
    if as_of is None or (sample_date - as_of).days > spec["max_age_days"]:
        return "DEGRADED", "stale_data"
    if entry["required_field_coverage"] < spec["min_required_field_coverage"]:
        return "DEGRADED", "low_coverage"
    result = entry["result"]
    if result is not None:
        for field, field_spec in spec["result_fields"].items():
            if field_spec["type"] == "number" and field_spec["nullable"] and result[field] is None:
                return "DEGRADED", "not_evaluable"
    if entry["fetched_count"] < entry["universe_size"]:
        return "DEGRADED", "partial_fetch"
    if entry["result_count"] == 0:
        return "NO_MATCHES", None
    return "PASSED", None


def _format_result(result: dict[str, Any] | None, fields: dict[str, Any]) -> str:
    if not result:
        return "—"
    parts = []
    for field in fields:
        if field == "data_source":
            continue
        value = result[field]
        shown = "—" if value is None else escape(str(value))
        parts.append(f"{field}: {shown}")
    return "; ".join(parts) if parts else "—"


def _render_date_page(
    bundle: dict[str, Any],
    manifest: dict[str, Any],
    lang: str,
) -> str:
    sample_date = _parse_date(bundle["sample_date"])
    assert sample_date is not None
    sample_text = sample_date.isoformat()
    specs = {entry["skill"]: entry for entry in manifest["sample_skills"]}
    entries = {entry["skill"]: entry for entry in bundle["skills"]}
    en = lang == "en"
    parent = "Weekly sample" if en else "週次サンプル"
    title = f"Weekly sample {sample_text}" if en else f"週次サンプル {sample_text}"
    peer = f"/{lang}/weekly-sample/{sample_text}/"
    other = f"/{'ja' if en else 'en'}/weekly-sample/{sample_text}/"
    lines = [
        "---",
        "layout: page",
        f"parent: {parent}",
        f'title: "{title}"',
        f"nav_order: {NAV_ORDER}",
        f"permalink: {peer}",
        f"lang_peer: {other}",
        "generated: true",
        "nav_exclude: true",
        "---",
        "",
        f"# {title}",
        "",
        "> Sample output from a live keyless skill run on "
        f"{sample_text}. This is not investment advice."
        if en
        else f"> {sample_text} にキーなしで実行したスキルのサンプル出力です。投資助言ではありません。",
        "",
        f"[{'Weekly sample index' if en else '週次サンプル一覧'}]({{{{ '/{lang}/weekly-sample/' | relative_url }}}})",
        "",
        "| Skill | Status | As of | Data source | Summary | Reason |"
        if en
        else "| スキル | 状態 | 基準日 | データ源 | 要約 | 理由 |",
        "|---|---|---|---|---|---|",
    ]
    for skill in manifest["sample_skills"]:
        name = skill["skill"]
        entry = entries[name]
        status, reason = classify_skill(entry, specs[name], sample_date)
        result = entry.get("result") or {}
        data_source = result.get("data_source", "—")
        reason_text = "—"
        if reason is not None:
            reason_text = escape(REASON_LABELS[reason][0 if en else 1])
        lines.append(
            "| "
            + " | ".join(
                [
                    f"`{name}`",
                    escape(STATUS_LABELS[status][0 if en else 1]),
                    str(entry.get("as_of") or "—"),
                    escape(str(data_source)),
                    _format_result(entry.get("result"), skill["result_fields"]),
                    reason_text,
                ]
            )
            + " |"
        )
    return "\n".join(lines) + "\n"


def _render_index_page(dates: list[str], lang: str) -> str:
    en = lang == "en"
    title = "Weekly sample" if en else "週次サンプル"
    lines = [
        "---",
        "layout: page",
        f"parent: {'English' if en else '日本語'}",
        f"title: {title}",
        f"nav_order: {NAV_ORDER}",
        f"permalink: /{lang}/weekly-sample/",
        f"lang_peer: /{'ja' if en else 'en'}/weekly-sample/",
        "generated: true",
        "has_children: true",
        "---",
        "",
        f"# {title}",
        "",
        "Live keyless skill sample pages. The outputs are samples, not investment advice."
        if en
        else "キーなしで実行したスキルのライブサンプルページです。出力はサンプルであり、投資助言ではありません。",
        "",
        "| Date |" if en else "| 日付 |",
        "|---|",
    ]
    for sample_date in dates:
        lines.append(
            f"| [{sample_date}]({{{{ '/{lang}/weekly-sample/{sample_date}/' | relative_url }}}}) |"
        )
    if not dates:
        lines.append("| — |")
    return "\n".join(lines) + "\n"


def _write_text(path: Path, text: str, docs_root: Path) -> None:
    resolved = path.resolve()
    if not resolved.is_relative_to(docs_root.resolve()):
        raise ValidationError([("/", "output_outside_docs_root")])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _collect_bundles(
    docs_root: Path, manifest: dict[str, Any]
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    data_dir = docs_root / "_data/weekly-sample"
    bundles: dict[str, dict[str, Any]] = {}
    issues: list[str] = []
    if not data_dir.exists():
        return bundles, issues
    if not data_dir.is_dir():
        issues.append("unexpected weekly sample data path")
        return bundles, issues
    for path in sorted(data_dir.rglob("*")):
        relative = path.relative_to(docs_root)
        if path.is_dir():
            issues.append(f"unexpected weekly sample data directory: {relative}")
            continue
        if path.parent != data_dir or path.suffix != ".json" or _parse_date(path.stem) is None:
            issues.append(f"unexpected weekly sample data file: {relative}")
            continue
        try:
            bundle = _load_json(path, MAX_BUNDLE_BYTES)
            _require_valid(bundle, manifest)
        except ValidationError as exc:
            for pointer, rule in exc.issues:
                issues.append(f"{relative}{pointer}: {rule}")
            continue
        if bundle["sample_date"] != path.stem:
            issues.append(f"{relative}: sample_date does not match file name")
            continue
        bundles[path.stem] = bundle
    return bundles, issues


def render_bundle(bundle: dict[str, Any], manifest: dict[str, Any], docs_root: Path) -> list[Path]:
    _require_valid(bundle, manifest)
    sample_date = bundle["sample_date"]
    published, issues = _collect_bundles(docs_root, manifest)
    if issues:
        raise DocsIssuesError(issues)
    written: list[Path] = []
    for lang in ("en", "ja"):
        path = docs_root / lang / "weekly-sample" / sample_date / "index.md"
        _write_text(path, _render_date_page(bundle, manifest, lang), docs_root)
        written.append(path)
    dates = sorted(set(published) | {sample_date}, reverse=True)
    for lang in ("en", "ja"):
        path = docs_root / lang / "weekly-sample" / "index.md"
        _write_text(path, _render_index_page(dates, lang), docs_root)
        written.append(path)
    return written


def check_docs(docs_root: Path, manifest: dict[str, Any]) -> list[str]:
    bundles, issues = _collect_bundles(docs_root, manifest)
    data_dir = docs_root / "_data/weekly-sample"
    dates = sorted(bundles, reverse=True)
    expected = {(data_dir / f"{sample_date}.json").resolve() for sample_date in bundles}
    for lang in ("en", "ja"):
        index_path = docs_root / lang / "weekly-sample" / "index.md"
        expected.add(index_path.resolve())
        _check_page(index_path, _render_index_page(dates, lang), docs_root, issues)
        for sample_date, bundle in bundles.items():
            page = docs_root / lang / "weekly-sample" / sample_date / "index.md"
            expected.add(page.resolve())
            _check_page(page, _render_date_page(bundle, manifest, lang), docs_root, issues)
    for lang in ("en", "ja"):
        base = docs_root / lang / "weekly-sample"
        if base.exists():
            for path in sorted(base.rglob("*")):
                if path.is_file() and path.resolve() not in expected:
                    issues.append(f"unexpected weekly sample page: {path.relative_to(docs_root)}")
    for path in sorted(expected):
        if not path.exists():
            issues.append(f"missing weekly sample page: {path.relative_to(docs_root.resolve())}")
    return issues


def _check_page(path: Path, expected_text: str, docs_root: Path, issues: list[str]) -> None:
    if not path.exists():
        return
    try:
        actual = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        issues.append(f"unreadable weekly sample page: {path.relative_to(docs_root)}")
        return
    if actual != expected_text:
        issues.append(f"weekly sample page is out of date: {path.relative_to(docs_root)}")


def _report_validation(exc: ValidationError) -> int:
    for pointer, rule in exc.issues:
        print(f"error at {pointer}: {rule}", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    validate_parser = subparsers.add_parser("validate", help="validate a bundle")
    validate_parser.add_argument("bundle", type=Path)
    render_parser = subparsers.add_parser("render", help="render bundle pages")
    render_parser.add_argument("bundle", type=Path)
    render_parser.add_argument("--docs-root", type=Path, default=ROOT / "docs")
    check_parser = subparsers.add_parser("check-docs", help="check committed sample pages")
    check_parser.add_argument("--docs-root", type=Path, default=ROOT / "docs")
    args = parser.parse_args(argv)
    try:
        manifest = load_manifest()
        if args.command == "validate":
            bundle = _load_json(args.bundle, MAX_BUNDLE_BYTES)
            _require_valid(bundle, manifest)
            print("weekly sample bundle is valid")
            return 0
        if args.command == "render":
            bundle = _load_json(args.bundle, MAX_BUNDLE_BYTES)
            for path in render_bundle(bundle, manifest, args.docs_root):
                print(f"wrote {path}")
            return 0
        issues = check_docs(args.docs_root, manifest)
    except ValidationError as exc:
        return _report_validation(exc)
    except DocsIssuesError as exc:
        for issue in exc.issues:
            print(issue, file=sys.stderr)
        return 1
    if issues:
        for issue in issues:
            print(issue, file=sys.stderr)
        return 1
    print("weekly sample docs are valid")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
