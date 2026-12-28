"""A7 leave-one-year-out sensitivity. Expected values are worked out by hand, not read back."""

from datetime import date
from types import SimpleNamespace

import auditor_checks_stats as cs
import auditor_checks_years as cy
import auditor_manifest as am
import fixture_builder as fb
import pytest
import shadow_builder as sb

KEY = "leave_one_out"
PROBE = "leave_one_year_out"
ANCHOR = date(2018, 12, 31)


def _sessions(year, count):
    """The last ``count`` weekdays of a year."""
    return fb.weekdays(date(year, 1, 1), date(year, 12, 31))[-count:]


def _pair(edges, count=252, base=(0.0043, -0.0037)):
    """Dates, strategy and comparator returns; the strategy adds ``edges[year]`` every session."""
    dates, rs, rc = [], [], []
    for year, edge in edges.items():
        for i, day in enumerate(_sessions(year, count)):
            dates.append(day)
            rc.append(base[i % 2])
            rs.append(base[i % 2] + edge)
    return dates, rs, rc


def _probe(aligned):
    ctx = SimpleNamespace(
        aligned=lambda a, b: aligned,
        strategy=SimpleNamespace(id="strategy", meta={"artifact_id": "s"}),
        comparator=SimpleNamespace(id="benchmark", meta={"artifact_id": "b"}),
        m={"calendar": None, "run_id": fb.RUN_ID},
        claim=fb.base_claim(),
        artifacts={key: {"status": "verified", "sha256_actual": key * 64} for key in ("s", "b")},
        tol={"metric_abs": 0.0005, "concentration_max": 0.5},
        P=252,
    )
    return cy.leave_one_year_out_probe(ctx), cs.concentration_probe(ctx)


def _years(probe):
    return {row["year"]: row for row in probe["observed"]["years"]}


def _case(root, pair, request=("calendar_year",)):
    """The same pair as files, audited through the real command line."""
    dates, rs, rc = pair
    claim = fb.base_claim(period={"start": ANCHOR.isoformat(), "end": dates[-1].isoformat()})
    case = fb.Case(root, claim)
    case.manifest["as_of"] = "2022-01-15"
    days = [ANCHOR, *dates]
    case.add_file("cal", "calendar_csv", "cal.csv", "date\n" + "".join(f"{d}\n" for d in days))
    case.manifest["calendar"] = {"kind": "sessions_artifact", "artifact_id": "cal"}
    case.add_series("strategy", "strategy", days, sb._nav(rs))
    case.add_series("benchmark", "benchmark", days, sb._nav(rc))
    if request is not None:
        case.manifest[KEY] = list(request)
    return case


def _a7(report):
    return next(c for c in report["checks"] if c["id"] == "A7")


ONE_YEAR_CARRIES_ALL = {2019: 0.0, 2020: 0.0005, 2021: 0.0}


# ---------------------------------------------------------------------------
# Samples with a known answer
# ---------------------------------------------------------------------------


def test_one_year_carries_the_whole_gain_and_concentration_passes():
    probe, concentration = _probe(_pair(ONE_YEAR_CARRIES_ALL))
    assert concentration["status"] == "PASS"
    assert concentration["observed"]["top5_days_share"] == pytest.approx(5 / 252)
    assert probe["status"] == "WARN"
    assert probe["observed"]["years_the_lead_depends_on"] == [2020]
    assert "without 2020 the return difference is 0.00%" in probe["reason"]
    full, without = probe["observed"]["full_sample"], _years(probe)[2020]
    assert (full["sessions"], without["sessions_removed"], without["sessions_left"]) == (
        756,
        252,
        504,
    )
    assert full["paired_excess"] == pytest.approx(0.126)
    assert without["share_of_total_excess"] == pytest.approx(1.0)
    # 504 sessions left are 252 pairs of +0.43% and -0.37%, on both sides
    both = (1.0043 * 0.9963) ** 252 - 1.0
    assert without["strategy_return"] == pytest.approx(both)
    assert without["comparator_return"] == pytest.approx(both)
    assert without["return_difference"] == pytest.approx(0.0, abs=1e-12)


