"""Fictional sessions and prices only. No measured calibration."""

import hashlib
import json
from decimal import Decimal, localcontext

import pytest

from scripts import market_top_pit as pit


def fixture(day, risk):
    close, dates = pit.weeks()[day]
    stamp = close.isoformat()
    return dict(
        schema_version=pit.VERSION,
        score_version="market-top-risk-v1",
        observation_id=day,
        as_of=stamp,
        session=day,
        raw=dict.fromkeys(pit.KEYS, risk),
        score=risk,
        published_at=stamp,
        retrieved_at=stamp,
        max_observation_at=stamp,
    ), dict.fromkeys(dates, 100)


def test_end_to_end(tmp_path, capsys):
    prices = {}
    rows = []
    for day, risk, event in [
        ("2014-01-03", 60, True),
        ("2014-06-06", 20, False),
        ("2015-12-24", 61, True),
        ("2016-01-08", 61, False),
        ("2016-07-08", 61, True),
        ("2017-01-06", 40, False),
    ]:
        row, window = fixture(day, risk)
        if event:
            window[list(window)[-1]] = 90
        rows.append(row)
        prices.update(window)
    rows[-1]["raw"]["sentiment"] = None
    frozen = dict(code_commit="a" * 40, config_sha256="b" * 64)
    for row in rows:
        row.update(frozen)
    raw = "".join(json.dumps(row) + "\n" for row in rows).encode()
    # Both literals round to 90.0 as floats, changing the event and the low date.
    _, dates = pit.weeks()["2016-01-08"]
    prices[dates[1]] = "first"
    prices[dates[40]] = "lowest"
    quotes = (
        json.dumps(prices)
        .replace('"first"', "90.000000000000002")
        .replace('"lowest"', "90.000000000000001")
        .encode()
    )
    (tmp_path / "scores.jsonl").write_bytes(raw)
    (tmp_path / "closes.json").write_bytes(quotes)
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            {
                **frozen,
                "scores_sha256": hashlib.sha256(raw).hexdigest(),
                "closes_sha256": hashlib.sha256(quotes).hexdigest(),
            }
        )
    )
    pit.main([str(tmp_path)])
    original = capsys.readouterr().out
    result = json.loads(original)
    report = tmp_path / "summary.md"
    pit.main([str(tmp_path), "--report", str(report)])
    assert capsys.readouterr().out == original
    text = report.read_text()
    development, holdout = text.split("## Holdout (partial)")
    assert "## Development (partial)" in development
    assert "Excluded (purged): 1" in development
    assert "2015-12-24" not in text
    assert (
        "First event: 2014-01-03, score 60.0, mask 111111, minimum forward return -10.0000%"
        in development
    )
    assert "First non-event: 2014-06-06" in development
    assert "FN (misses) 1" in development
    assert "Precision N/A" in development
    assert "First event: 2016-07-08" in holdout
    assert "First non-event: 2016-01-08" in holdout
    assert f"on {dates[40]} (100 to 90.000000000000001)" in holdout
    assert "Mask 111110 (n=1)" in holdout
    assert "FP (false alarms) 1" in holdout
    assert "| (60,80] | 2 | 1 | 1 | 50.00% | 9.45% to 90.55% | N/A |" in holdout
    assert result["scores_sha256"] in text and result["closes_sha256"] in text
    with pytest.raises(SystemExit) as error:
        pit.main([str(tmp_path), "--report", str(tmp_path / "scores.jsonl")])
    assert error.value.code == 2
    assert (tmp_path / "scores.jsonl").read_bytes() == raw
    assert result["calibrated_probability"] is False
    dev = result["splits"]["development"]
    assert dev["excluded"]["purged"] == 1
    group = dev["by_mask"]["111111"]
    assert group["fn"] == group["tn"] == 1
    assert group["precision"] is None
    assert group["bands"]["[0,20]"]["non_events"] == 1
    hold = result["splits"]["holdout"]["by_mask"]
    assert hold["111110"]["n"] == 1
    assert hold["111111"]["tp"] == hold["111111"]["fp"] == 1
    assert hold["111111"]["precision"] == 0.5
    assert hold["111111"]["bands"]["(60,80]"]["block95"] is None
    (tmp_path / "closes.json").write_text("{}")
    with pytest.raises(ValueError, match="hash mismatch"):
        pit.main([str(tmp_path)])


