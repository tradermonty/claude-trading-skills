"""Offline regression for stale VCP prefixes and inconsistent strict labels (#1381)."""

import json
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from calculators.setup_rank_calculator import report_finviz_urls
from calculators.vcp_pattern_calculator import calculate_vcp_pattern
from report_generator import generate_json_report, generate_markdown_report
from screen_vcp import _filter_report_candidates

# Fictional piecewise-linear OHLCV: two contracting swings, a lower shoulder
# outside the 5% tolerance, and a fresh low followed by a recovery.
BROKEN_TAIL = [(0, 65), (25, 100), (33, 80), (45, 97), (53, 88), (61, 93), (72, 75)]


def _bars(anchors):
    """Chronological bars whose extrema and durations are easy to verify."""
    values = []
    for (a, pa), (b, pb) in zip(anchors, anchors[1:]):
        values.extend(pa + (pb - pa) * (i - a) / (b - a) for i in range(a, b))
    values.append(anchors[-1][1])
    return [
        {
            "date": str(date(2026, 1, 1) + timedelta(days=i)),
            "open": p,
            "high": p + 0.2,
            "low": p - 0.2,
            "close": p,
            "volume": 1000,
        }
        for i, p in enumerate(values)
    ]


def _detect(rows):
    return calculate_vcp_pattern(
        list(reversed(rows)), lookback_days=150, t1_depth_min=10.0, contraction_ratio=0.70
    )


def test_broken_tail_never_revives_the_old_base():
    rows = _bars(BROKEN_TAIL + [(85, 92), (94, 92)])
    prior = _detect(rows[:61])
    assert prior["valid_vcp"] is True
    assert prior["num_contractions"] == 2
    assert prior["pivot_price"] == pytest.approx(97.2)
    assert rows[-1]["close"] > prior["contractions"][-1]["low_price"]
    for as_of in (73, len(rows)):
        result = _detect(rows[:as_of])
        assert result["valid_vcp"] is False
        assert any("breach" in issue.lower() for issue in result["validation"]["issues"])
    # Future bars are never consumed by the earlier as-of decision.
    assert _detect(rows[:61]) == prior


def test_new_lower_base_can_qualify_after_the_old_base_failed():
    rows = _bars(BROKEN_TAIL + [(85, 90), (94, 77), (106, 89), (115, 83), (125, 88), (130, 88)])
    result = _detect(rows)
    assert result["valid_vcp"] is True
    assert result["contractions"][0]["high_idx"] == 85
    assert result["pivot_price"] == pytest.approx(89.2)


def _stock(symbol, *, valid=True, state="Pre-breakout", ratio=0.55):
    return {
        "symbol": symbol,
        "valid_vcp": valid,
        "execution_state": state,
        "volume_pattern": {"dry_up_ratio": ratio},
        "entry_ready": True,
        "composite_score": 80,
        "setup_candidate": {
            "candidate": True,
            "setup_type": "vcp",
            "pivot_price": 100,
            "entry_zone": "pivot",
            "distance_to_pivot_pct": -1,
        },
    }


def test_strict_membership_is_shared_across_cli_json_and_markdown(tmp_path):
    rows = [
        _stock("GOOD"),
        _stock("EDGE", state="Breakout", ratio=0.70),
        _stock("WET", ratio=0.701),
        _stock("DAMAGED", state="Damaged"),
        _stock("EXTENDED", state="Extended"),
        _stock("INVALID", valid=False),
        _stock("UNKNOWN", ratio=None),
    ]
    expected = ["GOOD", "EDGE"]
    strict_url = "https://finviz.com/screener.ashx?v=211&t=GOOD,EDGE"
    assert [
        r["symbol"]
        for r in _filter_report_candidates(rows, SimpleNamespace(mode="all", strict=True))
    ] == expected
    assert report_finviz_urls(rows)["strict_vcp"] == [strict_url]
    assert report_finviz_urls(rows)["setup_candidates"]  # independent wider tier
    output_json, output_md = tmp_path / "report.json", tmp_path / "report.md"
    metadata = {"generated_at": "2026-01-01", "funnel": {}}
    generate_json_report(rows, metadata, str(output_json))
    generate_markdown_report(rows, metadata, str(output_md))
    assert json.loads(output_json.read_text())["finviz_urls"]["strict_vcp"] == [strict_url]
    md = output_md.read_text()
    assert f"- Strict VCP: {strict_url}" in md
    assert "Dry-up: 0.701" in md  # do not round a rejected ratio to the passing boundary
    section = md.split("## Setup Candidates", 1)[1].split("\n---", 1)[0]
    flags = {
        parts[2].strip(): parts[7].strip()
        for line in section.splitlines()
        if (parts := line.split("|"))
        and len(parts) > 8
        and parts[2].strip() in {r["symbol"] for r in rows}
    }
    assert flags == {r["symbol"]: "yes" if r["symbol"] in expected else "no" for r in rows}