def test_figures_without_a_year_that_adds_nothing():
    row = _years(_probe(_pair(ONE_YEAR_CARRIES_ALL))[0])[2019]
    pair_c, pair_s = 1.0043 * 0.9963, 1.0048 * 0.9968
    strategy, comparator = pair_s**126 * pair_c**126, pair_c**252
    assert row["return_difference"] == pytest.approx(strategy - comparator)
    # 504 sessions are two years of 252
    assert row["annualized_difference"] == pytest.approx(strategy**0.5 - comparator**0.5)
    assert row["share_of_total_excess"] == pytest.approx(0.0, abs=1e-12)


def test_evenly_spread_gain_is_not_flagged():
    probe, _ = _probe(_pair({2019: 0.0005, 2020: 0.0005, 2021: 0.0005}))
    assert probe["status"] == "PASS"
    assert probe["observed"]["years_the_lead_depends_on"] == []
    for row in _years(probe).values():
        assert row["share_of_total_excess"] == pytest.approx(1 / 3)
        assert row["paired_excess"] == pytest.approx(0.0005 * 504)


def test_two_equal_years_are_not_flagged():
    probe, _ = _probe(_pair({2020: 0.0005, 2021: 0.0005}))
    assert probe["status"] == "PASS"
    assert [r["share_of_total_excess"] for r in _years(probe).values()] == pytest.approx([0.5, 0.5])


def test_share_above_one_when_other_years_lose():
    # +0.10%, -0.04% and +0.01% a session: 25.2 - 10.08 + 2.52 = 17.64 points in total
    probe, _ = _probe(_pair({2019: 0.0010, 2020: -0.0004, 2021: 0.0001}))
    rows = _years(probe)
    assert rows[2019]["share_of_total_excess"] == pytest.approx(25.2 / 17.64)
    assert rows[2020]["share_of_total_excess"] == pytest.approx(-10.08 / 17.64)
    assert probe["observed"]["years_the_lead_depends_on"] == [2019]


@pytest.mark.parametrize(
    "edges",
    (
        {2019: -0.0005, 2020: -0.0001, 2021: -0.0005},  # the best year still loses
        {2019: 0.0, 2020: 0.0, 2021: 0.0},  # equal to the comparator
        {2019: 0.0005, 2020: -0.0005, 2021: 0.0},  # gains and losses cancel out
    ),
)
def test_no_lead_is_not_tested_and_states_no_share(edges):
    probe, _ = _probe(_pair(edges))
    assert probe["status"] == "NOT_TESTED"
    assert "no return lead" in probe["reason"]
    for row in _years(probe).values():
        assert row["tested"] and row["return_difference"] is not None
        if max(edges.values()) <= 0:
            assert row["share_of_total_excess"] is None


@pytest.mark.parametrize("volatile_side", ("strategy", "comparator"))
def test_lead_must_survive_as_a_sum_and_compounded(volatile_side):
    # In 2019 one side swings by 2% and the other stays flat. The swings add up to +2.52%,
    # but compounded they lose money, so the two measures disagree about 2019.
    dates, rs, rc = [], [], []
    for i, day in enumerate(_sessions(2019, 252)):
        swing = (0.0201, -0.0199)[i % 2]
        dates.append(day)
        rs.append(swing if volatile_side == "strategy" else 0.0)
        rc.append(swing if volatile_side == "comparator" else 0.0)
    for day in _sessions(2020, 252):
        dates.append(day)
        rs.append(0.001)
        rc.append(0.0)
    sign = 1 if volatile_side == "strategy" else -1
    probe, _ = _probe((dates, rs, rc))
    row = _years(probe)[2020]
    assert row["paired_excess"] == pytest.approx(sign * 0.0252)
    assert row["return_difference"] == pytest.approx(sign * ((1.0201 * 0.9801) ** 126 - 1.0))
    assert row["paired_excess"] * row["return_difference"] < 0
    assert probe["status"] == "WARN" and probe["observed"]["years_the_lead_depends_on"] == [2020]


