"""Analytic and time-ordering tests for research-only adaptive sizing."""

import math

import pytest
from aps_model import predict


def config(**changes):
    return {
        "features": ["x"],
        "min_train": 2,
        "ridge_alpha": 2.0,
        "folds": ["2024-01-04", "2024-01-06"],
        "rule_feature": "x",
        "rule_low": -1.0,
        "rule_high": 1.0,
        **changes,
    }


def signal(key, day, x, **changes):
    return {
        "signal_id": key,
        "decision_at": f"2024-01-{day:02d}T10:00:00Z",
        "label_at": f"2024-01-{day:02d}T16:00:00Z",
        "features": {"x": x},
        "net_r": x if x is not None else 0.0,
        "blocked": False,
        **changes,
    }


def history(values=(-3, -1, 1, 3)):
    return [
        signal("a", 1, -1),
        signal("b", 2, 1),
        *(signal(f"train{i}", 3, x) for i, x in enumerate(values)),
    ]


def test_analytical_oof_cutoffs_and_buckets():
    # Day 3 OOF uses n=2, slope 2/(2+2), so cutoffs are -0.5 and +0.5.
    # Day 4 uses n=6, giving slope 6/(6+2) after population standardization.
    rows = history() + [
        signal("small", 4, -2),
        signal("middle", 4, 0),
        signal("large", 5, 2),
        signal("tie", 5, 2 / 3),
    ]
    result = predict(rows, config())
    assert result == predict(rows[::-1], config())
    assert len(result) == len(rows)
    assert result["a"]["reason"] and result["a"]["multiplier"] == 1.0
    for key, expected in [("small", 0.5), ("middle", 1.0), ("large", 1.5)]:
        out = result[key]
        assert out["fold"] == "2024-01-04"
        assert (out["low"], out["high"]) == pytest.approx((-0.5, 0.5))
        assert out["multiplier"] == out["rule"] == expected
        assert out["reason"] == ""
    assert result["large"]["score"] == pytest.approx(1.5)
    assert result["tie"]["multiplier"] == 1.0
    assert result["tie"]["reason"] == "boundary_tie"


def test_unfinished_labels_excluded_until_next_refit_and_holdout_frozen():
    rows = history() + [signal("probe", 4, 1), signal("last", 6, 1), signal("later", 8, 1)]
    pending = signal("pending", 3, 100, label_at="2024-01-04T00:00:00Z")
    baseline = predict(rows, config())
    revised = predict([pending, *rows], config())
    assert revised["probe"] == baseline["probe"]
    assert revised["last"]["score"] != baseline["last"]["score"]
    assert revised["last"] == revised["later"]
    rows[-2]["net_r"] = -10000
    rows[-1]["features"]["x"] = 900
    assert predict([pending, *rows], config())["last"] == revised["last"]


def test_matched_is_training_only_and_respects_boundary_fallback():
    # OOF scores [-1.5, -0.5, 1.5, 1.5] imply sizes [0.5, 1, 1, 1].
    rows = history((-3, -1, 3, 3)) + [signal("probe", 4, 100)]
    assert predict(rows, config())["probe"]["matched"] == pytest.approx(0.875)


def test_degenerate_scores_and_too_little_history_keep_all_rows():
    rows = history() + [signal("probe", 4, -2)]
    assert predict(rows, config(min_train=100))["probe"]["reason"] == "insufficient_history"
    for row in rows:
        row["net_r"] = 0.4
    out = predict(rows, config())["probe"]
    assert out["multiplier"] == out["matched"] == 1.0
    assert out["reason"] == "collapsed_cutoffs"


@pytest.mark.parametrize("x", [None, math.nan, math.inf, -math.inf])
def test_unavailable_predictor_falls_back_and_cannot_contaminate_fit(x):
    rows = history() + [signal("probe", 6, 2)]
    expected = predict(rows, config())["probe"]
    result = predict([*rows, signal("missing", 4, x, net_r=-100)], config())
    assert result["probe"] == expected
    assert result["missing"]["score"] is None
    assert result["missing"]["reason"] == "missing_predictor"
    assert result["missing"]["multiplier"] == result["missing"]["rule"] == 1.0


def test_collinear_and_constant_columns_and_trading_block():
    rows = history() + [signal("probe", 4, 2), signal("blocked", 4, 2, blocked=True)]
    for row in rows:
        row["features"].update(scaled=100 * row["features"]["x"], constant=7.5)
    out = predict(rows, config(features=["x", "scaled", "constant"]))
    # Duplicate z-columns halve the effective penalty.
    assert out["probe"]["score"] == pytest.approx(2 * 6 / 7)
    assert out["blocked"]["multiplier"] == out["blocked"]["rule"] == 1.0
    assert out["blocked"]["reason"] == "blocked"


def test_higher_win_rate_can_have_lower_net_r():
    # 80% wins, mean -0.2R versus 40% wins, mean +0.6R. Include the gap loss.
    rows = []
    for i, (a, b) in enumerate(zip([0.5, 0.5, 0.5, 0.5, -3], [3, 3, -1, -1, -1])):
        day = min(i + 1, 3)
        rows.extend([signal(f"a{i}", day, -1, net_r=a), signal(f"b{i}", day, 1, net_r=b)])
    rows.extend([signal("high_win_rate", 4, -1), signal("low_win_rate", 4, 1)])
    out = predict(rows, config())
    assert out["high_win_rate"]["score"] == pytest.approx(0.2 - 0.4 * 10 / 12)
    assert out["low_win_rate"]["score"] == pytest.approx(0.2 + 0.4 * 10 / 12)


def test_bad_training_data_fail_closed():
    with pytest.raises(ValueError, match="Duplicate"):
        predict(history() * 2, config())
    with pytest.raises(ValueError, match="net_r"):
        predict([signal("bad", 1, 0, net_r=math.inf)], config())
    with pytest.raises(ValueError, match="ridge_alpha"):
        predict(history(), config(ridge_alpha=0))
    with pytest.raises(ValueError, match="label"):
        predict([signal("bad", 4, 1, label_at="2024-01-03T00:00:00Z")], config())


def test_warmup_scores_do_not_replace_real_calibration_history():
    rows = history((-1, 1)) + [signal("probe", 5, 2)]
    out = predict(rows, config())["probe"]
    assert out["score"] == pytest.approx(2 * 4 / 6)
    assert out["reason"] == "insufficient_history"
    assert out["multiplier"] == 1.0
    assert out["rule"] == 1.5
    assert out["low"] is None and out["high"] is None
