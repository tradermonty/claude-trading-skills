"""Only a small set of dated facts may reach a public decision case."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from markdown_it import MarkdownIt

from scripts import decision_case

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "examples" / "decision-cases" / "few-leaders.json"
POST = EXAMPLE.with_suffix(".md")


@pytest.fixture
def case():
    return {
        "version": "case-v1",
        "decided_on": "2026-05-04",
        "market": {"as_of": "2026-05-01", "state": "follow_through"},
        "leadership": {"as_of": "2026-05-04", "state": "narrow"},
        "setup": {"as_of": "2026-05-04", "state": "near_pivot"},
        "risk_budget": "limited",
        "horizon": "days",
        "priority": "leadership",
        "outcome": {"observed_on": "2026-05-11", "choice": "wait", "result": "faded"},
    }


def _cli(*args):
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts/decision_case.py"), *args],
        capture_output=True,
        encoding="utf-8",
    )


def test_example_is_reproducible_and_closed_by_default(case):
    assert json.loads(EXAMPLE.read_text(encoding="utf-8")) == case
    rendered = _cli("render", EXAMPLE)
    assert rendered.returncode == 0, rendered.stderr
    assert rendered.stdout == POST.read_text(encoding="utf-8")
    assert _cli("check", EXAMPLE, "--post", POST).returncode == 0
    html = MarkdownIt("gfm-like", {"html": True, "linkify": False}).render(rendered.stdout)
    assert html.count("<details") == html.count("</details>") == 1
    prompt, reveal = html.split("<details>")
    assert prompt.count("<li>") == 3
    assert "2026-05-11" not in prompt
    assert "I waited" not in prompt
    assert "2026-05-11" in reveal and "I waited" in reveal
    assert reveal.strip().endswith("</details>") and "<summary>" in reveal


def test_changing_the_answer_cannot_change_the_prompt(case):
    first = decision_case.render(case).split("<details>")
    case["outcome"] = {"observed_on": "2026-05-05", "choice": "pass", "result": "broadened"}
    second = decision_case.render(case).split("<details>")
    assert first[0] == second[0] and first[1] != second[1]


@pytest.mark.parametrize("group", ["market", "leadership", "setup"])
def test_each_observation_must_be_available_when_deciding(case, group):
    case[group]["as_of"] = "2026-05-05"
    with pytest.raises(ValueError, match="after"):
        decision_case.render(case)


@pytest.mark.parametrize("bad", ["2026-05-04", "2026-05-03", "2026-02-29", "20260511", 500, None])
def test_outcome_has_a_strictly_later_calendar_date(case, bad):
    case["outcome"]["observed_on"] = bad
    with pytest.raises(ValueError):
        decision_case.render(case)


@pytest.mark.parametrize(
    "parent,key,value",
    [
        ("", "account_id", "fictional"),
        ("", "broker", "fictional"),
        ("", "position_size", 10000),
        ("", "ticker", "TEST"),
        ("", "priority", "outcome"),
        ("", "risk_budget", "$1,200"),
        ("", "horizon", "５０００円"),
        ("", "version", True),
        ("", "market", None),
        ("", "setup", []),
        ("market", "as_of", "2026-05-03\n100 USD"),
        ("leadership", "state", {"amount": 1}),
        ("setup", "state", "near_pivot <!-- contact -->"),
        ("outcome", "account", False),
        ("outcome", "result", "profit EUR 500"),
        ("outcome", "choice", "wait\n</details>"),
    ],
)
def test_only_known_fields_and_values_are_public(case, parent, key, value):
    target = case[parent] if parent else case
    target[key] = value
    with pytest.raises(ValueError):
        decision_case.render(case)


def test_partial_case_fails_without_output(case):
    del case["outcome"]["result"]
    with pytest.raises(ValueError):
        decision_case.render(case)


@pytest.mark.parametrize("key", ["market", "state", "choice"])
def test_duplicate_keys_cannot_hide_an_earlier_private_value(tmp_path, case, key):
    source = tmp_path / "case.json"
    raw = json.dumps(case).replace(f'"{key}":', f'"{key}":"PRIVATE","{key}":', 1)
    source.write_text(raw, encoding="utf-8")
    result = _cli("render", source)
    assert result.returncode == 1 and not result.stdout
    assert "Duplicate" in result.stderr and "PRIVATE" not in result.stderr


@pytest.mark.parametrize(
    "raw",
    [
        '{"market":"PRIVATE","market":1}',
        '{"outcome":{"choice":"PRIVATE","choice":"pass"}}',
        '{"PRIVATE":',
        '["PRIVATE"]',
        "[" * 2000,
    ],
)
def test_invalid_input_does_not_echo_content_or_path(tmp_path, raw):
    source = tmp_path / "PRIVATE.json"
    source.write_text(raw, encoding="utf-8")
    result = _cli("render", source)
    assert result.returncode == 1 and not result.stdout
    assert result.stderr and "PRIVATE" not in result.stderr and "Traceback" not in result.stderr


@pytest.mark.parametrize(
    "edit",
    [
        lambda text: "Account PRIVATE\n" + text,
        lambda text: text.replace("<details>", "<details open>"),
        lambda text: text.replace("2026-05-01", "2026-05-20"),
        lambda text: text.replace("</details>", "USD 500\n</details>"),
        lambda text: text + "<!-- PRIVATE -->",
        lambda text: text.replace("\n", "\rPRIVATE\n"),
    ],
)
def test_check_rejects_edits_anywhere_without_echoing_them(tmp_path, edit):
    dest = tmp_path / "post.md"
    original = POST.read_text(encoding="utf-8")
    dest.write_bytes(edit(original).encode())
    result = _cli("check", EXAMPLE, "--post", dest)
    assert result.returncode == 1 and not result.stdout
    assert result.stderr and "PRIVATE" not in result.stderr


def test_documented_sources_and_commands_in_each_language():
    for lang in ("en", "ja"):
        folder = ROOT / "docs" / lang
        page = (folder / "decision-cases.md").read_text(encoding="utf-8")
        assert f"/{lang}/decision-cases/" in (folder / "index.md").read_text(encoding="utf-8")
        assert "scripts/decision_case.py render" in page
        assert "scripts/decision_case.py check" in page
        assert "stockbee-setup-fluency-trainer" in page
        assert "examples/decision-cases/few-leaders.md" in page
