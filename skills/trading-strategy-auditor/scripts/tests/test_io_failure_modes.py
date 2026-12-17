"""Untrusted-input failure-mode matrix (plan 9.2 for the inputs this version reads)."""

import json
import os
import stat

import auditor_io as aio
import auditor_manifest as am
import auditor_series as sres
import fixture_builder as fb
import pytest


def _write_manifest(tmp_path, content):
    path = tmp_path / "m.json"
    path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    return path


# ---------------------------------------------------------------------------
# Manifest: exit 2, no report
# ---------------------------------------------------------------------------


def test_manifest_missing_directory_fifo_exit_2(tmp_path):
    for path in (tmp_path / "nope.json", tmp_path):
        code, report, _ = fb.run_cli(path, tmp_path / "out")
        assert code == 2 and report is None
    fifo = tmp_path / "fifo.json"
    os.mkfifo(fifo)
    code, report, _ = fb.run_cli(fifo, tmp_path / "out")
    assert code == 2 and report is None


NASTY = [
    b"\xff\xfe not utf8",
    b"{not json",
    b"[]",
    b'"text"',
    b'{"schema": "wrong", "schema_version": "1.0"}',
    b'{"schema": "trading_strategy_audit_manifest", "schema_version": "9.9"}',
    b'{"schema": 5, "schema_version": "1.0"}',
    b'{"schema": ["x"], "schema_version": ["1.0"]}',
    b'{"schema": "trading_strategy_audit_manifest", "schema_version": 1.0}',
    b'{"schema": "trading_strategy_audit_manifest", "schema_version": "1.0", "x": NaN}',
    b'{"schema": "trading_strategy_audit_manifest", "schema_version": "1.0", "x": Infinity}',
    b'{"schema": "trading_strategy_audit_manifest", "schema_version": "1.0", "x": 1e309}',
    b'{"schema": "trading_strategy_audit_manifest", "schema_version": "1.0", "x": '
    + b"9" * 5000
    + b"}",
    b'{"schema": "trading_strategy_audit_manifest", "schema_version": "1.0", "x": '
    + b"9" * 400
    + b"}",
    b"[" * 100000,
    b'{"a": 1, "a": 2}',
]


@pytest.mark.parametrize("content", NASTY)
def test_manifest_nasty_inputs_exit_2(tmp_path, content):
    code, report, _ = fb.run_cli(_write_manifest(tmp_path, content), tmp_path / "out")
    assert code == 2 and report is None


def test_manifest_over_16_mib_exit_2(tmp_path):
    big = b'{"pad": "' + b"a" * (aio.MAX_ARTIFACT_BYTES + 10) + b'"}'
    code, report, _ = fb.run_cli(_write_manifest(tmp_path, big), tmp_path / "out")
    assert code == 2 and report is None


# ---------------------------------------------------------------------------
# Claim fields: manifest_invalid blocker, never an exception
# ---------------------------------------------------------------------------

ENUM_FIELDS = [
    ("goal",),
    ("claim_scope",),
    ("primary_metric", "name"),
    ("primary_metric", "direction"),
    ("universe", "kind"),
    ("trading_clock", "execution"),
    ("costs", "basis"),
    ("units", "return_unit"),
]
BAD_VALUES = [["x"], {"a": 1}, 5, True, None, "bogus"]


@pytest.mark.parametrize("field", ENUM_FIELDS)
@pytest.mark.parametrize("bad", BAD_VALUES)
def test_claim_enum_bad_values(tmp_path, field, bad):
    claim = fb.base_claim()
    target = claim
    for key in field[:-1]:
        target = target[key]
    target[field[-1]] = bad
    manifest = {
        "schema": "trading_strategy_audit_manifest",
        "schema_version": "1.0",
        "run_id": "r1",
        "requested_mode": "quick_review",
        "as_of": "2025-01-15",
        "claim": claim,
    }
    m = am.validate_manifest(manifest)
    assert m["errors"], (field, bad)


def test_claim_enum_through_cli_blocks_insufficient(tmp_path):
    case = fb.standard_case(tmp_path / "c")
    case.manifest["claim"]["goal"] = ["return"]
    code, report, _ = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"
    assert "manifest_invalid" in fb.blocker_codes(report)
    assert all(c["status"] == "NOT_TESTED" for c in report["checks"])


@pytest.mark.parametrize(
    "mutate",
    [
        lambda c: c["trading_clock"].__setitem__("execution_lag_sessions", True),
        lambda c: c["costs"].__setitem__("commission_bps", True),
        lambda c: c["decision_criteria"].__setitem__("min_worthwhile_improvement", True),
        lambda c: c.__setitem__("rule_frozen", "yes"),
        lambda c: c["risk_limits"].__setitem__("max_drawdown", True),
    ],
)
def test_bool_where_number_expected_is_manifest_invalid(mutate):
    claim = fb.base_claim()
    mutate(claim)
    manifest = {
        "schema": "trading_strategy_audit_manifest",
        "schema_version": "1.0",
        "run_id": "r1",
        "requested_mode": "quick_review",
        "as_of": "2025-01-15",
        "claim": claim,
    }
    assert am.validate_manifest(manifest)["errors"]


