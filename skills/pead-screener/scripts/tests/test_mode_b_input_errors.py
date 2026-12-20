"""Local Mode B input errors are controlled without exposing input contents."""

import builtins
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
from urllib.parse import quote

import pytest
import screen_pead as mod

MARKER = "fixture-key?/:@+=%&private"
ENCODED = quote(MARKER, safe="")
GOOD = {
    "symbol": "AAA",
    "earnings_date": "2026-09-03",
    "earnings_timing": "amc",
    "gap_pct": 5.0,
    "grade": "A",
}
SCRIPT = Path(mod.__file__).resolve()


def _write(tmp_path, payload):
    path = tmp_path / "candidates.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _read(path, grade="B"):
    return mod._get_candidates_mode_b(SimpleNamespace(candidates_json=str(path), min_grade=grade))


def _safe(output):
    assert "Traceback" not in output
    assert MARKER not in output
    assert ENCODED not in output


@pytest.mark.parametrize(
    "raw",
    [
        b"{",
        b'{"schema_version":"1.0",',
        b"\xff",
        b"[]",
        b"null",
        b'"text"',
        b"5",
        b"true",
        b'{"schema_version":"2.0","results":[]}',
        b'{"schema_version":"1.0"}',
        b'{"schema_version":"1.0","results":null}',
        b'{"schema_version":"1.0","results":{}}',
        b'{"schema_version":"1.0","results":[]}',
        b'{"schema_version":"1.0","results":[{}]}',
    ],
)
def test_real_cli_invalid_input_fails_without_traceback_or_reports(tmp_path, raw):
    path = tmp_path / "bad.json"
    path.write_bytes(raw)
    output = tmp_path / "reports"
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    run = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--api-key",
            "fixture-only",
            "--max-api-calls",
            "0",
            "--candidates-json",
            str(path),
            "--output-dir",
            str(output),
        ],
        capture_output=True,
        text=True,
        env=env,
        timeout=20,
    )
    assert run.returncode == 1
    assert "ERROR:" in run.stderr
    _safe(run.stdout + run.stderr)
    assert not output.exists()


@pytest.mark.parametrize("kind", ["missing", "directory"])
def test_filesystem_path_errors_have_same_failure_contract(tmp_path, kind, capsys):
    path = tmp_path / kind
    if kind == "directory":
        path.mkdir()
    with pytest.raises(SystemExit) as exc:
        _read(path)
    assert exc.value.code == 1
    output = capsys.readouterr()
    assert "ERROR:" in output.err
    _safe(output.out + output.err)


@pytest.mark.parametrize("error", [PermissionError, FileNotFoundError, OSError])
def test_read_errors_are_safe_and_do_not_fetch_provider(tmp_path, monkeypatch, capsys, error):
    path = _write(tmp_path, {"schema_version": "1.0", "results": [GOOD]})
    real_open = builtins.open

    def fail_read(filename, *args, **kwargs):
        if str(filename) == str(path):
            raise error(MARKER + " " + ENCODED)
        return real_open(filename, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", fail_read)
    client = MagicMock()
    monkeypatch.setattr(mod, "FMPClient", MagicMock(return_value=client))
    output = tmp_path / "reports"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "screen_pead.py",
            "--api-key",
            MARKER,
            "--candidates-json",
            str(path),
            "--output-dir",
            str(output),
        ],
    )
    with pytest.raises(SystemExit) as exc:
        mod.main()
    assert exc.value.code == 1 and client.method_calls == []
    captured = capsys.readouterr()
    assert "ERROR:" in captured.err
    _safe(captured.out + captured.err)
    assert not output.exists()


def test_decoder_value_error_is_controlled_without_its_message(tmp_path, monkeypatch, capsys):
    path = _write(tmp_path, {})
    monkeypatch.setattr(mod.json, "load", MagicMock(side_effect=ValueError(MARKER)))
    with pytest.raises(SystemExit) as exc:
        _read(path)
    assert exc.value.code == 1
    output = capsys.readouterr()
    assert "ERROR:" in output.err
    _safe(output.out + output.err)


def test_json_syntax_error_has_only_safe_line_column(tmp_path, monkeypatch, capsys):
    path = _write(tmp_path, {})
    error = json.JSONDecodeError(MARKER, ENCODED + "\n{}", len(ENCODED) + 2)
    monkeypatch.setattr(mod.json, "load", MagicMock(side_effect=error))
    with pytest.raises(SystemExit):
        _read(path)
    captured = capsys.readouterr()
    assert "line 2" in captured.err and "column 2" in captured.err
    _safe(captured.out + captured.err)


@pytest.mark.skipif(not hasattr(sys, "get_int_max_str_digits"), reason="decoder limit unavailable")
def test_real_cli_numeric_decode_limit_is_controlled(tmp_path):
    path = tmp_path / "large.json"
    path.write_text('{"schema_version":"1.0","results":[' + "9" * 1000 + "]}", encoding="utf-8")
    env = dict(os.environ, PYTHONINTMAXSTRDIGITS="640", PYTHONDONTWRITEBYTECODE="1")
    run = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--api-key",
            "fixture-only",
            "--max-api-calls",
            "0",
            "--candidates-json",
            str(path),
            "--output-dir",
            str(tmp_path / "reports"),
        ],
        capture_output=True,
        text=True,
        env=env,
        timeout=20,
    )
    assert run.returncode == 1 and "ERROR:" in run.stderr
    _safe(run.stdout + run.stderr)
    assert not (tmp_path / "reports").exists()