@pytest.mark.parametrize("field", ["published_at", "retrieved_at", "max_observation_at", "as_of"])
def test_holiday_short_close(field):
    row, prices = fixture("2015-12-24", 30)
    row[field] = "2015-12-24T18:00:01Z"
    with pytest.raises(ValueError):
        pit.evaluate([row], prices)


def test_missing_closes_do_not_count_as_non_events():
    row, prices = fixture("2020-01-03", 20)
    prices.pop(list(prices)[10])
    examples = {}
    result = pit.evaluate([row], prices, examples=examples)["splits"]["holdout"]
    assert examples == {}
    assert result["excluded"]["incomplete_horizon"] == 1
    assert result["by_mask"] == {}


def test_native_correlation_discount_and_duplicates():
    row, prices = fixture("2016-01-08", 80)
    with pytest.raises(ValueError, match="score mismatch"):
        pit.evaluate([row], prices)
    row["score"] = 77.6
    with pytest.raises(ValueError, match="duplicate"):
        pit.evaluate([row, row], prices)


def test_uncertainty():
    assert pit.wilson(0, 0) is None
    assert pit.wilson(5, 10) == pytest.approx([0.23659, 0.76341], abs=0.00001)
    assert pit.block_interval([True, False] * 52) == [0.5, 0.5]
    assert pit.block_interval([None] * 100 + [True] * 4) is None


def test_no_archives_has_no_calibration_result():
    splits = pit.evaluate([], {})["splits"]
    for split in splits.values():
        assert split["status"] == "infeasible"
        assert split["weeks"] == split["excluded"]["missing_archive"]
        assert split["coverage"] == split["evaluated"] == 0


def test_retrieval_must_follow_publication():
    row, prices = fixture("2017-01-06", 20)
    row["max_observation_at"] = "2017-01-06T18:00:00Z"
    row["retrieved_at"] = "2017-01-06T19:00:00Z"
    with pytest.raises(ValueError, match="retrieval precedes publication"):
        pit.evaluate([row], prices)


@pytest.mark.parametrize("retrieved", ["18:00", "21:00"])
def test_observation_must_not_follow_publication(retrieved):
    row, prices = fixture("2016-01-08", 61)
    row.update(published_at="2016-01-08T17:00:00Z", retrieved_at=f"2016-01-08T{retrieved}:00Z")
    with pytest.raises(ValueError, match="publication precedes observation"):
        pit.evaluate([row], prices)


def test_examples_follow_calendar_without_exposing_ids():
    early, prices = fixture("2020-01-03", 20)
    late, more = fixture("2020-06-05", 40)
    early["observation_id"] = "private-id"
    examples = {}
    result = pit.evaluate([late, early], {**prices, **more}, examples=examples)
    result.update(
        code_commit="a" * 40, config_sha256="b" * 64, scores_sha256="c" * 64, closes_sha256="d" * 64
    )
    report = pit.markdown(result, examples)
    assert "Development (infeasible)" in report
    assert report.count("First event: none observed") == 2
    assert list(examples) == [("holdout", False)]
    assert examples["holdout", False].startswith("2020-01-03, score 20")
    assert "private-id" not in examples["holdout", False]


def test_exact_threshold_with_long_base_and_low_precision():
    _, dates = pit.weeks()["2016-01-08"]
    prices = dict.fromkeys(dates, Decimal("100.000000000000000000000000001"))
    with localcontext() as context:
        context.prec = 3
        prices[dates[-1]] = Decimal("90.0000000000000000000000000009")
        assert pit.label(dates, prices) is True
        prices[dates[-1]] = Decimal("90.000000000000000000000000001")
        assert pit.label(dates, prices) is False


@pytest.mark.parametrize(
    "bad", [True, 0, -1, float("inf"), Decimal("NaN"), Decimal("1e9999"), Decimal("1e-9999")]
)
def test_invalid_closing_price(bad):
    _, dates = pit.weeks()["2016-01-08"]
    prices = dict.fromkeys(dates, 100)
    prices[dates[3]] = bad
    with pytest.raises(ValueError, match="invalid closing price"):
        pit.label(dates, prices)
