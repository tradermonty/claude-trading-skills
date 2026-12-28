"""Run the documented example offline and pass its note to the real journal."""

import json
import os
import subprocess
import sys
from pathlib import Path

import forward_cli
import pytest
from forward_plan import make_plan
from forward_render import plan_text

SKILL = Path(__file__).resolve().parents[2]
ASSETS = SKILL / "assets"
JOURNAL = SKILL.parent / "strategy-research-journal/scripts/journal.py"


def cli(*args):
    command = [sys.executable, "-S", SKILL / "scripts/forward_cli.py", *args]
    return subprocess.run(command, capture_output=True, text=True, timeout=120)


@pytest.fixture(scope="module")
def example(tmp_path_factory):
    out = tmp_path_factory.mktemp("example")
    first = cli("design", "--design", ASSETS / "design.json", "--output-dir", out / "plan")
    assert (first.returncode, first.stdout) == (0, "READY PROSPECTIVE\n"), first.stderr
    return out


def test_example_matches_the_expected_files(example):
    done = cli(
        *("review", "--plan", example / "plan/plan.json"),
        *("--review", ASSETS / "review.json", "--output-dir", example / "review"),
    )
    assert done.stdout == "research KEEP_COLLECTING, operating UNMET\n", done.stderr
    for name in ("plan", "review"):
        text = (example / name / f"{name}.md").read_text(encoding="utf-8")
        assert text == (ASSETS / f"expected/{name}.md").read_text(encoding="utf-8")
        assert "places no orders" in text or "Research:" in text


def test_only_the_named_files_are_written(example):
    names = {path.name for path in (example / "plan").iterdir()}
    assert names == {"plan.json", "plan.md", "journal-event.json"}


def test_original_plan_is_never_overwritten(example, demo, tmp_path, capsys):
    plan = example / "plan/plan.json"
    before = plan.read_bytes()
    change = demo(amendment_reason="Fewer signals", sampling__signals_per_week=8)
    source = tmp_path / "design.json"
    source.write_text(json.dumps(change), encoding="utf-8")
    args = ["design", "--design", str(source), "--amends", str(plan), "--output-dir"]
    assert forward_cli.main([*args, str(plan.parent)]) == 2
    assert "fresh output directory" in capsys.readouterr().err
    assert forward_cli.main([*args, str(tmp_path / "v2")]) == 0
    assert plan.read_bytes() == before
    text = (tmp_path / "v2/plan.md").read_text(encoding="utf-8")
    assert "version 2" in text and json.loads(before)["plan_sha256"] in text
    note = json.loads((tmp_path / "v2/journal-event.json").read_text(encoding="utf-8"))
    assert note["payload"]["extra"]["amends_plan_sha256"] == json.loads(before)["plan_sha256"]


@pytest.mark.parametrize("text", ["{", '{"schema": 1, "schema": 2}', '{"a": NaN}', "[]"])
def test_unreadable_input_exits_2(tmp_path, capsys, text):
    source = tmp_path / "design.json"
    source.write_text(text, encoding="utf-8")
    out = tmp_path / "out"
    assert forward_cli.main(["design", "--design", str(source), "--output-dir", str(out)]) == 2
    assert capsys.readouterr().err.startswith("forward-test: ")
    assert not out.exists()


def test_missing_file_is_named(tmp_path, capsys):
    source = str(tmp_path / "none.json")
    assert forward_cli.main(["design", "--design", source, "--output-dir", str(tmp_path)]) == 2
    assert "none.json: file not found" in capsys.readouterr().err


def test_plan_without_a_count_explains_itself(simple):
    text = plan_text(make_plan(simple(history__spread=None)))
    assert "**NO_ESTIMATE**" in text and "spread of outcomes is unknown" in text
    assert "## Error rates" not in text and "## Observations and time" not in text


def test_user_text_cannot_change_the_report(simple):
    text = plan_text(make_plan(simple(hypothesis="a | b\n# <b>[x](y)")))
    assert "Hypothesis: a \\| b \\# \\<b\\>\\[x\\](y)" in text


def journal(*args, home):
    done = subprocess.run(
        [sys.executable, JOURNAL, *args],
        capture_output=True,
        text=True,
        timeout=60,
        env={**os.environ, "HOME": str(home)},
    )
    assert done.returncode == 0, done.stderr
    return done.stdout


@pytest.mark.skipif(not JOURNAL.exists(), reason="strategy-research-journal is not installed")
def test_note_is_accepted_by_the_real_journal(example, tmp_path):
    book = tmp_path / "book"
    journal("init", "--journal", book, "--journal-id", "jr-demo", "--title", "Demo", home=tmp_path)
    template = json.loads(
        (JOURNAL.parents[1] / "assets/event-template.json").read_text(encoding="utf-8")
    )["events"]
    template["revision_declared"]["payload"]["revision_id"] = "demo-1336-revision"
    names = ("family_declared", "hypothesis_declared", "holdout_declared", "revision_declared")
    events = [template[name] for name in names]
    events.append(json.loads((example / "plan/journal-event.json").read_text(encoding="utf-8")))
    for number, event in enumerate(events):
        source = tmp_path / f"{number}.json"
        source.write_text(json.dumps(event), encoding="utf-8")
        journal("append", "--journal", book, "--event", source, home=tmp_path)
    journal("validate", "--journal", book, home=tmp_path)
    stored = json.loads((book / "events.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    plan = json.loads((example / "plan/plan.json").read_text(encoding="utf-8"))
    assert stored["payload"]["target_id"] == "demo-1336-revision"
    assert stored["payload"]["extra"]["plan_sha256"] == plan["plan_sha256"]
    assert stored["capture"] == "contemporaneous"