def test_drawdown_joins_the_sessions_around_the_gap():
    # -10% on the last session of 2019, a full recovery in 2020, -10% on the first of 2021.
    dates, rs, rc = _pair({2019: 0.0, 2020: 0.0, 2021: 0.0}, base=(0.0, 0.0))
    rs[251], rs[252], rs[504] = -0.1, 1.0 / 0.9 - 1.0, -0.1
    rc[251] = -0.05
    observed = _probe((dates, rs, rc))[0]["observed"]
    assert observed["full_sample"]["strategy_max_drawdown"] == pytest.approx(0.10)
    without = {r["year"]: r for r in observed["years"]}[2020]
    assert without["strategy_max_drawdown"] == pytest.approx(0.19)  # 1 - 0.9 * 0.9
    assert without["comparator_max_drawdown"] == pytest.approx(0.05)


# ---------------------------------------------------------------------------
# A lead of exactly the 5 bp cutoff is no lead
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "strategy,comparator,status,lost",
    [
        ((1000.52, 1100.0), (1000.02, 1000.02), "WARN", [2020]),
        ((1000.50, 1100.0), (1000.00, 1000.00), "WARN", [2020]),
        ((1000.52, 1000.52), (1000.02, 1000.02), "NOT_TESTED", []),
        ((1000.53, 1100.0), (1000.02, 1000.02), "PASS", []),
        ((1000.51, 1100.0), (1000.02, 1000.02), "WARN", [2020]),
    ],
)
def test_nav_lead_at_the_cutoff(tmp_path, strategy, comparator, status, lost):
    """NAVs start at 1,000 and stay flat within each year; 1000.52 - 1000.02 is 5 bp of it."""
    pair = _pair({2019: 0.0, 2020: 0.0}, count=126)
    case = _case(tmp_path / "case", pair)
    days = [ANCHOR, *pair[0]]
    for sid, role, (first, second) in (
        ("strategy", "strategy", strategy),
        ("benchmark", "benchmark", comparator),
    ):
        case.add_series(sid, role, days, [1000.0] + [first] * 126 + [second] * 126)
    _, report, _ = fb.run_cli(case.write(), tmp_path / "out")
    probe = fb.probe_of(report, "A7", PROBE)
    assert probe["status"] == status
    assert probe["observed"]["years_the_lead_depends_on"] == lost


@pytest.mark.parametrize("measure", cy.LEAD_MEASURES)
@pytest.mark.parametrize(
    "beyond,lead", ((-1e-9, False), (0.0, False), (1e-15, False), (1e-9, True))
)
def test_full_and_reduced_sample_share_the_cutoff(measure, beyond, lead):
    at = {**dict.fromkeys(cy.LEAD_MEASURES, 0.0), measure: 0.0005 + beyond}
    above = {**dict.fromkeys(cy.LEAD_MEASURES, 0.0), measure: 0.1}
    assert cy._loses_lead(above, {"tested": True, **at}, 0.0005) is not lead
    gone = {"tested": True, **dict.fromkeys(cy.LEAD_MEASURES, 0.0)}
    assert cy._loses_lead(at, gone, 0.0005) is lead
    row = {"year": 2019, **gone}
    assert (cy._verdict(at, [row], [], 0.0005)[0] == "NOT_TESTED") is not lead


# ---------------------------------------------------------------------------
# Not tested is neither passed nor failed
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("left,tested", ((126, True), (125, False)))
def test_minimum_sessions_left(left, tested):
    dates, rs, rc = _pair({2019: 0.0005})
    more = _pair({2020: 0.0005}, count=left)
    probe, _ = _probe(tuple(a + b for a, b in zip((dates, rs, rc), more)))
    row = _years(probe)[2019]
    assert (row["sessions_left"], row["tested"]) == (left, tested)
    assert (row["return_difference"] is None) is not tested
    assert probe["status"] == ("PASS" if tested else "NOT_TESTED")
    assert ("not tested without 2019" in probe["reason"]) is not tested


def test_one_year_only_is_not_tested():
    probe, _ = _probe(_pair({2020: 0.0005}))
    assert probe["status"] == "NOT_TESTED"
    row = _years(probe)[2020]
    assert (row["sessions_left"], row["tested"], row["strategy_max_drawdown"]) == (0, False, None)


def test_a_flagged_year_still_names_the_untested_one():
    dates, rs, rc = _pair({2019: 0.0})
    more = _pair({2020: 0.0005}, count=100)
    probe, _ = _probe(tuple(a + b for a, b in zip((dates, rs, rc), more)))
    assert probe["status"] == "WARN"
    assert "without 2020" in probe["reason"] and "not tested without 2019" in probe["reason"]


