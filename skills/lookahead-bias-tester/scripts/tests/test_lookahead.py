"""Offline invariance, coverage and A2 integration tests."""

import csv
import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL / "scripts"))
import lookahead as la

EXAMPLE = SKILL / "assets" / "example.json"


@pytest.fixture
def plan():
    return la.read(EXAMPLE)


def freeze(plan, adapter):
    job = la.prepare(plan)["repeat"]
    plan["baseline"] = la.respond(job, adapter)


def simulate(data, end_at, mode="trailing"):
    """Deliberate mistakes for testing. Refit every time using the supplied view."""
    times = data["decision_times"]
    prices = [r["value"] for r in data["decision_inputs"]["close_price"]["rows"]]
    out = []
    for i, at in enumerate(times):
        if at > end_at:
            break
        window = prices[max(0, i - 1) : i + 1]
        if mode == "centered":
            window = prices[max(0, i - 2) : i + 3]
        if mode == "full":
            window = prices
        signal = sum(window) / len(window) > 101.75
        out.append(
            {
                "at": at,
                "selection": ["DEMO"] if signal else [],
                "decision": "enter" if signal else "wait",
                "weights": {"DEMO": 0.5 if signal else 0.0},
                "orders": {"DEMO": 1} if signal else {},
                "nav": 1000,
            }
        )
    return out


def test_example_and_endpoints(plan):
    report, files = la.run(plan, adapter=la.demo)
    assert report["status"] == "PASS"
    assert len(files) == 4
    for doc in files.values():
        assert doc["result"]["first_changed_date"] is None
        assert doc["comparison_window"]["end"] < doc["cutoff_date"]
        assert doc["perturbed_inputs"] == ["close_price"]
    assert [r["nav"] for r in plan["baseline"]["records"]] == [1000, 1002, 1004, 1006, 1008]
    assert la.run(plan, adapter=la.demo) == (report, files)


def test_demo_matches_frozen_replication_trace(plan):
    # Compare independent fixtures. Equal ending NAV alone would miss a different trade.
    source = SKILL.parent / "blind-backtest-replication" / "assets" / "demo"
    spec = la.read(source / "plan.json")["spec"]
    for field in ("run_id", "strategy_version", "seed"):
        assert plan[field] == spec[field]
    with (source / "author.csv").open(encoding="utf-8", newline="") as stream:
        trace = list(csv.DictReader(stream))
    records = plan["baseline"]["records"]
    assert [r["at"][:10] for r in records] == [t["date"] for t in trace] == spec["calendar"]
    for row, expected in zip(records, trace):
        assert row["selection"] == [expected["selection"]]
        assert row["decision"] == expected["signal"]
        qty = row["orders"].get("DEMO")
        assert (f"BUY-{qty}" if qty else "-") == expected["order"]
        assert row["weights"]["DEMO"] == pytest.approx(
            float(expected["weight"]), abs=spec["tolerances"]["weight"]
        )
        assert row["nav"] == float(expected["nav"])


@pytest.mark.parametrize(
    "mode,expected", [("trailing", "PASS"), ("centered", "FAIL"), ("full", "FAIL")]
)
def test_transformations(plan, mode, expected):
    def adapter(data, end_at):
        return simulate(data, end_at, mode)

    freeze(plan, adapter)
    report, files = la.run(plan, adapter=adapter)
    assert report["status"] == expected
    if expected == "FAIL":
        first = report["first_change"]
        assert first["baseline"] != first["test"]
        assert first["at"] in plan["decision_times"]
        if mode == "full":
            assert any(doc["result"]["decisions_changed"] for doc in files.values())


def test_missing_input(plan):
    plan["decision_inputs"]["membership"] = {
        "kind": "membership",
        "availability": "published",
        "rows": [],
    }
    freeze(plan, simulate)
    report, files = la.run(plan, adapter=simulate)
    assert report["status"] == "INCOMPLETE"
    assert all(d["untested_inputs"] == ["membership"] for d in files.values())
    assert files


def test_seed_and_omitted_rows(plan):
    responses = {k: la.respond(job, la.demo) for k, job in la.prepare(plan).items()}
    responses["repeat"]["seed"] += 1
    report, files = la.run(plan, responses=responses)
    assert report["status"] == "INCOMPLETE" and not files
    responses["repeat"] = deepcopy(plan["baseline"])
    responses["repeat"]["records"][0]["decision"] = "hold"
    report, files = la.run(plan, responses=responses)
    assert report["status"] == "NONDETERMINISTIC" and not files
    responses["repeat"] = deepcopy(plan["baseline"])
    for reply in responses.values():
        reply["records"].pop()
    assert la.run(plan, responses=responses)[0]["status"] == "INCOMPLETE"


