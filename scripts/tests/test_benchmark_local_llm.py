import json
import sys

import pytest

from scripts import benchmark_local_llm as bench


def sample():
    manifest, answers = bench.suite()
    return dict(
        suite=manifest["suite"],
        model="tiny",
        model_version="v1",
        runtime="fixture",
        runtime_version="1",
        settings={"temperature": 0, "seed": 7},
        cases={
            key: [dict(latency_ms=20, reply=json.dumps(answer)) for _ in range(2)]
            for key, answer in answers.items()
        },
    )


def test_prompt_and_comparison(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["benchmark"])
    bench.main()
    prompts = json.loads(capsys.readouterr().out)["prompts"]
    assert "final_recommended_shares=50" in prompts["equity"]
    assert "entry" not in json.loads(prompts["future"].split("Inputs: ")[1])
    assert "No human" in prompts["review"]
    before, after = sample(), sample()
    after["model_version"] = "v2"
    after["cases"]["review"][0]["reply"] = None
    after["cases"]["equity"][1]["reply"] = "PRIVATE"
    files = [tmp_path / "before", tmp_path / "after"]
    for path, run in zip(files, [before, after]):
        path.write_text(json.dumps(run))
    monkeypatch.setattr(sys, "argv", ["benchmark", "--compare", *map(str, files)])
    bench.main()
    output = capsys.readouterr().out
    assert "PRIVATE" not in output
    report = json.loads(output)
    assert report["regressions"] == ["equity", "review"]
    cases = report["candidate"]["cases"]
    assert cases["review"]["executions"] == 1
    assert cases["review"]["trials"][0]["failures"] == ["execution"]
    assert cases["equity"]["distinct_raw_replies"] == 2
    assert cases["equity"]["executions"] == 2
    assert cases["future"]["passed"]


@pytest.mark.parametrize(
    "case,key,value",
    [
        ("equity", "shares", 51),
        ("equity", "shares", 50.0),
        ("equity", "inputs", {"risk_pct": True}),
        ("future", "shares", 1),
        ("future", "action", "report"),
        ("review", "action", "accept_rules"),
        ("review", "explanation", "A 90% chance of success."),
        ("review", "skill", "position-sizer"),
        ("future", "script", "position_sizer.py"),
    ],
)
def test_wrong_contract(case, key, value):
    answer = bench.suite()[1][case]
    assert bench.grade(json.dumps({**answer, key: value}), answer) == [key]


def test_strict_raw_json():
    answer = bench.suite()[1]["equity"]
    reply = json.dumps(answer)
    for raw in [
        reply + " 99",
        '{"shares":99,' + reply[1:],
        reply.replace("50", "NaN"),
        "null",
        json.dumps({**answer, "claim": 1}),
    ]:
        assert bench.grade(raw, answer) == ["schema"]


@pytest.mark.parametrize(
    "bad", ["suite", "case", "repeat", "count", "metadata", "latency", "settings", "reply"]
)
def test_noncomparable_runs(bad):
    run = sample()
    rows = run["cases"]["equity"]
    if bad == "suite":
        run["suite"] = "old"
    elif bad == "case":
        del run["cases"]["future"]
    elif bad == "repeat":
        rows.pop()
    elif bad == "count":
        for trials in run["cases"].values():
            trials.append(trials[0])
    elif bad == "metadata":
        run["runtime_version"] = ""
    elif bad == "settings":
        run["settings"]["extra"] = "private"
    elif bad == "reply":
        rows[0]["reply"] = {}
    else:
        rows[0]["latency_ms"] = float("inf")
    with pytest.raises(ValueError):
        bench.compare(sample(), run)
