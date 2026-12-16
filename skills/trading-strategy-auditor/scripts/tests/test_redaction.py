"""Output safety: field whitelist and redaction pass."""

import json

import auditor_redact as red
import fixture_builder as fb

SENTINEL_ROW = "987.654321"


def _run(tmp_path, mutate):
    case = fb.standard_case(tmp_path / "c")
    mutate(case)
    code, report, out = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0
    return report, out


def _all_text(out):
    return "\n".join(
        (out / n).read_text(encoding="utf-8") for n in ("audit.json", "audit.md", "audit.html")
    )


def test_api_key_in_claim_note_redacted(tmp_path):
    def mutate(case):
        case.manifest["claim"]["provenance"]["primary_metric"]["note"] = (
            "api_key=Zq7Lm2Xv9Rt4 chosen early"
        )

    report, out = _run(tmp_path, mutate)
    assert "Zq7Lm2Xv9Rt4" not in _all_text(out)
    assert report["redactions"] >= 1


def test_account_number_in_upstream_reason_redacted():
    clean, n = red.redact("blocked for account 123456789012 reason")
    assert "123456789012" not in clean and n == 1


def test_csv_rows_never_echoed(tmp_path):
    case = fb.standard_case(tmp_path / "c")
    dates = fb.weekdays()
    navs = fb.nav_path(dates, 5)
    text = fb.nav_csv(dates, navs).replace("date,nav", "date,nav,note").splitlines()
    text = [text[0]] + [line + f",{SENTINEL_ROW}" for line in text[1:]]
    case.add_file("art-extra", "series_csv", "extra.csv", "\n".join(text) + "\n")
    case.manifest["series"].append(
        {
            "id": "extra",
            "artifact_id": "art-extra",
            "role": "control",
            "value_column": "nav",
            "currency": "USD",
            "flow_treatment": "none",
            "basis": "net",
            "total_return": True,
        }
    )
    code, _report, out = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0
    assert SENTINEL_ROW not in _all_text(out)


def test_trial_params_never_echoed(tmp_path):
    case = fb.standard_case(tmp_path / "c")
    ledger = {"trials": [{"trial_id": "t1", "params": {"leak": "PARAM_SENTINEL_77"}}]}
    case.add_file("ledger", "trial_ledger", "ledger.json", json.dumps(ledger))
    case.manifest["trial_history"] = {"artifact_id": "ledger"}
    code, _report, out = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0
    assert "PARAM_SENTINEL_77" not in _all_text(out)


def test_account_number_in_path_run_id_ticket_redacted(tmp_path):
    case = fb.standard_case(tmp_path / "c")
    case.manifest["run_id"] = "run-12345678901"
    case.manifest["claim"]["ticket_id"] = "TKT-998877665"
    for art in case.manifest["artifacts"]:
        art["scope"] = {}
    code, report, out = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0
    text = _all_text(out)
    assert "12345678901" not in text
    assert "998877665" not in text
    assert report["run_id"].startswith("run-[REDACTED]~")


def test_digit_run_inside_token_redacted():
    clean, n = red.redact("abc12345678 and ACC-123456 and x")
    assert "12345678" not in clean and "123456" not in clean
    assert n == 2


def test_dates_not_redacted():
    clean, n = red.redact("period 2024-01-02 to 2024-12-31")
    assert clean == "period 2024-01-02 to 2024-12-31" and n == 0


def test_email_and_query_param_redacted():
    clean, n = red.redact("mail me@example.com or https://x.test/?apikey=SECRETVALUE&a=1")
    assert "me@example.com" not in clean and "SECRETVALUE" not in clean
    assert n >= 2


def test_long_strings_truncated():
    clean, n = red.redact("a" * 2500)
    assert len(clean) < 2100 and clean.endswith("[truncated]") and n == 1


def test_unverified_upstream_reasons_capped(tmp_path):
    case = fb.standard_case(tmp_path / "c")
    reasons = [f"reason {i} with account 123456789" for i in range(30)] + [5]
    body = json.dumps({"blocking_reasons": reasons, "verdict": {"reasons": ["extra"]}})
    case.add_file("up", "upstream_report", "up.json", body, declared_sha="0" * 64)
    case.manifest["upstream_evidence"] = [
        {
            "artifact_id": "up",
            "kind": "backtest_expert_assessment",
            "expected": {},
            "accepted_gate_flags": [],
        }
    ]
    code, report, out = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0
    art = next(a for a in report["artifacts"] if a["id"] == "up")
    echo = art["unverified_upstream_reasons"]
    assert art["status"] == "quarantined"
    assert len(echo["items"]) == 20 and echo["omitted"] == 11
    assert "from quarantined artifact, not trusted" in echo["label"]
    assert "123456789" not in _all_text(out)
