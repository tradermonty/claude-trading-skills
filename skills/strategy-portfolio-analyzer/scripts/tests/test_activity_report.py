"""Joint activity is an optional diagnostic on aligned standalone returns."""

from __future__ import annotations

import json

import pytest
import spa_export_auditor as export
import spa_manifest as M
import spa_report as R
from spa_fixtures import ACTIVITY_HEADER, issue_workspace, make_workspace, with_activity


def analyze(ws):
    model, errors = M.load(str(ws.path))
    assert not errors
    return R.build_analysis(model)


def add_flags(ws, flags, **options):
    # Missing rows and the literal unknown both mean that evidence is unavailable.
    dates = [ws.manifest["window"]["start"], *ws.dates]
    rows = [
        f"{dates[i]},{dates[i + 1]},{sid},{value}\n"
        for sid, series in flags.items()
        for i, value in enumerate(series)
        if value is not None
    ]
    return with_activity(ws, ACTIVITY_HEADER + "".join(reversed(rows)), **options)


def result(analysis):
    return analysis.report["redundancy"]["activity"]


def test_flat_intraday_and_idle_yield_are_independent_of_weights(tmp_path):
    # A round trip ended flat on day 1. A collected cash income while idle on day 4.
    ws = make_workspace(
        tmp_path,
        {"a": [0, -0.01, -0.02, 0.001, -0.01, 0.0], "b": [0.01, -0.03, 0, -0.02, -0.01, 0]},
        {"a": 0, "b": 1},
    )
    flags = {"a": [1, 1, 1, 0, 1, 0], "b": [1, 1, 0, 1, None, 0]}
    an = analyze(add_flags(ws, flags))
    (pair,) = result(an)["pairs"]
    assert pair["counts"] == dict(both_active=2, a_only=1, b_only=1, both_idle=1, unknown=1)
    assert pair["coverage"] == {"numerator": 5, "denominator": 6, "value": pytest.approx(5 / 6)}
    assert pair["share_of_known"]["value"] == 0.4
    full = pair["all"]
    assert full["n"] == 6 and full["joint_losses"]["both_negative_days"] == 2
    assert (
        full["correlation"]["value"]
        == an.report["redundancy"]["returns"]["pairs"][0]["correlation"]["value"]
    )
    shared = pair["both_active"]
    assert shared["n"] == 2 and shared["correlation"]["value"] == 1
    assert shared["joint_losses"]["frequency"]["value"] == 0.5
    assert "5/6 (83.3%)" in an.files["analysis.md"].decode()


def test_swap_preserves_correlations_and_reverses_conditional_losses(tmp_path):
    series = {"a": [-0.03, -0.02, 0.01, 0, -0.04], "b": [-0.01, 0, 0.02, 0, 0.01]}
    flags = {"a": [1, 1, 1, 1, 1], "b": [1, 1, 1, 0, 0]}
    pairs = []
    for a, b in [("a", "b"), ("b", "a")]:
        ws = make_workspace(tmp_path / a, {a: series[a], b: series[b]}, {a: 0.5, b: 0.5})
        pairs.extend(result(analyze(add_flags(ws, flags)))["pairs"])
    left, right = pairs
    assert (left["a"], right["a"]) == ("a", "b")
    assert left["counts"]["a_only"] == right["counts"]["b_only"] == 2
    for key, denominator in [("all", 3), ("both_active", 2)]:
        assert left[key]["correlation"] == right[key]["correlation"]
        fwd, rev = (p[key]["joint_losses"] for p in pairs)
        assert fwd["frequency"] == rev["frequency"]
        assert fwd["p_b_neg_given_a_neg"] == rev["p_a_neg_given_b_neg"]
        assert fwd["p_a_neg_given_b_neg"] == rev["p_b_neg_given_a_neg"]
        assert fwd["p_b_neg_given_a_neg"]["denominator"] == denominator
        assert fwd["p_a_neg_given_b_neg"]["value"] == 1