# ---------------------------------------------------------------------------
# Artifact paths and files
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_path", ["../x", "/etc/passwd", "C:x", "a\\b", "a/./b", "", "a/../b", "a:b"]
)
def test_artifact_bad_paths_quarantined(tmp_path, bad_path):
    case = fb.standard_case(tmp_path / "c")
    case.manifest["artifacts"][0]["path"] = bad_path
    code, report, _ = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0
    art = report["artifacts"][0]
    assert art["status"] == "quarantined" and art["reasons"] == ["path_invalid"]
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"


def test_symlinked_file_and_parent_rejected(tmp_path):
    case = fb.standard_case(tmp_path / "c")
    root = case.root
    (root / "real").mkdir()
    (root / "real" / "x.csv").write_text("date,nav\n2024-01-02,1\n")
    os.symlink(root / "real", root / "lnk")
    os.symlink(root / "benchmark.csv", root / "link.csv")
    outside = tmp_path / "outside.csv"
    outside.write_text("date,nav\n")
    os.symlink(outside, root / "out.csv")
    for i, rel in enumerate(["lnk/x.csv", "link.csv", "out.csv"]):
        case.manifest["artifacts"].append(
            {"id": f"sl{i}", "path": rel, "sha256": "a" * 64, "role": "other", "scope": {}}
        )
    code, report, _ = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0
    by_id = {a["id"]: a for a in report["artifacts"]}
    for i in range(3):
        assert by_id[f"sl{i}"]["reasons"] == ["symlink_rejected"]


def test_missing_and_fifo_artifacts_no_hang(tmp_path):
    case = fb.standard_case(tmp_path / "c")
    os.mkfifo(case.root / "pipe.bin")
    for aid, rel in (("gone", "gone.csv"), ("pipe", "pipe.bin")):
        case.manifest["artifacts"].append(
            {"id": aid, "path": rel, "sha256": "a" * 64, "role": "other", "scope": {}}
        )
    code, report, _ = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0
    by_id = {a["id"]: a for a in report["artifacts"]}
    assert by_id["gone"]["reasons"] == ["unreadable"]
    assert by_id["pipe"]["reasons"] == ["not_regular_file"]


def test_hash_mismatch_and_malformed_hashes(tmp_path):
    case = fb.standard_case(tmp_path / "c")
    case.manifest["artifacts"][0]["sha256"] = "b" * 64
    case.manifest["artifacts"][1]["sha256"] = case.manifest["artifacts"][1]["sha256"].upper()
    code, report, _ = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0
    assert report["artifacts"][0]["reasons"] == ["sha256_mismatch"]
    assert "manifest_invalid" in fb.blocker_codes(report)
    case.manifest["artifacts"][1]["sha256"] = "a" * 63
    code, report, _ = fb.run_cli(case.write(), tmp_path / "out2")
    assert "manifest_invalid" in fb.blocker_codes(report)


def test_artifact_over_16_mib_too_large(tmp_path):
    case = fb.standard_case(tmp_path / "c")
    case.add_file("huge", "other", "huge.bin", b"a" * (aio.MAX_ARTIFACT_BYTES + 1))
    code, report, _ = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0
    assert next(a for a in report["artifacts"] if a["id"] == "huge")["reasons"] == ["too_large"]


def test_file_growing_after_fstat_is_too_large(tmp_path, monkeypatch):
    path = tmp_path / "grow.bin"
    path.write_bytes(b"abc")
    monkeypatch.setattr(aio, "_read_fd", lambda fd, limit: b"x" * limit)
    reason, _ = aio.read_regular_fd(str(path), 10, follow_symlinks=False)
    assert reason == "too_large"


def test_total_budget_cap(tmp_path):
    budget = aio.ReadBudget(total=5)
    (tmp_path / "a.bin").write_bytes(b"123456")
    reason, _ = aio.safe_read(str(tmp_path), "a.bin", budget)
    assert reason == "too_large"


def test_upstream_garbage_is_quarantined_and_never_crashes(tmp_path):
    case = fb.standard_case(tmp_path / "c")
    junk = [
        b"\xff\xfe",
        b'{"decision": NaN}',
        b"decision: DEPLOY\n",
        b"[" * 5000,
        b"{" + b"9" * 5000,
    ]
    for i, body in enumerate(junk):
        case.add_file(f"up{i}", "upstream_report", f"up{i}.json", body)
        case.manifest["upstream_evidence"].append(
            {
                "artifact_id": f"up{i}",
                "kind": "backtest_expert_assessment",
                "expected": {},
                "accepted_gate_flags": [],
            }
        )
    code, report, _ = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0
    for i in range(len(junk)):
        art = next(a for a in report["artifacts"] if a["id"] == f"up{i}")
        assert art["status"] == "quarantined"
        assert art["reasons"][0] in ("parse_error", "schema_invalid", "unsupported_format")
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------