def _answers(plan, adapter=la.demo):
    return {k: la.respond(job, adapter) for k, job in la.prepare(plan).items()}


def test_missing_comparison_is_not_a_pass(plan):
    answers = _answers(plan)
    del answers["c1_i1_truncate_future"]
    report, files = la.run(plan, responses=answers)
    assert report["status"] == "INCOMPLETE"
    assert not files
    assert report["comparisons"][0]["status"] == "INCOMPLETE"


def test_cutoff_boundary_and_digest(plan):
    answers = _answers(plan)
    answers["c1_i1_truncate_future"]["records"][-1]["orders"] = {"DEMO": 1}
    report, files = la.run(plan, responses=answers)
    assert report["first_change"]["at"] == plan["cutoffs"][0]
    assert report["first_change"]["field"] == "orders"
    # Boundary lies outside the auditor's permitted, lagged window.
    assert report["status"] == "FAIL" and not files
    answers["c1_i1_truncate_future"]["input_sha256"] = "0" * 64
    report, files = la.run(plan, responses=answers)
    assert report["status"] == "INCOMPLETE" and not files


def test_history_cutoff_and_multiple_input_types(plan):
    times = plan["decision_times"]
    for kind in ("membership", "training", "feature"):
        plan["decision_inputs"][kind] = {
            "kind": kind,
            "availability": "published",
            "rows": [
                {
                    "event_at": times[0],
                    "available_at": times[0],
                    "key": "DEMO",
                    "value": False if kind == "membership" else 0,
                },
                # Revision of a past observation released after the first cutoff
                {
                    "event_at": times[0],
                    "available_at": "2025-01-08T21:00:01+00:00",
                    "key": "DEMO",
                    "value": True if kind == "membership" else 5,
                },
                {
                    "event_at": times[-1],
                    "available_at": times[-1],
                    "key": "DEMO",
                    "value": True if kind == "membership" else 7,
                },
            ],
        }
    before = deepcopy(plan)
    requests = la.prepare(plan)
    assert plan == before
    for i, key in enumerate(sorted(plan["decision_inputs"]), 1):
        source = plan["decision_inputs"][key]
        if key == "close_price":
            continue
        first = requests[f"c1_i{i}_truncate_future"]["data"]["decision_inputs"]
        assert first[key]["rows"] == source["rows"][:1]
        assert first["close_price"] == plan["decision_inputs"]["close_price"]
        later = requests[f"c2_i{i}_truncate_future"]["data"]["decision_inputs"]
        assert later[key]["rows"] == source["rows"][:2]
        noise = requests[f"c1_i{i}_replace_future_with_noise"]["data"]["decision_inputs"]
        assert noise[key]["rows"][0] == source["rows"][0]
        assert noise[key]["rows"][1]["value"] != source["rows"][1]["value"]
    freeze(plan, simulate)
    report, files = la.run(plan, adapter=simulate)
    assert report["status"] == "PASS"
    assert report["tested_inputs"] == sorted(plan["decision_inputs"])
    assert len(files) == 16


@pytest.mark.parametrize("share_spec", [False, True])
def test_shared_python_inputs_are_perturbed_independently(plan, share_spec):
    source = plan["decision_inputs"]["close_price"]
    plan["decision_inputs"]["other_price"] = source if share_spec else dict(source)

    def adapter(data, end_at):
        # A deliberately leaky rule compares the entire overlapping price series.
        inputs = data["decision_inputs"]
        pairs = zip(inputs["close_price"]["rows"], inputs["other_price"]["rows"])
        records = simulate(data, end_at)
        if any(a["value"] != b["value"] for a, b in pairs):
            records[0]["decision"] = "changed"
        return records

    freeze(plan, adapter)
    serialized = json.loads(la.encode(plan))
    report, docs = la.run(plan, adapter=adapter)
    assert report["status"] == "FAIL"
    assert docs["c1_i1_replace_future_with_noise"]["result"]["decisions_changed"] == 1
    assert la.prepare(plan) == la.prepare(serialized)
    assert (report, docs) == la.run(serialized, adapter=adapter)


def test_observable_decisions_before_close(plan):
    plan["cutoffs"] = ["2025-01-08T15:59:59-05:00"]
    report, files = la.run(plan, adapter=la.demo)
    assert report["status"] == "PASS"
    assert report["comparisons"][0]["observations"] == 2
    assert report["comparisons"][0]["changed_input_rows"] == 3
    assert len(files) == 2


