#!/usr/bin/env python3
"""Build the bilingual mode tables from skills-index.yaml and config/fmp-access.yaml."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import yaml
from check_docs_site import UniqueKeyLoader
from check_skill_catalog import LOCALES, LocaleSpec, _load_skills

ROOT = Path(__file__).resolve().parents[1]
START = "<!-- fmp-access:start -->"
END = "<!-- fmp-access:end -->"
ACCESS = {
    "en": {
        "key": "Required",
        "optional": "For enrichment",
        "local": "Local · 0 calls",
        "alternative": "Other source · 0 calls",
    },
    "ja": {
        "key": "必須",
        "optional": "追加取得時",
        "local": "ローカル · 0回",
        "alternative": "別の取得先 · 0回",
    },
}
HEADERS = {
    "en": "| Skill ID | FMP key | Mode, inputs and estimated requests | Basic evidence |",
    "ja": "| スキルID | FMPキー | 実行方法・入力・推定リクエスト数 | Basicでの確認状況 |",
}


def validate_pair(value: dict, where: str) -> None:
    if not isinstance(value, dict) or set(value) != {"en", "ja"}:
        raise ValueError(f"{where}: expected en and ja")
    for lang, cell in value.items():
        if not isinstance(cell, str) or not cell.strip() or re.search(r"[|\r\n]", cell):
            raise ValueError(f"{where}: invalid {lang} table cell")


def validate_modes(skill_id: str, rows: list) -> None:
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"{skill_id}: missing modes")
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) - {"mode", "access", "en", "ja", "evidence"}:
            raise ValueError(f"{skill_id}: invalid mode fields")
        mode = row.get("mode")
        if (
            not isinstance(mode, str)
            or not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", mode)
            or mode in seen
        ):
            raise ValueError(f"{skill_id}: duplicate or invalid mode {mode!r}")
        seen.add(mode)
        where = f"{skill_id}/{mode}"
        if not isinstance(row.get("access"), str) or row["access"] not in ACCESS["en"]:
            raise ValueError(f"{where}: unknown access type")
        validate_pair({k: row.get(k) for k in ("en", "ja")}, where)
        flags = r"--[a-z][a-z0-9-]*"
        if set(re.findall(flags, row["en"])) != set(re.findall(flags, row["ja"])):
            raise ValueError(f"{where}: CLI flags differ between languages")
        if "evidence" in row:
            validate_pair(row["evidence"], where)


def load_data(root: Path) -> tuple[dict[str, str], dict]:
    skills, _ = _load_skills(root / "skills-index.yaml")
    requirements = {k: v.requirements["fmp"] for k, v in skills.items() if "fmp" in v.requirements}
    data = yaml.load(  # nosec B506  # SafeLoader with duplicate key checks
        (root / "config/fmp-access.yaml").read_text(encoding="utf-8"), Loader=UniqueKeyLoader
    )
    if not isinstance(data, dict) or set(data) != set(requirements):
        found = set(data) if isinstance(data, dict) else set()
        raise ValueError(
            f"FMP skill IDs differ: missing {requirements.keys() - found}, unexpected {found - requirements.keys()}"
        )
    for skill_id, rows in data.items():
        validate_modes(skill_id, rows)
    return requirements, data


def table(spec: LocaleSpec, requirements: dict[str, str], data: dict) -> str:
    lang = spec.locale
    rows = [START, "<!-- Regenerate with python scripts/generate_fmp_access.py -->"]
    unknown = "Unverified" if lang == "en" else "未確認"
    for level, label in spec.api_values.items():
        ids = sorted(sid for sid, requirement in requirements.items() if requirement == level)
        if not ids:
            continue
        rows.extend(["", f"## FMP {label} ({len(ids)})", "", HEADERS[lang], "|---|---|---|---|"])
        for sid in ids:
            link = f"[{sid}]({{{{ '/{lang}/skills/{sid}/' | relative_url }}}})"
            for row in data[sid]:
                access = row["access"]
                fallback = "—" if access in {"local", "alternative"} else unknown
                evidence = row.get("evidence", {}).get(lang, fallback)
                rows.append(f"| {link} | {ACCESS[lang][access]} | {row[lang]} | {evidence} |")
    return "\n".join([*rows, "", END])


def generate(root: Path, check: bool) -> bool:
    requirements, data = load_data(root)
    clean = True
    for spec in LOCALES:
        catalog = root / spec.path
        url = f"{{{{ '/{spec.locale}/fmp-access/' | relative_url }}}}"
        if url not in catalog.read_text(encoding="utf-8").partition(spec.api_heading)[2]:
            raise ValueError(f"{catalog}: missing FMP access link")
        page = catalog.with_name("fmp-access.md")
        original = page.read_text(encoding="utf-8")
        if (
            original.count(START) != 1
            or original.count(END) != 1
            or original.index(START) > original.index(END)
        ):
            raise ValueError(f"{page}: missing or invalid table markers")
        built = (
            original.partition(START)[0]
            + table(spec, requirements, data)
            + original.partition(END)[2]
        )
        if built != original:
            if check:
                print(
                    f"{page} is stale. Run python scripts/generate_fmp_access.py", file=sys.stderr
                )
                clean = False
            else:
                page.write_text(built, encoding="utf-8")
    return clean


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check both languages without writing")
    try:
        return 0 if generate(ROOT, parser.parse_args().check) else 1
    except (ValueError, OSError, yaml.YAMLError) as exc:
        print(exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