@pytest.mark.parametrize(
    "ratio", [None, -0.01, 0.701, float("nan"), float("inf"), True, False, "0.5"]
)
def test_strict_rejects_unusable_or_weak_volume_evidence(ratio):
    rows = [_stock("BAD", ratio=ratio)]
    assert not _filter_report_candidates(rows, SimpleNamespace(mode="all", strict=True))
    assert not report_finviz_urls(rows)["strict_vcp"]


def test_omitted_fifth_contraction_cannot_expand_even_without_low_breach():
    rows = _bars(
        [
            (0, 65),
            (25, 100),
            (35, 80),
            (45, 98),
            (55, 88),
            (65, 97),
            (75, 92),
            (85, 96),
            (95, 94),
            (105, 99),
            (115, 94.5),
            (125, 98),
            (135, 98),
        ]
    )
    before = _detect(rows[:101])
    assert before["valid_vcp"] is True
    assert before["num_contractions"] == 4
    assert min(b["low"] for b in rows[96:]) > before["contractions"][-1]["low_price"]
    after = _detect(rows)
    assert after["valid_vcp"] is False
    assert any("Omitted contraction expanded" in issue for issue in after["validation"]["issues"])


@pytest.mark.parametrize(
    "volume",
    [
        {},
        None,
        "malformed",
        {"dry_up_ratio": 0.5, "data_available": False},
        {"dry_up_ratio": 0.5, "error": "missing"},
    ],
)
def test_strict_fails_closed_with_missing_or_unavailable_volume(volume):
    row = _stock("BAD")
    row["volume_pattern"] = volume
    assert not report_finviz_urls([row])["strict_vcp"]
    assert not _filter_report_candidates([row], SimpleNamespace(mode="all", strict=True))


@pytest.mark.parametrize(
    "anchors",
    [
        BROKEN_TAIL + [(85, 92), (94, 92)],
        # The 100 start never tightened. The 96 start was valid until a breach.
        # Both score 30 after the breach, but only the latter explains the damage.
        [
            (0, 65),
            (25, 100),
            (33, 86),
            (45, 96),
            (53, 80),
            (61, 93),
            (72, 86),
            (79, 90),
            (87, 79),
            (96, 92),
            (104, 92),
        ],
    ],
    ids=["broken-tail", "broken-tail-tied-with-invalid-prefix"],
)
def test_recovered_quote_does_not_restore_active_execution_state(tmp_path, anchors):
    from screen_vcp import analyze_stock

    # Keep a longer history so the moving-average check is genuinely available.
    rows = _bars([(0, 50)] + [(i + 180, p) for i, p in anchors])
    history = rows[::-1]
    quote = {"price": 92, "yearHigh": 100.2, "yearLow": 49.8}
    result = analyze_stock("FICTIONAL", history, quote, history)
    assert result["price"] > result["trend_template"]["sma50"]
    assert result["price"] > result["vcp_pattern"]["contractions"][-1]["low_price"]
    assert result["valid_vcp"] is False
    assert result["vcp_pattern"]["validation"].get("tail_invalidated") is True
    assert result["execution_state"] == result["pattern_type"] == "Damaged"
    assert any("breached" in reason for reason in result["execution_state_reasons"])
    path = tmp_path / "report.md"
    generate_markdown_report([result], {"generated_at": "2026-01-01", "funnel": {}}, str(path))
    assert "Broken base:" in path.read_text()


def test_new_base_can_start_before_the_breach_outside_top_three():
    # The fourth-highest peak starts the decline that breaks the prior base.
    rows = _bars(
        [
            (0, 65),
            (25, 100),
            (33, 80),
            (45, 98),
            (53, 86),
            (61, 97),
            (69, 90),
            (75, 94),
            (84, 82),
            (95, 93),
            (104, 86),
            (115, 92),
            (124, 87.6),
            (135, 91),
        ]
    )
    assert _detect(rows[:75])["valid_vcp"]
    assert not _detect(rows[:85])["valid_vcp"]
    result = _detect(rows)
    assert result["valid_vcp"]
    assert [c["high_idx"] for c in result["contractions"]] == [75, 95, 115]