@pytest.mark.parametrize(
    ("b_flags", "n", "reason"),
    [
        ([0, 0, 0], 0, "insufficient_sample"),
        ([1, 0, 0], 1, "insufficient_sample"),
        ([1, 1, 0], 2, "zero_volatility"),
        ([1, 1, 1], 3, None),
    ],
)
def test_sample_size_zero_variance_and_no_conditioning_losses(tmp_path, b_flags, n, reason):
    ws = make_workspace(tmp_path, {"a": [0, 0, 0.01], "b": [0.03, -0.02, 0]}, {"a": 1, "b": 0})
    an = analyze(add_flags(ws, {"a": [1, 1, 1], "b": b_flags}))
    (pair,) = result(an)["pairs"]
    shared = pair["both_active"]
    assert shared["n"] == n
    assert shared["correlation"]["undefined_reason"] == reason
    assert (shared["correlation"]["value"] is None) == bool(reason)
    losses = shared["joint_losses"]
    assert losses["frequency"]["value"] == (0 if n else None)
    assert losses["p_b_neg_given_a_neg"] == {"value": None, "numerator": 0, "denominator": 0}
    if reason:
        assert reason.replace("_", " ") in an.files["analysis.md"].decode()


def test_retrospective_threshold_preserves_native_full_results(tmp_path):
    ws = make_workspace(tmp_path, {"a": [0.01, -0.02], "b": [0.02, -0.03]}, {"a": 1, "b": 0})
    an = analyze(
        add_flags(
            ws, {"a": [1, 1], "b": [1, 1]}, minimum_observations=3, fixed_before_outcomes=False
        )
    )
    data = result(an)
    (pair,) = data["pairs"]
    assert data["minimum_observations"] == 3 and data["fixed_before_outcomes"] is False
    assert an.report["redundancy"]["returns"]["pairs"][0]["correlation"]["value"] == 1.0
    for key in ("all", "both_active"):
        assert pair[key]["correlation"] == {
            "value": None,
            "undefined_reason": "insufficient_sample",
        }
        assert pair[key]["joint_losses"]["frequency"]["value"] == 0.5
    markdown = an.files["analysis.md"].decode()
    assert "Retrospective" in markdown and "at least 3 observations" in markdown


def test_missing_flags_and_cash_sleeves_preserve_simulations_and_export(tmp_path):
    ws = issue_workspace(tmp_path)
    old = analyze(ws)
    assert "activity" not in old.report["redundancy"]
    new = analyze(with_activity(ws))
    data = result(new)
    assert data["rows_in_file"] == 0 and "flags" not in data and "path" not in data
    assert len(data["pairs"]) == 3
    for pair in data["pairs"]:
        assert "cash" not in (pair["a"], pair["b"])
        assert pair["counts"]["unknown"] == pair["all"]["n"] == 80
        assert pair["coverage"]["value"] == 0
        assert pair["share_of_known"]["value"] is None
    assert old.report["scenarios"] == new.report["scenarios"]
    assert old.report["summary"] == new.report["summary"]
    assert old.report["redundancy"]["returns"] == new.report["redundancy"]["returns"]
    for key in old.files:
        if key.endswith(".csv"):
            assert old.files[key] == new.files[key]
    fragments = []
    for an in (old, new):
        files, _ = export.build_export(an.model, an.sims, "funded")
        fragment = json.loads(files.pop("manifest_fragment.json"))
        assert fragment["spa_export"].pop("analysis_sha256") == an.model.manifest_sha256
        fragments.append((files, fragment))
    assert fragments[0] == fragments[1]


def test_single_non_cash_series_has_no_pair(tmp_path):
    ws = make_workspace(
        tmp_path,
        {"a": [0.01, 0.02], "yield": [0.001, 0.001]},
        {"a": 0.7, "yield": 0.3},
        roles={"yield": "cash"},
        cash={"mode": "series", "strategy_id": "yield"},
    )
    an = analyze(add_flags(ws, {"a": [1, 1]}))
    assert not result(an)["pairs"]
    assert len(an.report["redundancy"]["returns"]["pairs"]) == 1
    assert "At least two non-cash series" in an.files["analysis.md"].decode()
