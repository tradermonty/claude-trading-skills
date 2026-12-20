"""Offline checks for the exposure-coach cap overlay replay (issue #926)."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import exposure_overlay_replay as replay  # noqa: E402
import fetch_exposure_overlay_inputs as fetch  # noqa: E402
import post_ftd_monitor  # noqa: E402
import rally_tracker  # noqa: E402

ROOT = SCRIPTS.parent
EXAMPLE_DIR = ROOT / "examples" / "exposure-overlay-replay"
MANIFEST = json.loads((EXAMPLE_DIR / "manifest.json").read_text(encoding="utf-8"))


def _bars() -> tuple[list[dict], list[dict]]:
    # Synthetic correction, rally starting March 30 and FTD on April 2.
    days = [
        "03-20",
        "03-23",
        "03-24",
        "03-25",
        "03-26",
        "03-27",
        "03-30",
        "03-31",
        "04-01",
        "04-02",
        "04-03",
        "04-06",
        "04-07",
        "04-08",
    ]
    closes = [120, 118, 115, 110, 105, 100, 101, 102, 103, 106, 107, 108, 109, 110]
    bars = [
        {
            "date": f"2020-{day}",
            "open": close,
            "high": close + 2,
            "low": close - 1,
            "close": close,
            "volume": 200 if day == "04-02" else 100,
        }
        for day, close in zip(days, closes)
    ]
    return bars, copy.deepcopy(bars)


@pytest.fixture
def synthetic(tmp_path):
    manifest = copy.deepcopy(MANIFEST)
    (tmp_path / "inputs").mkdir()
    for name, bars in zip(("sp500", "nasdaq"), _bars()):
        data = fetch.encode_bars(bars[::-1], replay.COLUMNS)
        (tmp_path / manifest["source"]["files"][name]).write_bytes(data)
        manifest["source"]["sha256"][name] = replay.hashlib.sha256(data).hexdigest()
        manifest["source"]["rows"][name] = len(bars)
    manifest["window"] = {"start": "2020-03-25", "end": "2020-04-08"}
    manifest["forward_horizons_sessions"] = [2, 4]
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return tmp_path, manifest


def test_default_constants_and_variants_cover_every_cap_constant():
    defaults = replay.default_constants()
    assert defaults == {
        "STATUS_CAP_CORRECTION": 20,
        "FTD_AGE_CAPS": ((5, 40), (15, 60)),
        "FTD_MATURE_CAP": 80,
        "FTD_UNKNOWN_AGE_CAP": 60,
        "UPTREND_RESUMED_CAP": 80,
        "PRESSURE_BAND_PCT": 20,
        "PRESSURE_CAP_FLOOR": 20,
    }
    variants = replay.sensitivity_variants()
    constants = {variant["constant"] for variant in variants}
    assert constants == {
        "STATUS_CAP_CORRECTION",
        "FTD_AGE_CAPS[0][0]",
        "FTD_AGE_CAPS[1][0]",
        "FTD_AGE_CAPS[0][1]",
        "FTD_AGE_CAPS[1][1]",
        "FTD_MATURE_CAP",
        "FTD_UNKNOWN_AGE_CAP",
        "UPTREND_RESUMED_CAP",
        "PRESSURE_BAND_PCT",
        "PRESSURE_CAP_FLOOR",
    }
    for constant in constants:
        changes = sorted(
            variant["change"] for variant in variants if variant["constant"] == constant
        )
        expected = (
            [-5, 5]
            if constant.startswith("FTD_AGE_CAPS[") and constant.endswith("][0]")
            else [
                -10,
                10,
            ]
        )
        assert changes == expected
    for variant in variants:
        for name, value in variant["overrides"].items():
            assert value != defaults[name]


def test_overlay_patch_restores_constants_even_on_error():
    before = replay.default_constants()
    with pytest.raises(RuntimeError):
        with replay._patched_constants({"FTD_MATURE_CAP": 10}):
            assert replay.exposure.FTD_MATURE_CAP == 10
            raise RuntimeError("boom")
    assert replay.default_constants() == before


def test_evaluate_overlay_does_not_change_default_constants():
    before = replay.default_constants()
    ftd_data = {
        "market_state": {
            "combined_state": "FTD_CONFIRMED",
            "market_status": "confirmed_uptrend",
            "data_gap": False,
        },
        "data_gap": False,
        "ftd_invalidation": {"days_since_ftd": 20},
    }
    results = replay.evaluate_overlay(
        [ftd_data], {"ceiling_pct": 100, "recommendation": "NEW_ENTRY_ALLOWED"}
    )
    assert results[0]["ceiling"] == 80
    assert results[0]["recommendation"] == "NEW_ENTRY_ALLOWED"
    variant = replay.evaluate_overlay(
        [ftd_data],
        {"ceiling_pct": 100, "recommendation": "NEW_ENTRY_ALLOWED"},
        {"FTD_MATURE_CAP": 70},
    )
    assert variant[0]["ceiling"] == 70
    assert replay.default_constants() == before


def test_correction_perturbation_changes_ceiling_not_recommendation():
    ftd_data = {
        "market_state": {
            "combined_state": "CORRECTION",
            "market_status": "market_in_correction",
            "data_gap": False,
        },
        "data_gap": False,
        "ftd_invalidation": {},
    }
    baseline = {"ceiling_pct": 100, "recommendation": "NEW_ENTRY_ALLOWED"}
    default = replay.evaluate_overlay([ftd_data], baseline)[0]
    assert default["ceiling"] == 20
    assert default["recommendation"] == "REDUCE_ONLY"
    changed = replay.evaluate_overlay([ftd_data], baseline, {"STATUS_CAP_CORRECTION": 30})[0]
    assert changed["ceiling"] == 30
    assert changed["recommendation"] == "REDUCE_ONLY"


def test_incremental_combine_matches_real_ftd_detector():
    sp, nq = _bars()
    end = "2020-04-10"
    sp_slice = [bar for bar in sp if bar["date"] <= end]
    nq_slice = [bar for bar in nq if bar["date"] <= end]
    with replay._fast_calendar(
        replay.date.fromisoformat(sp_slice[0]["date"]),
        replay.date.fromisoformat(sp_slice[-1]["date"]),
    ):
        sp_snapshots = replay.replay_snapshots(sp_slice)
        nq_snapshots = replay.replay_snapshots(nq_slice)
        combined, status = replay.combine_states(sp_snapshots[-1], nq_snapshots[-1])
        real = rally_tracker.get_market_state(
            list(reversed(sp_slice)),
            list(reversed(nq_slice)),
            nasdaq_label="NASDAQ",
            as_of=end,
        )
        real = post_ftd_monitor.assess_post_ftd_health(real, sp_slice, nq_slice)
        sp_dates = {bar["date"]: index for index, bar in enumerate(sp_slice)}
        overlay_input = replay.build_overlay_input(
            len(sp_slice) - 1,
            sp_snapshots,
            nq_snapshots,
            sp_slice,
            nq_slice,
            sp_dates,
        )
    assert combined == real["combined_state"]
    assert status == real.get("market_status")
    assert overlay_input["ftd_invalidation"].get("days_since_ftd") == real.get(
        "ftd_invalidation", {}
    ).get("days_since_ftd")


def test_days_since_ftd_is_measured_to_the_current_session_not_the_input_end():
    sp, nq = _bars()
    sp_dates = {bar["date"]: index for index, bar in enumerate(sp)}
    index = sp_dates["2020-04-06"]
    assert index < len(sp) - 1
    with replay._fast_calendar(replay.date(2020, 3, 20), replay.date(2020, 4, 8)):
        overlay_input = replay.build_overlay_input(
            index, replay.replay_snapshots(sp), replay.replay_snapshots(nq), sp, nq, sp_dates
        )
    assert overlay_input["market_state"]["market_status"] == "confirmed_uptrend"
    assert overlay_input["ftd_invalidation"]["days_since_ftd"] == 2


def test_forward_outcome_and_summary():
    closes = [100.0, 102.0, 90.0, 95.0, 110.0]
    outcome = replay.forward_outcome(closes, 0, 3, -10.0)
    assert outcome is not None
    assert outcome["return_pct"] == pytest.approx(-5.0)
    assert outcome["worst_close_pct"] == pytest.approx(-10.0)
    assert outcome["drawdown_event"] is True
    assert replay.forward_outcome(closes, 0, 5, -10.0) is None
    summary = replay.summarize_outcomes([0, 4], closes, [3], -10.0)
    assert summary["3"]["n"] == 1
    assert summary["3"]["pending"] == 1
    assert summary["3"]["drawdown_event_count"] == 1
    assert summary["3"]["drawdown_event_rate_pct"] == 100.0


def test_published_snapshot_matches_manifest():
    results = json.loads((EXAMPLE_DIR / "results.json").read_text(encoding="utf-8"))
    assert results["inputs"]["sha256"] == MANIFEST["source"]["sha256"]
    assert results["window"]["sessions"] == 2232
    assert len(results["sensitivity"]) == len(replay.sensitivity_variants())
    # JSON keys are sorted on disk. Restore the report's declared row order.
    results["regimes"] = {name: results["regimes"][name] for name in MANIFEST["regimes"]}
    results["sensitivity"] = {
        v["name"]: results["sensitivity"][v["name"]] for v in replay.sensitivity_variants()
    }
    assert replay.render_summary(results) == (EXAMPLE_DIR / "summary.md").read_text(
        encoding="utf-8"
    )


def test_replay_rejects_tampered_inputs(synthetic):
    directory, manifest = synthetic
    gspc = directory / manifest["source"]["files"]["sp500"]
    gspc.write_bytes(gspc.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="SHA-256"):
        replay.run_replay(directory, manifest)


def test_download_rejects_revised_data_before_writing(synthetic, monkeypatch):
    directory, manifest = synthetic
    monkeypatch.setattr(fetch, "EXAMPLE", directory)
    monkeypatch.setenv("FMP_API_KEY", "dummy")
    sp, nq = _bars()
    nq[-1]["volume"] += 1
    monkeypatch.setattr(fetch, "download", lambda symbol, key: sp if symbol == "^GSPC" else nq)
    first = directory / manifest["source"]["files"]["sp500"]
    first.write_bytes(b"existing")
    with pytest.raises(SystemExit, match="snapshot mismatch"):
        fetch.main()
    assert first.read_bytes() == b"existing"


def test_regimes_include_early_close_and_next_session():
    dates = ["2019-11-27", "2019-11-29", "2019-12-02", "2019-12-03"]
    with replay._fast_calendar(replay.date(2019, 11, 20), replay.date(2019, 12, 10)):
        selected = replay._regime_indices({"type": "early_close_and_next"}, dates, [0, 1, 2, 3])
    assert selected == [1, 2]


def test_check_mode_round_trip_and_drift(synthetic):
    directory, _ = synthetic
    args = ["--input-dir", str(directory)]
    assert replay.main(args) == 0
    assert replay.main([*args, "--check"]) == 0
    summary = directory / "summary.md"
    summary.write_text("drift", encoding="utf-8")
    assert replay.main([*args, "--check"]) == 1


def test_summary_renders_required_sections():
    results = json.loads((EXAMPLE_DIR / "results.json").read_text(encoding="utf-8"))
    text = replay.render_summary(results)
    for heading in (
        "## Default overlay distribution",
        "## Forward outcomes per cap band",
        "## Regimes",
        "## Sensitivity of the overlay outcome",
    ):
        assert heading in text
    for regime in MANIFEST["regimes"]:
        assert regime in text
    assert "uncalibrated" in text