def test_unaligned_series_are_not_tested():
    probe, _ = _probe(None)
    assert probe["status"] == "NOT_TESTED" and probe["observed"] is None


# ---------------------------------------------------------------------------
# Whole audit: opt-in, labelled, and without influence on the disposition
# ---------------------------------------------------------------------------


def test_report_with_and_without_the_request(tmp_path):
    pair = _pair(ONE_YEAR_CARRIES_ALL)
    reports, folders = {}, {}
    for name, request in (("without", None), ("with", ("calendar_year",))):
        case = _case(tmp_path / name, pair, request)
        code, reports[name], folders[name] = fb.run_cli(case.write(), tmp_path / f"out-{name}")
        assert code == 0
    before, after = reports["without"], reports["with"]
    probe = fb.probe_of(after, "A7", PROBE)
    assert probe["class"] == "info" and probe["status"] == "WARN"
    assert after["manifest_unknown_fields"] == [] and after["redactions"] == 0

    # leaving out nothing gives the audited metrics
    full = probe["observed"]["full_sample"]
    metrics = {s["series"]: s["metrics"] for s in after["series_validation"] if "series" in s}
    for sid, side in (("strategy", "strategy"), ("benchmark", "comparator")):
        assert full[f"{side}_return"] == pytest.approx(metrics[sid]["total_return"], abs=1e-9)
        assert full[f"{side}_max_drawdown"] == pytest.approx(metrics[sid]["max_drawdown"], abs=1e-9)

    # apart from the new probe and the manifest hash the two reports are equal
    check = _a7(after)
    check["probes"] = [p for p in check["probes"] if p["id"] != PROBE]
    check["notes"] = [n for n in check["notes"] if not n.startswith(PROBE)]
    del check["observed"][PROBE], check["criterion"][PROBE]
    after["manifest"]["sha256"] = before["manifest"]["sha256"]
    assert after == before

    for name in ("audit.md", "audit.html"):
        plain = (folders["without"] / name).read_text(encoding="utf-8")
        text = (folders["with"] / name).read_text(encoding="utf-8")
        assert "Leave one calendar year out" in text and "not a rerun" in text
        assert "Leave one calendar year out" not in plain and "rerun:" not in plain
    markdown = (folders["with"] / "audit.md").read_text(encoding="utf-8")
    assert "| 2020 | 504 | 15.85% | 15.85% | 0.00% | 0.00% | 0.37% | 0.37% | 100.00% |" in markdown
    page = (folders["with"] / "audit.html").read_text(encoding="utf-8")
    assert '<tr data-left-out="2020"><td>2020</td><td>504</td><td>15.85%</td>' in page


def test_complete_evidence_keeps_its_disposition(tmp_path):
    case = sb.shadow_case(tmp_path / "c", claim_over={"required_checks": ["A7"]})
    case.manifest[KEY] = ["calendar_year"]
    code, report, folder = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0 and report["disposition"] == "SHADOW_REVIEW_CANDIDATE"
    assert fb.probe_of(report, "A7", PROBE)["status"] == "NOT_TESTED"
    assert _a7(report)["status"] == "PASS" and report["missing_evidence"] == []
    assert "| 2024 | 0 | not tested |" in (folder / "audit.md").read_text(encoding="utf-8")


def _validated(tmp_path, value):
    case = fb.standard_case(tmp_path / "c")
    case.manifest[KEY] = value
    return am.validate_manifest(case.manifest)


@pytest.mark.parametrize("value", (None, []))
def test_empty_request_runs_nothing(tmp_path, value):
    m = _validated(tmp_path, value)
    assert m[KEY] == [] and m["errors"] == []


@pytest.mark.parametrize(
    "value", ("calendar_year", ["quarter"], [None], [["calendar_year"]], {}, 1)
)
def test_invalid_request_is_a_manifest_error(tmp_path, value):
    m = _validated(tmp_path, value)
    assert m[KEY] == [] and [e["path"] for e in m["errors"]] == [KEY]


def test_repeated_request_runs_once(tmp_path):
    assert _validated(tmp_path, ["calendar_year", "calendar_year"])[KEY] == ["calendar_year"]
