"""Security regression tests for trader-memory-core local state paths."""

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import thesis_review
import thesis_store as store
import yaml


def _make_thesis_data(**overrides):
    data = {
        "ticker": "AAPL",
        "thesis_type": "dividend_income",
        "thesis_statement": "Security path regression thesis",
        "origin": {"skill": "test", "output_file": "test.json"},
    }
    data.update(overrides)
    return data


def _symlink_or_skip(link: Path, target: Path, *, target_is_directory: bool = False) -> None:
    try:
        link.symlink_to(target, target_is_directory=target_is_directory)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation unavailable")


def _state_with_secret(tmp_path: Path):
    state = tmp_path / "state"
    state.mkdir()
    secret = tmp_path / "secret.yaml"
    secret.write_text("ticker: SECRET\n", encoding="utf-8")
    return state, secret


@pytest.mark.parametrize(
    "bad_id",
    [
        "../secret",
        "..\\secret",
        "sub/../secret",
        "sub/secret",
        ".",
        "..",
        "",
        None,
        "th_bad\x00id",
    ],
)
def test_get_rejects_path_traversal_ids(tmp_path, bad_id):
    state, secret = _state_with_secret(tmp_path)
    with pytest.raises(ValueError, match="Invalid thesis ID"):
        store.get(state, bad_id)
    assert secret.read_text(encoding="utf-8") == "ticker: SECRET\n"


