"""--observations-dir through the real CLI, client and calculators; no provider calls (#1257)."""

import hashlib
import json
from collections import Counter

import canslim_observations
import pytest
import screen_canslim
from test_canslim_evaluation_coverage import (
    SYMBOLS,
    _bars,
    _history_days,
    _Resp,
    _run,
    _valid_answer,
)


@pytest.fixture(autouse=True)
def no_live_finviz(monkeypatch):
    from calculators import institutional_calculator

    monkeypatch.setattr(institutional_calculator, "FINVIZ_AVAILABLE", False)


def _observe(monkeypatch, tmp_path, answer, *extra, directory=None):
    """Return the report, every requested URL and the sidecar (None without the flag)."""
    calls = []

    def recorded(url, blob):
        calls.append(blob)
        return answer(url, blob)

    tmp_path.mkdir(exist_ok=True)
    out = tmp_path / "private"
    flag = () if directory is False else ("--observations-dir", str(directory or out))
    report, _, _ = _run(monkeypatch, tmp_path, recorded, (*extra, *flag))
    files = list(out.glob("*")) if out.is_dir() else []
    assert len(files) == (1 if flag and directory is None else 0)
    return report, calls, _read(files[0], report["evaluation_coverage"]) if files else None


def _read(path, coverage=None):
    sidecar = json.loads(path.read_text(encoding="utf-8"))
    rows = sidecar["rows"]
    assert path.name == f"canslim_observations_{sidecar['run_id']}.json"
    assert sidecar["schema_version"] == "canslim-observations/v1"
    assert sidecar["provider_published_at"] is None
    assert sidecar["retrieved_at"] == sidecar["data_provenance"]["retrieved_at"]
    assert sidecar["retrieved_at"] <= sidecar["observed_at"] <= sidecar["available_at"]
    digest = json.dumps([sidecar["config"], rows], sort_keys=True).encode()
    assert sidecar["content_sha256"] == hashlib.sha256(digest).hexdigest()
    # One row per symbol, and the screened ones add up to evaluation_coverage.
    assert [r["symbol"] for r in rows] == sorted({r["symbol"] for r in rows})
    screened = [r for r in rows if r["status"] != "not_screened"]
    block = sidecar["evaluation_coverage"]
    assert coverage is None or block == coverage
    assert len(screened) == block["universe_size"] == len(rows) - sidecar["not_screened"]
    assert sum(r["evaluated"] for r in rows) == block["evaluated"]
    reasons = Counter(r["reason"] for r in screened if not r["evaluated"])
    assert reasons == block["not_evaluated_reasons"]
    for row in rows:
        # A missing score always says why, and only a full evaluation has a composite.
        missing = {c for c, score in row["component_scores"].items() if score is None}
        if row["rank"] is not None:
            assert missing == set(row["component_reasons"])
        assert (row["composite_score"] is not None) == row["evaluated"]
        assert (row["passes_all_thresholds"] is not None) == row["evaluated"]
    return sidecar


def _mixed_answer(url, blob):
    """S000 lacks revenue, S001 is plan-gated, S002 has falling earnings, S003 no 90-day bars."""
    if "S001" in blob:
        return _Resp(status=402, text="Restricted")
    if "S003" in blob and "historical" in url and _history_days(url, blob) == 90:
        return _Resp([])
    response = _valid_answer(url, blob)
    if "S000" in blob and "income-statement" in url and '"annual"' in blob:
        response.payload[2].pop("revenue")
    if "S002" in blob and "income-statement" in url and '"quarter"' in blob:
        for row in response.payload[:4]:
            row["eps"] = 1
    return response


def test_display_limit_changes_neither_rows_nor_requests(monkeypatch, tmp_path):
    one, calls, first = _observe(monkeypatch, tmp_path / "a", _mixed_answer, "--top", "1")
    five, more, second = _observe(monkeypatch, tmp_path / "b", _mixed_answer, "--top", "5")
    plain, baseline, none = _observe(
        monkeypatch, tmp_path / "c", _mixed_answer, "--top", "1", directory=False
    )
    assert none is None
    assert calls == more == baseline
    assert one["results"] == plain["results"] and set(one) == set(plain)
    assert one["evaluation_coverage"] == plain["evaluation_coverage"]
    assert (len(one["results"]), len(five["results"])) == (1, 5)
    assert first["rows"] == second["rows"]
    assert first["content_sha256"] == second["content_sha256"]
    assert first["run_id"] != second["run_id"]
    assert (first["display_limit"], second["display_limit"]) == (1, 5)
    # rank and display_limit together tell which names each report shows.
    for report, sidecar in ((one, first), (five, second)):
        shown = {
            r["symbol"]
            for r in sidecar["rows"]
            if r["rank"] and r["rank"] <= len(report["results"])
        }
        assert shown == {r["symbol"] for r in report["results"]}