def _run_with_strategy_csv(tmp_path, data):
    case = fb.standard_case(tmp_path / "c")
    (case.root / "strategy.csv").write_bytes(data)
    for art in case.manifest["artifacts"]:
        if art["id"] == "art-strategy":
            art["sha256"] = fb.sha(data)
    return fb.run_cli(case.write(), tmp_path / "out")


@pytest.mark.parametrize(
    "data",
    [
        b"\xff\xfe\x00bad",
        b"date,nav,nav\n2024-01-02,1,1\n",
        b"date,nav,net_return\n2024-01-02,100,0.1\n",
        b"date\n2024-01-02\n",
        b"date,gross_return\n2024-01-02,0.01\n",
    ],
)
def test_bad_csv_structure_fails_series_probe(tmp_path, data):
    code, report, _ = _run_with_strategy_csv(tmp_path, data)
    assert code == 0
    sv = next(s for s in report["series_validation"] if s.get("series") == "strategy")
    assert any(p["status"] == "FAIL" for p in sv["probes"])
    assert report["achieved_mode"] == "quick_review"
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"


@pytest.mark.parametrize("bad", ["nan", "inf", "1e309", "1_000", " 1 ", "", "0", "-5"])
def test_bad_csv_value_fails_finite(tmp_path, bad):
    data = f"date,nav\n2024-01-02,100\n2024-01-03,{bad}\n".encode()
    code, report, _ = _run_with_strategy_csv(tmp_path, data)
    sv = next(s for s in report["series_validation"] if s.get("series") == "strategy")
    assert next(p for p in sv["probes"] if p["id"] == "finite")["status"] == "FAIL"


@pytest.mark.parametrize("bad", ["20240102", "2024-1-2", "2024-02-30"])
def test_bad_csv_dates_fail(tmp_path, bad):
    data = f"date,nav\n{bad},100\n2024-01-03,101\n".encode()
    _code, report, _ = _run_with_strategy_csv(tmp_path, data)
    sv = next(s for s in report["series_validation"] if s.get("series") == "strategy")
    assert next(p for p in sv["probes"] if p["id"] == "date_format")["status"] == "FAIL"


def test_unsorted_and_duplicate_dates_fail(tmp_path):
    data = b"date,nav\n2024-01-03,100\n2024-01-02,101\n2024-01-02,101\n"
    _code, report, _ = _run_with_strategy_csv(tmp_path, data)
    sv = next(s for s in report["series_validation"] if s.get("series") == "strategy")
    status = {p["id"]: p["status"] for p in sv["probes"]}
    assert status["order"] == "FAIL" and status["duplicates"] == "FAIL"


def test_csv_row_cap(tmp_path):
    rows = "\n".join(f"2024-01-02,{i + 1}" for i in range(aio.MAX_CSV_ROWS + 1))
    data = ("date,nav\n" + rows + "\n").encode()
    parsed = sres.parse_series_csv(data)
    assert parsed.structure_error[0] == "too_large"
    code, report, _ = _run_with_strategy_csv(tmp_path, data)
    assert code == 0
    art = next(a for a in report["artifacts"] if a["id"] == "art-strategy")
    assert art["status"] == "quarantined" and art["reasons"] == ["too_large"]


def test_misaligned_control_fails_pair_only(tmp_path):
    case = fb.standard_case(tmp_path / "c")
    all_dates = fb.weekdays()
    hole = all_dates[100]
    dates = [d for d in all_dates if d != hole]
    case.add_series("ctl", "control", dates, fb.nav_path(dates, 3))
    case.manifest["calendar"]["explained_gaps"] = [
        {"date": hole.isoformat(), "reason": "vendor outage"}
    ]
    code, report, _ = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0
    assert report["achieved_mode"] == "standard_audit"
    pair = next(s for s in report["series_validation"] if s.get("pair") == ["strategy", "ctl"])
    assert pair["probes"][0]["status"] == "FAIL"
    assert pair["probes"][0]["observed"] == [hole.isoformat()]
    strategy = next(s for s in report["series_validation"] if s.get("series") == "strategy")
    assert all(p["status"] != "FAIL" for p in strategy["probes"])


def test_output_dir_not_writable_exit_1_no_partial_files(tmp_path):
    case = fb.standard_case(tmp_path / "c")
    out = tmp_path / "locked"
    out.mkdir()
    out.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        code, report, _ = fb.run_cli(case.write(), out)
    finally:
        out.chmod(stat.S_IRWXU)
    assert code == 1 and report is None
    assert list(out.iterdir()) == []


def test_strict_loader_direct():
    for text in ("NaN", "[1e309]", '{"a":1,"a":2}', "9" * 5000, "[" * 100000):
        with pytest.raises(aio.JsonRejected):
            aio.strict_loads(text)
    assert aio.strict_loads('{"a": [1, 2.5, true]}') == {"a": [1, 2.5, True]}
    assert json.dumps(aio.strict_loads("[1]")) == "[1]"
