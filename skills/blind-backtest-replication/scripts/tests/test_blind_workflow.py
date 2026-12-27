"""Exercise the standalone CLI with fictional submissions and the actual A1 importer."""

import hashlib
import importlib.util
import io
import json
import shutil
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[2]
CLI = SKILL / "scripts" / "replicate.py"
AUDIT = SKILL.parent / "trading-strategy-auditor" / "scripts" / "audit.py"


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_cli():
    # Bind the skill's local dependencies only during import, even in a full-suite run.
    with pytest.MonkeyPatch.context() as patch:
        for name in ("blind_files", "blind_trace", "replicate"):
            spec = importlib.util.spec_from_file_location(name, CLI.with_name(f"{name}.py"))
            module = importlib.util.module_from_spec(spec)
            patch.setitem(sys.modules, name, module)
            spec.loader.exec_module(module)
        return module


replicate = _load_cli()


def run(*args, error=None):
    stdout, stderr = io.StringIO(), io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        status = replicate.main([str(arg) for arg in args])
    if error:
        assert status == 2 and error in stderr.getvalue(), stderr.getvalue()
        return None
    assert status == 0, stderr.getvalue()
    return json.loads(stdout.getvalue())


def test_standalone_demo_from_another_directory(tmp_path):
    proc = subprocess.run(
        [sys.executable, CLI, "demo", "--output-dir", "demo"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    report = load(tmp_path / "demo" / "comparison" / "report.json")
    assert json.loads(proc.stdout) == report
    assert report["reviewers"]["ada"]["trace_status"] == "match"
    assert report["reviewers"]["ben"]["trace_status"] == "different"


@pytest.fixture()
def study(tmp_path):
    return shutil.copytree(SKILL / "assets" / "demo", tmp_path / "study")


@pytest.fixture()
def workspace(study):
    root = study.parent / "ws"
    run("prepare", "--workspace", root, "--plan", study / "plan.json")
    return root


def freeze(root, study, name, *options, error=None):
    return run(
        "freeze", "--workspace", root, "--submission", study / f"{name}.json", *options, error=error
    )


def compare(root, *options, error=None):
    return run(
        "compare", "--workspace", root, "--output-dir", root.parent / "out", *options, error=error
    )


def updated_trace(study, change):
    path = study / "ada.csv"
    path.write_text(change(path.read_text(encoding="utf-8")), encoding="utf-8")
    payload = load(study / "ada.json")
    payload["output_sha256"] = sha(path)
    save(study / "ada.json", payload)


def test_clean_packet_and_detached_verification(workspace):
    packet = workspace / "reviewer"
    assert {p.name for p in packet.iterdir()} == {
        "prices.csv",
        "rules.md",
        "instructions.txt",
        "spec.json",
        "packet.json",
    }
    assert {p.name for p in (workspace / "author").iterdir()} == {"author.csv"}
    pin = sha(packet / "packet.json")
    assert run("verify", "--packet", packet, "--sha256", pin)["status"] == "packet_verified"
    run("verify", "--packet", packet, "--sha256", "0" * 64, error="unexpected packet digest")
    (packet / "extra.txt").write_text("unauthorized")
    run("verify", "--packet", packet, "--sha256", pin, error="inventory mismatch")


@pytest.mark.parametrize(
    "case,reason",
    [
        ("missing", "signals and pricing"),
        ("leak", "possible disclosure"),
        ("filename", "possible disclosure"),
        ("author_copy", "possible disclosure"),
        ("not_reviewed", "manual disclosure review"),
        ("duplicate", "duplicate reviewer"),
        ("bad_seed", "invalid seed"),
        ("bad_role", "invalid role"),
        ("escaped_spec", "possible disclosure in spec.json"),
        ("bad_limit", "invalid absolute tolerance"),
        ("path", "plain local"),
        ("symlink", "unsafe file"),
    ],
)
def test_prepare_rejects_invalid_or_leaking_input(study, case, reason):
    data = load(study / "plan.json")
    item = data["reviewer_files"][0]
    prices = study / "prices.csv"
    if case == "missing":
        prices.unlink()
    elif case == "leak":
        prices.write_text("Answer key: 8\n")
        item["sha256"] = sha(prices)
    elif case == "filename":
        prices.rename(study / "answer_key.csv")
        item["name"] = "answer_key.csv"
    elif case == "author_copy":
        shutil.copyfile(study / "author.csv", prices)
        item["sha256"] = sha(prices)
    elif case == "not_reviewed":
        data["disclosure_reviewed"] = False
    elif case == "duplicate":
        data["reviewers"] = ["ada", "ada"]
    elif case == "bad_seed":
        data["spec"]["seed"] = True
    elif case == "bad_role":
        item["role"] = ["input"]
    elif case == "escaped_spec":
        data["spec"]["sources"] = "正解：最終NAVは1008"
    elif case == "bad_limit":
        data["spec"]["tolerances"]["nav"] = -1
    elif case == "path":
        item["name"] = "../outside"
    elif case == "symlink":
        prices.rename(study / "copy")
        prices.symlink_to(study / "copy")
    save(study / "plan.json", data)
    destination = study.parent / "ws"
    run("prepare", "--workspace", destination, "--plan", study / "plan.json", error=reason)
    assert not destination.exists()


@pytest.mark.parametrize("payload", [[{"正解": 1008}], {"notes": ["履歴\n作者結果：1008"]}])
def test_verify_checks_decoded_keys_and_values_even_with_valid_digests(workspace, payload):
    packet = workspace / "reviewer"
    extra = packet / "inputs.json"
    save(extra, payload)
    inventory = packet / "packet.json"
    save(inventory, {**load(inventory), extra.name: sha(extra)})
    run("verify", "--packet", packet, "--sha256", sha(inventory), error="possible disclosure")


def test_wait_for_all_before_reading_author(study, workspace):
    freeze(workspace, study, "ada")
    (workspace / "author" / "author.csv").unlink()
    compare(workspace, error="missing first submissions: ben")
    assert not (workspace.parent / "out").exists()
    freeze(workspace, study, "ben")
    compare(workspace, error="inventory mismatch")


def test_immutable_first_revision_and_diagnosis(study, workspace):
    freeze(workspace, study, "ada")
    frozen = freeze(workspace, study, "ben")
    destination = workspace / "first" / "ben"
    assert frozen["receipt_sha256"] == sha(destination / "receipt.json")
    ben = load(study / "ben.json")
    ben.update(output="ada.csv", output_sha256=sha(study / "ada.csv"))
    save(study / "ben.json", ben)
    freeze(workspace, study, "ben", error="File exists")
    revision = freeze(workspace, study, "ben", "--revision")
    assert (
        workspace / "revisions" / ("ben-" + revision["receipt_sha256"]) / "trace.csv"
    ).read_bytes() == (study / "ada.csv").read_bytes()
    notes = study / "notes.json"
    save(notes, {"ben": {"cause": "implementation_error", "note": "order logger"}})
    result = compare(workspace, "--explanations", notes)
    assert result["blind_status"] == "declared_blind"
    assert result["trade_authorization"] == "NOT_AUTHORIZED"
    outcomes = result["reviewers"]
    assert outcomes["ada"]["trace_status"] == "match"
    assert outcomes["ben"]["diagnosis"]["cause"] == "implementation_error"
    assert outcomes["ben"]["first_difference"] == {
        "date": "2025-01-06",
        "field": "order",
        "key": "DEMO",
        "author": "BUY-2",
        "reviewer": "BUY-1",
    }
    assert outcomes["ben"]["receipt_sha256"] == frozen["receipt_sha256"]
    assert (workspace.parent / "out" / "ada" / "nav.csv").read_bytes() == (
        workspace.parent / "out" / "ben" / "nav.csv"
    ).read_bytes()


@pytest.mark.parametrize(
    "name,reason",
    [
        ("record.json", "changed record"),
        ("reviewer/prices.csv", "packet hash mismatch"),
        ("author/author.csv", "changed file"),
        ("first/ada/trace.csv", "changed submission"),
        ("first/ada/receipt.json", "changed receipt"),
    ],
)
def test_comparison_rechecks_digests(study, workspace, name, reason):
    for person in ("ada", "ben"):
        freeze(workspace, study, person)
    path = workspace / name
    path.write_bytes(path.read_bytes() + b" ")
    compare(workspace, error=reason)
    assert not (workspace.parent / "out").exists()


@pytest.mark.parametrize("case", ["prior_access", "role_overlap", "same_code_replay"])
def test_limits_prevent_clean_blind_claim(study, case):
    plan = load(study / "plan.json")
    submission = load(study / "ada.json")
    if case == "prior_access":
        submission["prior_access"] = True
    elif case == "role_overlap":
        plan["comparator"] = "ada"
    else:
        submission["replay_kind"] = case
    save(study / "plan.json", plan)
    save(study / "ada.json", submission)
    root = study.parent / "work"
    run("prepare", "--workspace", root, "--plan", study / "plan.json")
    for person in ("ada", "ben"):
        freeze(root, study, person)
    result = compare(root)
    assert result["blind_status"] == "limited"
    assert result["reviewers"]["ada"]["limitations"] == [case]
    replay = study.parent / "out" / "ada" / "replay.json"
    if case == "same_code_replay":
        assert load(replay)["replay_kind"] == case
    else:
        assert not replay.exists()


@pytest.mark.parametrize(
    "change,error",
    [
        (lambda s: s.replace(",1000", ",NaN"), "invalid nav"),
        (lambda s: s.replace(",1000", ",0"), "positive"),
        (lambda s: s.replace("2025-01-06", "2025-01-01"), "off-calendar"),
        (lambda s: s + s.splitlines()[1] + "\n", "duplicate trace"),
        (lambda s: s.replace("weight", "value"), "incorrect trace header"),
    ],
)
def test_bad_traces_are_rejected_before_freezing(study, workspace, change, error):
    updated_trace(study, change)
    freeze(workspace, study, "ada", error=error)
    assert not (workspace / "first" / "ada").exists()


def test_missing_keys_and_earliest_difference(study, workspace):
    def change(text):
        lines = text.splitlines()
        lines[1] = lines[1].replace("1000", "1000.000001")  # exactly at tolerance
        lines[2] = lines[2].replace("BUY-2@100", "BUY-2@101")
        return "\n".join([lines[0], lines[4], lines[2], lines[1], lines[5]])

    updated_trace(study, change)
    for person in ("ada", "ben"):
        freeze(workspace, study, person)
    outcome = compare(workspace)["reviewers"]["ada"]
    assert outcome["first_difference"]["field"] == "fill"
    assert outcome["missing_keys"] == [
        {"date": "2025-01-08", "key": "DEMO", "absent_from": "reviewer"}
    ]
    assert outcome["mismatch_counts"] == {"fill": 1, "row": 1}
    assert outcome["a1"] == "withheld_incomplete_nav"


def test_different_intermediate_nav_preserved(study, workspace):
    updated_trace(study, lambda s: s.replace(",1002", ",990"))
    for person in ("ada", "ben"):
        freeze(workspace, study, person)
    outcome = compare(workspace)["reviewers"]["ada"]
    assert outcome["first_difference"]["field"] == "nav"
    result = load(workspace.parent / "out" / "ada" / "replay.json")["producer_claimed_result"]
    assert result["first_divergence_date"] == "2025-01-07"
    assert result["max_abs_nav_rel_diff"] == pytest.approx(12 / 1002)


@pytest.mark.parametrize("broken", ["none", "run_id", "digest"])
def test_real_auditor_import(tmp_path, broken):
    demo = tmp_path / "demo"
    report = run("demo", "--output-dir", demo)
    assert report["reviewers"]["ben"]["diagnosis"] == {"cause": "unresolved"}
    case = demo / "comparison" / "ada"
    manifest = load(case / "manifest.json")
    if broken != "none":
        replay = load(case / "replay.json")
        replay["run_id"] = "foreign"
        save(case / "replay.json", replay)
        if broken == "run_id":
            manifest["artifacts"][-1]["sha256"] = sha(case / "replay.json")
            save(case / "manifest.json", manifest)
    subprocess.run(
        [
            sys.executable,
            AUDIT,
            "--manifest",
            case / "manifest.json",
            "--output-dir",
            tmp_path / "reports",
        ],
        check=True,
        capture_output=True,
    )
    audit = load(next((tmp_path / "reports").rglob("audit.json")))
    probe = next(
        p
        for c in audit["checks"]
        if c["id"] == "A1"
        for p in c["probes"]
        if p["id"] == "replay_divergence"
    )
    if broken == "none":
        assert probe["status"] == "PASS"
        assert probe["evidence_origin"] == "replayed"
    else:
        artifact = next(a for a in audit["artifacts"] if a["role"] == "replay_evidence")
        assert artifact["status"] == "quarantined"
        assert ("schema_invalid" if broken == "run_id" else "sha256_mismatch") in artifact[
            "reasons"
        ]
        assert probe["status"] == "NOT_TESTED"


def test_reference_code_is_only_copied_as_opaque_author_bytes(study):
    code = study / "author.py"
    code.write_text("raise RuntimeError('must never execute')\n")
    plan = load(study / "plan.json")
    plan["author_files"].append(
        {
            "name": code.name,
            "role": "code",
            "sha256": sha(code),
            "required_for": "source review",
        }
    )
    save(study / "plan.json", plan)
    ws = study.parent / "ws"
    run("prepare", "--plan", study / "plan.json", "--workspace", ws)
    assert (ws / "author" / code.name).read_bytes() == code.read_bytes()
    assert not (ws / "reviewer" / code.name).exists()
    for person in ("ada", "ben"):
        freeze(ws, study, person)
    assert compare(ws)["reviewers"]["ada"]["trace_status"] == "match"


def test_wrong_packet_or_unverified_submission_cannot_be_frozen(study, workspace):
    payload = load(study / "ada.json")
    save(study / "ada.json", {**payload, "packet_sha256": "1" * 64})
    freeze(workspace, study, "ada", error="different reviewer packet")
    save(study / "ada.json", {**payload, "output_sha256": "2" * 64})
    freeze(workspace, study, "ada", error="submission trace hash mismatch")
    save(study / "ada.json", {**payload, "prior_access": 0})
    freeze(workspace, study, "ada", error="declare prior access")
    assert not (workspace / "first" / "ada").exists()


def test_report_cannot_be_added_to_reviewer_bundle(study, workspace):
    run(
        "compare",
        "--workspace",
        workspace,
        "--output-dir",
        workspace / "reviewer" / "results",
        error="keep reports outside workspace",
    )
    run(
        "freeze",
        "--workspace",
        workspace,
        "--submission",
        workspace / "author" / "author.csv",
        error="keep incoming submissions outside",
    )