def test_real_cli_deep_json_decode_limit_is_controlled(tmp_path):
    path = tmp_path / "deep.json"
    path.write_text("[" * 1500 + "0" + "]" * 1500, encoding="utf-8")
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    run = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--api-key",
            "fixture-only",
            "--max-api-calls",
            "0",
            "--candidates-json",
            str(path),
            "--output-dir",
            str(tmp_path / "reports"),
        ],
        capture_output=True,
        text=True,
        env=env,
        timeout=20,
    )
    assert run.returncode == 1 and "ERROR:" in run.stderr
    _safe(run.stdout + run.stderr)
    assert not (tmp_path / "reports").exists()


@pytest.mark.parametrize("root", [[], None, "text", 1, True])
def test_validator_root_shape_is_explicit_value_error(root):
    with pytest.raises(ValueError):
        mod.validate_input_json(root)


@pytest.mark.parametrize("invalid", [None, 1, True, [], "bad-record"])
def test_non_object_record_is_skipped_and_order_is_preserved(invalid, caplog):
    last = {**GOOD, "symbol": "BBB"}
    records = [GOOD, invalid, last]
    assert mod.validate_input_json({"schema_version": "1.0", "results": records}) == [GOOD, last]
    assert "Skipping record 1" in caplog.text


@pytest.mark.parametrize("field", ["earnings_timing", "grade"])
@pytest.mark.parametrize("value", [[], {}])
def test_unhashable_enum_is_skipped(field, value, caplog):
    invalid = {**GOOD, field: value}
    assert mod.validate_input_json({"schema_version": "1.0", "results": [invalid, GOOD]}) == [GOOD]
    assert field in caplog.text


@pytest.mark.parametrize("marker", [MARKER, ENCODED])
@pytest.mark.parametrize("case", ["schema", "keys", "symbol", "timing", "grade"])
def test_cli_does_not_echo_invalid_payload_values(tmp_path, capsys, caplog, marker, case):
    payload = {"schema_version": "1.0", "results": [dict(GOOD)]}
    if case == "schema":
        payload["schema_version"] = {marker: marker}
    elif case == "keys":
        payload["results"] = [{marker: marker}]
    elif case == "symbol":
        payload["results"][0].update(symbol=[marker])
    elif case == "timing":
        payload["results"][0].update(earnings_timing=marker)
    else:
        payload["results"][0].update(grade=marker)
    with pytest.raises(SystemExit) as exc:
        _read(_write(tmp_path, payload))
    assert exc.value.code == 1
    captured = capsys.readouterr()
    assert "ERROR:" in captured.err
    _safe(captured.out + captured.err + caplog.text)


def test_valid_and_partial_records_keep_values_and_grade_filter(tmp_path):
    later = {**GOOD, "symbol": "BBB", "grade": "B"}
    lower = {**GOOD, "symbol": "CCC", "grade": "D"}
    path = _write(tmp_path, {"schema_version": "1.0", "results": [GOOD, {}, later, lower]})
    result, reason = _read(path)
    assert reason is None and [r["symbol"] for r in result] == ["AAA", "BBB"]


def test_grade_filtered_empty_remains_quiet_and_does_not_fetch(tmp_path, monkeypatch, capsys):
    path = _write(tmp_path, {"schema_version": "1.0", "results": [{**GOOD, "grade": "D"}]})
    client = MagicMock()
    monkeypatch.setattr(mod, "FMPClient", MagicMock(return_value=client))
    output = tmp_path / "reports"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "screen_pead.py",
            "--api-key",
            "fixture-only",
            "--candidates-json",
            str(path),
            "--min-grade",
            "A",
            "--output-dir",
            str(output),
        ],
    )
    with pytest.raises(SystemExit) as exc:
        mod.main()
    assert exc.value.code == 0 and client.method_calls == []
    assert "ZERO_RESULT_REASON=no_input_candidates" in capsys.readouterr().err
    assert not output.exists()


@pytest.mark.parametrize("gap", [True, False, float("nan"), float("inf"), -float("inf"), "5", None])
def test_invalid_gap_pct_is_rejected(gap, caplog):
    record = {**GOOD, "gap_pct": gap}
    assert mod.validate_input_json({"schema_version": "1.0", "results": [record, GOOD]}) == [GOOD]
    assert "gap_pct must be a finite number" in caplog.text


@pytest.mark.parametrize(
    "earnings_date",
    [
        "2026-02-30",
        "2026-99-99",
        "2026-9-3",
        "20260903",
        "2026-W01-1",
        "2026-01-01T00:00",
        20260101,
    ],
)
def test_invalid_earnings_date_is_rejected(earnings_date, caplog):
    record = {**GOOD, "earnings_date": earnings_date}
    assert mod.validate_input_json({"schema_version": "1.0", "results": [record, GOOD]}) == [GOOD]
    assert "earnings_date" in caplog.text


def test_valid_extra_fields_are_kept():
    record = {**GOOD, "extra": {"kept": True}}
    assert mod.validate_input_json({"schema_version": "1.0", "results": [record]})[0] is record


@pytest.mark.parametrize("error", [AttributeError, TypeError, RuntimeError, RecursionError])
def test_unexpected_programmer_error_is_not_hidden(tmp_path, monkeypatch, error):
    path = _write(tmp_path, {"schema_version": "1.0", "results": [GOOD]})
    monkeypatch.setattr(
        mod, "validate_input_json", MagicMock(side_effect=error("programmer-failure"))
    )
    with pytest.raises(error, match="programmer-failure"):
        _read(path)


@pytest.mark.parametrize("error", [AttributeError, TypeError, RuntimeError])
def test_unexpected_decoder_programmer_error_is_not_hidden(tmp_path, monkeypatch, error):
    path = _write(tmp_path, {})
    monkeypatch.setattr(mod.json, "load", MagicMock(side_effect=error("programmer-failure")))
    with pytest.raises(error, match="programmer-failure"):
        _read(path)