def test_each_row_keeps_what_was_measured_and_why_the_rest_was_not(monkeypatch, tmp_path):
    report, _, sidecar = _observe(monkeypatch, tmp_path, _mixed_answer, "--top", "20")
    rows = {r["symbol"]: r for r in sidecar["rows"]}
    shown = {r["symbol"]: r for r in report["results"]}
    newest = _bars()[0]["date"]

    no_revenue = rows["S000"]
    assert (no_revenue["status"], no_revenue["reason"]) == ("ranked_with_fallback", "missing_data")
    assert no_revenue["component_reasons"] == {"A": "missing_data"}
    assert no_revenue["composite_score"] is None and no_revenue["failed_components"] is None
    assert no_revenue["ranking_score"] == shown["S000"]["composite_score"]
    assert no_revenue["component_scores"]["C"] == shown["S000"]["c_component"]["score"]

    gated = rows["S001"]
    assert (gated["status"], gated["reason"]) == ("unavailable", "plan_gated")
    assert gated["session"] is gated["rank"] is gated["ranking_score"] is None
    assert set(gated["component_scores"].values()) == {None}

    weak, strong = rows["S002"], rows["S004"]
    assert (weak["status"], weak["reason"]) == ("ranked", "below_thresholds")
    assert "C" in weak["failed_components"] and weak["passes_all_thresholds"] is False
    assert weak["composite_score"] == weak["ranking_score"] == shown["S002"]["composite_score"]
    assert weak["rank"] > strong["rank"]
    check = shown["S004"]["threshold_check"]
    assert strong["passes_all_thresholds"] is check["passes_all"]
    assert strong["failed_components"] == check["failed_components"]
    assert strong["component_scores"] == {
        c: shown["S004"][f"{c.lower()}_component"]["score"] for c in "CANSLIM"
    }

    # Without the 90-day bars the session comes from the 365-day ones.
    assert rows["S003"]["component_reasons"].keys() >= {"S"}
    assert rows["S003"]["session"] == strong["session"] == newest


def test_ties_keep_the_report_order(monkeypatch, tmp_path):
    names = ["S007", "S002", "S005"]
    report, _, sidecar = _observe(monkeypatch, tmp_path, _valid_answer, "--universe", *names)
    rows = {r["symbol"]: r for r in sidecar["rows"]}
    assert len({r["ranking_score"] for r in rows.values()}) == 1
    assert [r["symbol"] for r in report["results"]] == names
    assert [rows[n]["rank"] for n in names] == [1, 2, 3]


def test_disabled_rs_is_not_a_measured_fifty(monkeypatch, tmp_path):
    _, _, sidecar = _observe(monkeypatch, tmp_path, _valid_answer, "--disable-rs")
    assert sidecar["config"]["rs_disabled"] is True
    for row in sidecar["rows"]:
        assert row["evaluated"] and row["component_scores"]["L"] is None
        assert row["component_reasons"] == {"L": "disabled"}
        assert row["session"] == _bars()[0]["date"]  # only the 90-day bars were fetched


def test_symbols_past_max_candidates_are_counted_apart(monkeypatch, tmp_path):
    names = ["S003", "S001", "S001", "S002", "S001", "S004"]
    report, calls, sidecar = _observe(
        monkeypatch, tmp_path, _valid_answer, "--universe", *names, "--max-candidates", "3"
    )
    assert report["evaluation_coverage"]["universe_size"] == 2
    assert sidecar["not_screened"] == 2
    states = {r["symbol"]: (r["status"], r["reason"]) for r in sidecar["rows"]}
    assert states.keys() == {"S001", "S002", "S003", "S004"}
    assert states["S002"] == states["S004"] == ("not_screened", "max_candidates")
    assert not any("S004" in call for call in calls)
    # A repeated symbol is ranked twice in the report and keeps its first place here.
    assert [r["symbol"] for r in report["results"]] == ["S003", "S001", "S001"]
    assert {r["symbol"]: r["rank"] for r in sidecar["rows"] if r["rank"]} == {"S003": 1, "S001": 2}


