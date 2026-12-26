"""Build the local review archive from an explicit list of reviewed files."""

import argparse
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "directory/openai"
CALENDARS = ("earnings-calendar", "economic-calendar")


def entries():
    manifest = json.loads((CONFIG / "plugin.json").read_text(encoding="utf-8"))
    if (
        set(manifest)
        - {
            "name",
            "version",
            "description",
            "author",
            "homepage",
            "repository",
            "license",
            "keywords",
            "skills",
            "interface",
        }
        or manifest["skills"] != "./skills/"
    ):
        raise ValueError("Unexpected plugin configuration")
    for key in ("displayName", "shortDescription"):
        if not 1 <= len(manifest["interface"][key].strip()) <= 30:
            raise ValueError(key)
    yield ".codex-plugin/plugin.json", json.dumps(manifest, indent=2) + "\n"
    yield "LICENSE", (ROOT / "LICENSE").read_text(encoding="utf-8")
    for name in CALENDARS:
        yield f"skills/{name}/SKILL.md", (CONFIG / name / "SKILL.md").read_text(encoding="utf-8")
    for name in (CONFIG / "sources.txt").read_text(encoding="utf-8").splitlines():
        path = ROOT / name
        if (
            path.resolve() != path
            or not path.is_relative_to(ROOT / "skills")
            or path.suffix not in {".py", ".md", ".json", ".txt"}
            or any(part.startswith(".") or part in {"tests", "hooks"} for part in Path(name).parts)
        ):
            raise ValueError(name)
        content = path.read_text(encoding="utf-8")
        if path.name == "SKILL.md":
            content = content.replace("Claude generates", "The assistant generates")
            content += (
                "\n## Plugin environment\n\nResolve skills/ paths from the plugin root. "
                "Write reports only in a user workspace. If a required runtime, data source "
                "or tool is unavailable, explain the missing input and stop. "
                "Never request credentials. Educational research only, no investment advice.\n"
            )
        yield name, content


def build(output: Path):
    files = list(entries())
    if len(dict(files)) != len(files):
        raise ValueError("Duplicate archive member")
    with ZipFile(output, "x") as archive:
        for name, content in sorted(files):
            archive.writestr(ZipInfo(name), content.encode(), compress_type=ZIP_DEFLATED)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    build(parser.parse_args().out)
