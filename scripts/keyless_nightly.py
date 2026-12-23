"""Run optional-provider suites without inherited credentials, in isolated processes."""

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.etree import ElementTree  # nosec B405 - local pytest report only

import yaml

ROOT = Path(__file__).resolve().parents[1]


def selected(skills):
    ids = []
    for row in skills:
        if any(
            item["id"] in {"fmp", "fmp_mcp", "finviz", "finviz_mcp"}
            and item["requirement"] == "optional"
            for item in row.get("integrations") or []
        ):
            name = row["id"]
            if not re.fullmatch("[a-z0-9][a-z0-9-]*", name) or name in ids:
                raise ValueError("invalid or duplicate skill id")
            ids.append(name)
    if not ids:
        raise ValueError("no optional provider suites found")
    return sorted(ids)


def run_suite(root, name):
    with tempfile.TemporaryDirectory() as home:
        env = {"PATH": os.environ["PATH"], "HOME": home, "PYTHONUTF8": "1", "CI": "true"}
        report = Path(home) / "result.xml"
        tests = root / "skills" / name / "scripts" / "tests"
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                str(tests),
                "-q",
                "--tb=short",
                f"--junitxml={report}",
            ],
            cwd=root,
            env=env,
            check=False,
        )
        if result.returncode or not report.is_file():
            return {"status": "fail", "exit_code": result.returncode}
        cases = list(ElementTree.parse(report).iter("testcase"))  # nosec B314 - created above
        skipped = sum(case.find("skipped") is not None for case in cases)
        if not cases or any(
            case.find("failure") is not None or case.find("error") is not None for case in cases
        ):
            return {"status": "fail"}
        return {
            "status": "incomplete" if skipped else "pass",
            "passed": len(cases) - skipped,
            "skipped": skipped,
        }


def main():
    catalog = yaml.safe_load((ROOT / "skills-index.yaml").read_text(encoding="utf-8"))
    results = {}
    for name in selected(catalog["skills"]):
        print(f"::group::{name}", flush=True)
        results[name] = run_suite(ROOT, name)
        print("::endgroup::", flush=True)
    status = {row["status"] for row in results.values()}
    code = 1 if "fail" in status else 2 if "incomplete" in status else 0
    payload = {
        "schema_version": 1,
        "outcome": ["pass", "fail", "incomplete"][code],
        "skills": results,
    }
    (ROOT / "keyless-results.json").write_text(
        json.dumps(payload, indent=2) + "\n", encoding="utf-8"
    )
    return code


if __name__ == "__main__":
    sys.exit(main())
