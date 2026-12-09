"""#969: ZERO_RESULT_REASON lines for pipeline runs that select no candidate.

The no-candidate and incomplete codes reuse the run summary's existing fail-closed status
(and its exit code); the universe codes label the existing "failed" exit 1.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import fmp_client  # noqa: E402
import run_pipeline  # noqa: E402
from pipeline_common import PipelineResult  # noqa: E402


class _Session:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self.payload = [] if payload is None else payload

    def get(self, url, params=None, timeout=None):
        return SimpleNamespace(status_code=self.status_code, text="body", json=lambda: self.payload)

    def close(self):
        pass


def _row(**extra):
    return {"symbol": "AAA", "companyName": "Alpha", "price": 10.0, "marketCap": 2e9, **extra}


def _run(monkeypatch, tmp_path, capsys, *, session=None, result=None):
    """Run main() with a fake provider session, or with execute_pipeline replaced."""

    def factory(**kwargs):
        client = fmp_client.FMPClient(rate_limit_delay=0.0, **kwargs)
        if session is not None:
            client.session = session
        return client

    monkeypatch.setattr(run_pipeline, "FMPClient", factory)
    if result is not None:
        monkeypatch.setattr(run_pipeline, "execute_pipeline", lambda *a, **k: result)
    code = run_pipeline.main(
        [
            "--api-key",
            "test-key",  # pragma: allowlist secret
            "--output-dir",
            str(tmp_path / "out"),
            "--cache-path",
            str(tmp_path / "cache.sqlite3"),
            "--analysis-as-of",
            "2026-05-04T21:00:00Z",
        ]
    )
    captured = capsys.readouterr()
    lines = [ln for ln in captured.err.splitlines() if ln.startswith("ZERO_RESULT")]
    return code, lines, captured.out


@pytest.mark.parametrize(
    ("session", "reason"),
    [
        (_Session(403), "universe_fetch_failed"),
        (_Session(402), "universe_fetch_failed"),
        (_Session(200, {"unexpected": "shape"}), "universe_fetch_failed"),
        (_Session(200, []), "universe_empty"),
        (
            _Session(200, [{"symbol": "AAA", "marketCap": 2e9}]),
            "universe_missing_required_field:price",
        ),
        (
            _Session(200, [{"symbol": "AAA", "price": 10.0}]),
            "universe_missing_required_field:marketCap",
        ),
    ],
)
def test_empty_universe_codes_exit_1(monkeypatch, tmp_path, capsys, session, reason):
    code, lines, out = _run(monkeypatch, tmp_path, capsys, session=session)
    assert code == 1
    assert lines == [f"ZERO_RESULT_REASON={reason}"]
    assert json.loads(out)["status"] == "failed"


def test_non_screener_failure_is_not_a_universe_fetch_failure():
    client = SimpleNamespace(failures=[{"endpoint": "https://x/stable/quote", "reason": "http"}])
    assert run_pipeline.explain_empty_universe(client) == "universe_empty"


@pytest.mark.parametrize(
    ("status", "exit_code", "reason"),
    [
        ("no_candidates_in_scoped_pool", 0, "no_candidates_in_scoped_pool"),
        ("needs_enrichment", 2, "incomplete_evaluation"),
    ],
)
def test_empty_selection_reuses_the_summary_verdict_and_exit_code(
    monkeypatch, tmp_path, capsys, status, exit_code, reason
):
    summary = {"status": status, "selected_symbols": []}
    code, lines, _ = _run(
        monkeypatch, tmp_path, capsys, result=PipelineResult(summary=summary, exit_code=exit_code)
    )
    assert code == exit_code
    assert lines == [f"ZERO_RESULT_REASON={reason}"]


@pytest.mark.parametrize(
    ("status", "exit_code"),
    [("ready_for_underwriting", 0), ("needs_enrichment", 2)],
)
def test_selected_candidates_emit_no_code(monkeypatch, tmp_path, capsys, status, exit_code):
    summary = {"status": status, "selected_symbols": ["AAA"]}
    code, lines, _ = _run(
        monkeypatch, tmp_path, capsys, result=PipelineResult(summary=summary, exit_code=exit_code)
    )
    assert code == exit_code
    assert lines == []


def test_marketwide_snapshot_verdicts_map_like_the_scoped_ones():
    quiet = {"status": "no_candidates_in_marketwide_snapshot", "selected_symbols": []}
    assert run_pipeline.zero_result_reason(quiet) == "no_candidates_in_marketwide_snapshot"
    assert run_pipeline._ZERO_RESULT_REASONS["no_candidates_in_marketwide_snapshot"] == 0
    other = {"status": "partial_collection", "selected_symbols": []}
    assert run_pipeline.zero_result_reason(other) is None


def test_unknown_reason_falls_back_to_exit_1(capsys):
    assert run_pipeline._emit_zero_result("something_new") == 1
    assert capsys.readouterr().err.strip() == "ZERO_RESULT_REASON=something_new"


def test_rows_each_missing_one_field_never_report_universe_empty(monkeypatch, tmp_path, capsys):
    rows = [
        {"symbol": "AAA", "price": 10.0},
        {"symbol": "BBB", "marketCap": 2e9},
        {"symbol": "CCC", "marketCap": 3e9},
    ]
    code, lines, _ = _run(monkeypatch, tmp_path, capsys, session=_Session(200, rows))
    assert code == 1
    assert lines == ["ZERO_RESULT_REASON=universe_missing_required_field:price"]