def test_adaptation_and_removing_missing_timestamps(plan):
    plan["cutoffs"] = plan["decision_times"][-1:]
    report, files = la.run(plan, adapter=la.demo)
    assert report["status"] == "INCOMPLETE"
    assert not files
    plan["cutoffs"] = plan["decision_times"][:1]
    report, files = la.run(plan, adapter=la.demo)
    assert report["status"] == "PASS"
    assert not files


def test_decision_changes_count_once(plan):
    responses = _answers(plan)
    name = "c1_i1_truncate_future"
    row = responses[name]["records"][0]
    row.update(selection=[], decision="hold", orders={}, weights={"DEMO": 0.25}, nav=990)
    report, files = la.run(plan, responses=responses)
    assert report["status"] == "FAIL"
    assert files[name]["result"] == {
        "nav_changed": 1,
        "decisions_changed": 1,
        "weights_changed": 1,
        "first_changed_date": "2025-01-06",
        "max_abs_weight_diff": 0.25,
        "max_abs_nav_rel_diff": 0.01,
    }
    assert report["comparisons"][0]["max_abs_diff"]["orders"] == 2


def test_untrusted_adapter_isolation_and_incomplete_trial(plan):
    before = deepcopy(plan)

    def adapter(data, end_at):
        result = la.demo(data, end_at)
        data.clear()
        if end_at == plan["cutoffs"][0]:
            result[-1]["nav"] = float("nan")
        return result

    report, files = la.run(plan, adapter=adapter)
    assert plan == before
    assert not files
    assert report["status"] == "INCOMPLETE"


@pytest.mark.parametrize(
    "key,bad",
    [
        ("cutoffs", ["2025-01-06T16:00:00"]),
        ("cutoffs", ["2025-01-06T16:00:00+11:00"]),
        ("cutoffs", ["2025-02-01T16:00:00-05:00"]),
        ("seed", True),
        ("execution_lag_sessions", -1),
        ("training_window_sessions", 0.25),
        ("decision_inputs", {}),
        ("decision_times", []),
        ("strategy_version", 1),
        ("tolerance", {"weight_abs": -1, "nav_rel": 1e-9}),
        ("command", "echo forbidden"),
    ],
)
def test_invalid_plan(plan, key, bad):
    plan[key] = bad
    with pytest.raises(ValueError):
        la.prepare(plan)


def test_prepare_and_compare_cli(plan, tmp_path, capsys):
    args = ["--manifest", EXAMPLE, "--output-dir"]
    assert la.main([*args, tmp_path / "jobs", "--prepare"]) == 0
    prepared = la.read(tmp_path / "jobs/requests.json")
    assert prepared == la.prepare(plan)
    responses = tmp_path / "responses.json"
    responses.write_bytes(la.encode(_answers(plan)))
    assert la.main([*args, tmp_path / "reports", "--responses", responses]) == 0
    assert la.main([*args, tmp_path / "builtin"]) == 0
    assert la.read(tmp_path / "reports/report.json") == la.read(tmp_path / "builtin/report.json")
    assert la.main([*args, tmp_path / "builtin"]) == 2
    assert "must be empty" in capsys.readouterr().err


def test_duplicate_and_nonfinite(tmp_path):
    bad = tmp_path / "bad.json"
    for content in ('{"a": 0, "a": 1}', '{"a": NaN}', '{"a": 1e999}'):
        bad.write_text(content)
        with pytest.raises(ValueError):
            la.read(bad)