def test_cli_rejects_traversal_without_leaking_secret(tmp_path):
    state, secret = _state_with_secret(tmp_path)
    result = subprocess.run(
        [sys.executable, str(store.__file__), "--state-dir", str(state), "get", "../secret"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr.startswith("ERROR:")
    assert "SECRET" not in result.stdout + result.stderr
    assert str(tmp_path) not in result.stderr
    assert secret.read_text(encoding="utf-8") == "ticker: SECRET\n"


def test_load_rejects_symlinked_thesis_file(tmp_path):
    state = tmp_path / "state"
    tid = store.register(state, _make_thesis_data())
    outside = tmp_path / "outside.yaml"
    outside.write_text("ticker: OUTSIDE\n", encoding="utf-8")
    thesis_file = state / f"{tid}.yaml"
    thesis_file.unlink()
    _symlink_or_skip(thesis_file, outside)
    with pytest.raises(ValueError, match="Invalid thesis ID"):
        store.get(state, tid)
    assert outside.read_text(encoding="utf-8") == "ticker: OUTSIDE\n"


def test_save_rejects_symlinked_thesis_target(tmp_path):
    state = tmp_path / "state"
    tid = store.register(state, _make_thesis_data())
    thesis = store.get(state, tid)
    outside = tmp_path / "outside.yaml"
    outside.write_text("untouched\n", encoding="utf-8")
    thesis_file = state / f"{tid}.yaml"
    thesis_file.unlink()
    _symlink_or_skip(thesis_file, outside)

    with pytest.raises(ValueError, match="Invalid thesis ID"):
        store._save_thesis(state, thesis)
    assert outside.read_text(encoding="utf-8") == "untouched\n"


def test_load_index_rejects_symlinked_index(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    outside = tmp_path / "outside-index.json"
    outside.write_text(json.dumps({"version": 1, "theses": {}}), encoding="utf-8")
    _symlink_or_skip(state / store.INDEX_FILE, outside)
    with pytest.raises(ValueError, match="Invalid thesis index path"):
        store._load_index(state)


def test_rebuild_index_skips_symlinked_thesis(tmp_path):
    state = tmp_path / "state"
    tid = store.register(state, _make_thesis_data())
    other = tmp_path / "other"
    other_tid = store.register(other, _make_thesis_data(ticker="MSFT"))
    _symlink_or_skip(state / f"{other_tid}.yaml", other / f"{other_tid}.yaml")

    index = store.rebuild_index(state)
    assert tid in index["theses"]
    assert other_tid not in index["theses"]


def test_fingerprint_fallback_skips_symlinked_thesis(tmp_path):
    state = tmp_path / "state"
    store.register(state, _make_thesis_data())
    other = tmp_path / "other"
    other_tid = store.register(other, _make_thesis_data(ticker="MSFT"))
    fingerprint = store.get(other, other_tid)["origin_fingerprint"]
    _symlink_or_skip(state / f"{other_tid}.yaml", other / f"{other_tid}.yaml")

    assert store._find_by_fingerprint(state, fingerprint) is None


def test_fingerprint_lookup_rejects_malicious_index_id(tmp_path):
    state = tmp_path / "state"
    tid = store.register(state, _make_thesis_data())
    fingerprint = store.get(state, tid)["origin_fingerprint"]
    (state / store.INDEX_FILE).write_text(
        json.dumps({"version": 1, "theses": {"../secret": {"origin_fingerprint": fingerprint}}}),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Invalid thesis ID"):
        store._find_by_fingerprint(state, fingerprint)
    with pytest.raises(ValueError, match="Invalid thesis ID"):
        store.register(state, _make_thesis_data())
    assert not (tmp_path / "secret.yaml").exists()


def test_fingerprint_lookup_skips_malicious_yaml_thesis_id(tmp_path):
    state = tmp_path / "state"
    tid = store.register(state, _make_thesis_data())
    thesis = store.get(state, tid)
    fingerprint = thesis["origin_fingerprint"]
    (state / f"{tid}.yaml").unlink()
    (state / store.INDEX_FILE).write_text(
        json.dumps({"version": 1, "theses": {}}), encoding="utf-8"
    )
    thesis["thesis_id"] = "../secret"
    bad_yaml = state / "th_bad_div_20260101_abcd.yaml"
    bad_yaml.write_text(yaml.safe_dump(thesis), encoding="utf-8")

    assert store._find_by_fingerprint(state, fingerprint) is None


def test_writer_rejects_symlinked_index_before_changes(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    outside = tmp_path / "outside-index.json"
    outside.write_text(json.dumps({"version": 1, "theses": {}}), encoding="utf-8")
    _symlink_or_skip(state / store.INDEX_FILE, outside)

    with pytest.raises(ValueError, match="Invalid thesis index path"):
        store.register(state, _make_thesis_data())
    assert outside.read_text(encoding="utf-8") == json.dumps({"version": 1, "theses": {}})


def test_validate_state_rejects_symlinked_lock(tmp_path):
    state = tmp_path / "state"
    store.register(state, _make_thesis_data())
    (state / ".lock").unlink()
    outside = tmp_path / "outside.lock"
    outside.write_text("ORIGINAL", encoding="utf-8")
    _symlink_or_skip(state / ".lock", outside)

    with pytest.raises(ValueError, match="symbolic link"):
        store.validate_state(state)
    assert outside.read_text(encoding="utf-8") == "ORIGINAL"


def test_malicious_index_ids_fail_closed_in_review_paths(tmp_path):
    state, secret = _state_with_secret(tmp_path)
    entry = {
        "ticker": "SECRET",
        "status": "CLOSED",
        "thesis_type": "dividend_income",
        "created_at": "2026-01-01",
        "updated_at": "2026-01-02",
        "next_review_date": None,
        "review_status": "OK",
        "origin_fingerprint": "deadbeef",
    }
    (state / store.INDEX_FILE).write_text(
        json.dumps({"version": 1, "theses": {"../secret": entry}}), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="Invalid thesis ID"):
        thesis_review.summary_stats(str(state))
    with pytest.raises(ValueError, match="Invalid thesis ID"):
        thesis_review.monthly_report(str(state), "2026-04")
    with pytest.raises(ValueError, match="Invalid thesis ID"):
        thesis_review.generate_postmortem("../secret", str(state))
    assert secret.read_text(encoding="utf-8") == "ticker: SECRET\n"


def test_validate_state_reports_symlinked_thesis_without_reading_it(tmp_path):
    state = tmp_path / "state"
    tid = store.register(state, _make_thesis_data())
    outside = tmp_path / "outside.yaml"
    outside.write_text(yaml.safe_dump(store.get(state, tid)), encoding="utf-8")
    thesis_file = state / f"{tid}.yaml"
    thesis_file.unlink()
    _symlink_or_skip(thesis_file, outside)

    report = store.validate_state(state)
    assert report["ok"] is False
    assert {"thesis_id": tid, "error": "failed to load"} in report["field_mismatches"]


def test_lock_symlink_is_rejected_without_touching_external_target(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    outside = tmp_path / "outside.lock"
    outside.write_text("ORIGINAL", encoding="utf-8")
    _symlink_or_skip(state / ".lock", outside)

    with pytest.raises(ValueError, match="symbolic link"):
        store.register(state, _make_thesis_data())
    assert outside.read_text(encoding="utf-8") == "ORIGINAL"


def test_dangling_lock_symlink_does_not_create_external_file(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    outside = tmp_path / "absent.lock"
    _symlink_or_skip(state / ".lock", outside)

    with pytest.raises(ValueError, match="symbolic link"):
        store.register(state, _make_thesis_data())
    assert not outside.exists()


def _closed_thesis(state: Path) -> str:
    tid = store.register(state, _make_thesis_data())
    store.transition(state, tid, "ENTRY_READY", "ready")
    store.open_position(state, tid, 100.0, "2026-03-01T10:00:00+00:00", shares=10)
    store.close(state, tid, "target_hit", 110.0, "2026-03-02T10:00:00+00:00")
    return tid


def test_postmortem_rejects_symlinked_output_before_state_update(tmp_path):
    state = tmp_path / "state"
    tid = _closed_thesis(state)
    before = store.get(state, tid)
    journal = tmp_path / "journal"
    journal.mkdir()
    outside = tmp_path / "outside.md"
    outside.write_text("ORIGINAL", encoding="utf-8")
    _symlink_or_skip(journal / f"pm_{tid}.md", outside)
    # Real closes make the outcome update visible; without them it only rewrites nulls.
    prices = SimpleNamespace(get_daily_closes=lambda *_args: [{"close": 95.0}, {"close": 112.0}])

    with pytest.raises(ValueError, match="symbolic link"):
        thesis_review.generate_postmortem(
            tid, str(state), price_adapter=prices, journal_dir=str(journal)
        )
    assert outside.read_text(encoding="utf-8") == "ORIGINAL"
    assert store.get(state, tid)["outcome"] == before["outcome"]


def test_monthly_report_rejects_symlinked_default_output(tmp_path):
    state = tmp_path / "state"
    _closed_thesis(state)
    journal = tmp_path / "journal"
    journal.mkdir()
    outside = tmp_path / "outside-monthly.md"
    outside.write_text("ORIGINAL", encoding="utf-8")
    _symlink_or_skip(journal / "monthly-review-2026-03.md", outside)

    with pytest.raises(ValueError, match="symbolic link"):
        thesis_review.monthly_report(str(state), "2026-03")
    assert outside.read_text(encoding="utf-8") == "ORIGINAL"


def test_monthly_report_rejects_symlinked_explicit_output(tmp_path):
    state = tmp_path / "state"
    _closed_thesis(state)
    outside = tmp_path / "outside-monthly.md"
    outside.write_text("ORIGINAL", encoding="utf-8")
    output = tmp_path / "report.md"
    _symlink_or_skip(output, outside)

    with pytest.raises(ValueError, match="symbolic link"):
        thesis_review.monthly_report(str(state), "2026-03", output=str(output))
    assert outside.read_text(encoding="utf-8") == "ORIGINAL"


def test_normal_paths_still_work(tmp_path):
    state = tmp_path / "state"
    tid = store.register(state, _make_thesis_data())
    assert store.get(state, tid)["ticker"] == "AAPL"
    updated = store.update(state, tid, {"thesis_statement": "updated"})
    assert updated["thesis_statement"] == "updated"
    report = store.validate_state(state)
    assert report["ok"] is True
