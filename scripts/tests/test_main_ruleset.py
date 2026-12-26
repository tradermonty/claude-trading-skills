import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_main_ruleset_contexts():
    policy = json.loads((ROOT / "docs/dev/protect-main.json").read_text())
    assert policy["target"] == "branch"
    assert policy["conditions"]["ref_name"] == {"include": ["refs/heads/main"], "exclude": []}
    assert policy["bypass_actors"] == []
    rules = {item["type"]: item.get("parameters") for item in policy["rules"]}
    assert {"deletion", "non_fast_forward"} <= rules.keys()
    assert rules["pull_request"]["required_approving_review_count"] == 0
    checks = rules["required_status_checks"]
    assert checks["strict_required_status_checks_policy"]
    jobs = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())["jobs"]
    gate = jobs["required-ci"]
    assert set(gate["needs"]) == set(jobs) - {"required-ci", "sensitive-paths"}
    assert "always()" in gate["if"]
    docs = next(
        yaml.safe_load(p.read_text())
        for p in (ROOT / ".github/workflows").glob("*.yml")
        if p.read_text().startswith("name: Docs site")
    )
    assert {
        (row["context"], row["integration_id"]) for row in checks["required_status_checks"]
    } == {(gate["name"], 15368), (docs["jobs"]["build"]["name"], 15368)}