@pytest.mark.parametrize("scenario", ["trailing", "full", "missing", "wrong_hash", "wrong_run"])
def test_real_auditor_a2(plan, tmp_path, scenario):
    auditor = SKILL.parent / "trading-strategy-auditor"
    src = auditor / "assets/examples/standard-positive"
    manifest = la.read(src / "manifest.json")
    plan["run_id"] = manifest["run_id"]
    plan["strategy_version"] = manifest["claim"]["strategy"]["version"]
    # Keep the fixture inside the auditor's 2024 claim period and on session dates.
    times = [f"2024-01-{n:02}T16:00:00-05:00" for n in range(8, 13)]
    plan.update(decision_times=times, cutoffs=times[2:4])
    for row, t in zip(plan["decision_inputs"]["close_price"]["rows"], times):
        row.update(event_at=t, available_at=t)
    if scenario == "missing":
        plan["decision_inputs"]["training"] = {
            "kind": "training",
            "availability": "published",
            "rows": [],
        }
        manifest["claim"]["decision_inputs"].append("training")

    def adapter(data, end_at):
        return simulate(data, end_at, "full" if scenario == "full" else "trailing")

    freeze(plan, adapter)
    report, docs = la.run(plan, adapter=adapter)
    assert len(docs) == 4
    manifest["artifacts"] = [
        a for a in manifest["artifacts"] if a["role"] != "perturbation_evidence"
    ]
    for a in manifest["artifacts"]:
        (tmp_path / a["path"]).write_bytes((src / a["path"]).read_bytes())
    for name, doc in docs.items():
        if scenario == "wrong_run":
            doc["run_id"] = "other"
        artifact = la.artifact(plan, name, doc)
        if scenario == "wrong_hash":
            artifact["sha256"] = "0" * 64
        manifest["artifacts"].append(artifact)
        (tmp_path / artifact["path"]).write_bytes(la.encode(doc))
    path = tmp_path / "manifest.json"
    path.write_bytes(la.encode(manifest))
    subprocess.run(
        [
            sys.executable,
            str(auditor / "scripts/audit.py"),
            "--manifest",
            str(path),
            "--output-dir",
            str(tmp_path),
        ],
        check=True,
    )
    audit = la.read(next(tmp_path.glob("trading_strategy_audit_*/audit.json")))
    probes = {x["id"]: x for x in audit["checks"][1]["probes"]}
    if scenario == "missing":
        assert report["status"] == "INCOMPLETE"
        assert probes["perturbation_coverage"]["status"] == "WARN"
    elif scenario == "full":
        assert probes["future_perturbation"]["status"] == "FAIL"
        assert audit["disposition"] == "INVALID_BACKTEST"
    elif scenario.startswith("wrong"):
        assert probes["future_perturbation"]["status"] == "NOT_TESTED"
    else:
        assert probes["future_perturbation"]["status"] == "PASS"
        assert probes["perturbation_coverage"]["status"] == "PASS"


def test_training_refits_use_latest_available_vintages(plan):
    times = plan["decision_times"]
    plan["training_window_sessions"] = 2
    training = deepcopy(plan["decision_inputs"]["close_price"])
    training["kind"] = "training"
    training["rows"].append(
        {"key": "DEMO", "value": 50.0, "event_at": times[1], "available_at": times[2]}
    )
    plan["decision_inputs"]["labels"] = training
    assert [r["value"] for r in la.history(plan, "labels", times[1])] == [100, 101]
    assert [r["value"] for r in la.history(plan, "labels", times[2])] == [50, 102]

    def refit(data, end_at):
        rows = simulate(data, end_at)
        for row in rows:
            labels = la.history(data, "labels", row["at"])
            row["weights"] = {"DEMO": sum(v["value"] for v in labels) / len(labels) / 1000}
        return rows

    freeze(plan, refit)
    report, _ = la.run(plan, adapter=refit)
    assert report["status"] == "PASS"


def test_bad_terminal_record_blocks_clean_evidence(plan):
    responses = _answers(plan)
    responses["c1_i1_replace_future_with_noise"]["records"][-1]["forced_liquidation"] = True
    report, docs = la.run(plan, responses=responses)
    assert report["status"] == "INCOMPLETE"
    assert not docs


def test_identical_baseline_but_extra_trial_is_rejected(plan):
    answers = _answers(plan)
    answers["forgotten_trial"] = deepcopy(answers["repeat"])
    with pytest.raises(ValueError, match="unexpected"):
        la.run(plan, responses=answers)


def test_price_and_training_windows_cannot_be_changed_after_freeze(plan):
    plan["training_window_sessions"] = 5
    with pytest.raises(ValueError, match="digest"):
        la.run(plan, adapter=la.demo)


def test_frozen_cutoff_asof_early_membership(plan):
    times = plan["decision_times"]
    plan["decision_inputs"]["members"] = {
        "kind": "membership",
        "availability": "published",
        "rows": [{"event_at": times[-1], "available_at": times[0], "key": "DEMO", "value": True}],
    }
    assert la.history(plan, "members", times[0])[0]["value"]
    plan["decision_inputs"]["members"]["availability"] = "effective_and_published"
    assert la.history(plan, "members", times[0]) == []


def test_future_hidden_no_order_mismatch_and_tolerances(plan):
    plan["cutoffs"] = [plan["decision_times"][0]]
    answers = _answers(plan)
    # The entry at today's close is pending until tomorrow, so no fill is required yet.
    for key, response in answers.items():
        if key != "repeat":
            assert len(response["records"]) == 1
            assert response["records"][0]["orders"] == {"DEMO": 2}
            response["records"][0]["nav"] += 1e-7
    report, _ = la.run(plan, responses=answers)
    assert report["status"] == "PASS"
    assert report["comparisons"][0]["max_abs_diff"]["nav"] > 0