def test_no_candidate_still_leaves_the_evidence(monkeypatch, tmp_path):
    report, _, sidecar = _observe(
        monkeypatch, tmp_path, lambda *_: _Resp(status=402, text="Restricted")
    )
    assert report["results"] == []
    assert {r["status"] for r in sidecar["rows"]} == {"unavailable"}
    assert len(sidecar["rows"]) == len(SYMBOLS)


def test_missing_rs_bars_stop_the_reports_but_not_the_sidecar(monkeypatch, tmp_path, capsys):
    def answer(url, blob):
        response = _valid_answer(url, blob)
        if "historical" in url and _history_days(url, blob) == 365:
            bars = response.payload
            (bars if isinstance(bars, list) else bars["historical"])[0]["close"] = None
        return response

    out = tmp_path / "private"
    with pytest.raises(ValueError):  # _run() finds no report to unpack
        _run(monkeypatch, tmp_path, answer, ("--observations-dir", str(out)))
    assert "ZERO_RESULT_REASON=incomplete_evaluation" in capsys.readouterr().err
    assert not list(tmp_path.glob("canslim_screener_*"))
    (path,) = out.glob("*")
    rows = _read(path)["rows"]
    assert {(r["status"], r["reason"]) for r in rows} == {("unavailable", "invalid_data")}
    assert {r["session"] for r in rows} == {_bars()[0]["date"]}


@pytest.mark.parametrize("failure", ["occupied", "nan"])
def test_a_failed_export_costs_only_a_warning(monkeypatch, tmp_path, capsys, failure):
    target = tmp_path / "taken"
    if failure == "occupied":
        target.write_text("keep")
    else:
        monkeypatch.setattr(
            canslim_observations, "build_rows", lambda *_: [{"status": "x", "s": float("nan")}]
        )
    report, _, _ = _observe(monkeypatch, tmp_path, _valid_answer, directory=target)
    assert len(report["results"]) == len(SYMBOLS)
    assert list(tmp_path.glob("canslim_screener_*.md"))
    assert "Warning: could not write observations" in capsys.readouterr().err
    if failure == "occupied":
        assert target.read_text() == "keep"
    else:
        assert not list(target.glob("*")) if target.exists() else True


def test_no_temporary_file_is_left_when_the_rename_fails(monkeypatch, tmp_path):
    def refuse(*_):
        raise OSError("no")

    monkeypatch.setattr(canslim_observations.os, "replace", refuse)
    target = tmp_path / "private"
    _observe(monkeypatch, tmp_path, _valid_answer, directory=target)
    assert target.is_dir() and not list(target.iterdir())


def test_session_is_never_guessed():
    sessions = {}
    undated = ({"close": 1}, {"date": None}, {"date": "soon"})
    for history in (None, {}, {"historical": []}, [1], *({"historical": [bar]} for bar in undated)):
        screen_canslim._note_session(sessions, "A", history)
    assert sessions == {}
    screen_canslim._note_session(None, "A", {"historical": [{"date": "2026-12-21"}]})


@pytest.mark.parametrize("dates", [("2026-12-21", "2026-12-22"), ("2026-12-22", "2026-12-21")])
def test_session_is_the_latest_date_in_either_order(dates):
    sessions = {}
    for day in (*dates, "soon"):
        screen_canslim._note_session(sessions, "A", {"historical": [{"date": day}]})
    assert sessions == {"A": "2026-12-22"}


@pytest.mark.parametrize("stale_days", [90, 365])
def test_session_is_the_newest_bar_of_both_requests(monkeypatch, tmp_path, stale_days):
    def answer(url, blob):
        response = _valid_answer(url, blob)
        if "S004" in blob and "historical" in url and _history_days(url, blob) == stale_days:
            bars = response.payload
            del (bars if isinstance(bars, list) else bars["historical"])[0]
        return response

    _, _, sidecar = _observe(monkeypatch, tmp_path, answer)
    assert {r["session"] for r in sidecar["rows"]} == {_bars()[0]["date"]}
