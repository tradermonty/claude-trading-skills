"""Income goal measure uses trailing 12-month windows; a partial period is never a cut."""

from datetime import date

import fixture_builder as fb
import shadow_builder as sb


def _weekdays(start, end):
    out, d = [], start
    while d <= end:
        if d.weekday() < 5:
            out.append(d)
        d = date.fromordinal(d.toordinal() + 1)
    return out


def _income_case(tmp_path, dist_dates, start=date(2023, 3, 1), end=date(2024, 3, 29)):
    claim = fb.base_claim(goal="income")
    claim["period"] = {"start": start.isoformat(), "end": end.isoformat()}
    case = fb.Case(tmp_path / "c", claim, "standard_audit")
    dates = _weekdays(start, end)
    _, rs, rb, _ = sb.make_returns(4, 0.0003, n=len(dates) - 1)
    case.add_series("strategy", "strategy", dates, sb._nav(rs))
    case.add_series("benchmark", "benchmark", dates, sb._nav(rb))
    rows = "".join(f"{d.isoformat()},0.25\n" for d in dist_dates)
    case.add_file("dist", "distributions_csv", "dist.csv", "date,amount_per_unit\n" + rows)
    case.manifest["distributions"] = {"artifact_id": "dist"}
    case.manifest["calendar"] = {"kind": "weekdays", "holidays": []}
    return case


def _measure(tmp_path, case):
    code, report, _ = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0
    return fb.probe_of(report, "A5", "goal_measure")


QUARTERLY = [
    date(2023, 3, 15),
    date(2023, 6, 15),
    date(2023, 9, 15),
    date(2023, 12, 15),
    date(2024, 3, 15),
]


def test_steady_quarterly_distributions_show_no_cut(tmp_path):
    start, end = date(2022, 1, 3), date(2024, 3, 29)
    dists = [
        date(2022, 6, 15),
        date(2022, 9, 15),
        date(2022, 12, 15),
        date(2023, 3, 15),
        *QUARTERLY[1:],
    ]
    probe = _measure(tmp_path, _income_case(tmp_path, dists, start, end))
    assert probe["status"] == "PASS"
    obs = probe["observed"]
    assert obs["cut_count"] == 0
    assert obs["trailing_12m_totals"] == [1.0, 1.0]  # four payments in each full window
    assert obs["window_basis"] == "trailing 12 months ending at the last strategy date"


def test_a_real_cut_between_two_full_windows_is_counted(tmp_path):
    start, end = date(2022, 1, 3), date(2024, 3, 29)
    dists = [date(2022, 6, 15), date(2022, 9, 15), date(2022, 12, 15), date(2023, 3, 15)]
    dists += [date(2023, 9, 15)]  # the latest full window pays 1 instead of 4
    probe = _measure(tmp_path, _income_case(tmp_path, dists, start, end))
    obs = probe["observed"]
    assert obs["cut_count"] >= 1
    assert obs["trailing_12m_totals"][-1] < obs["trailing_12m_totals"][0]


def test_growth_is_between_the_last_two_full_windows(tmp_path):
    start, end = date(2022, 1, 3), date(2024, 3, 29)
    dists = [
        date(2022, 6, 15),
        date(2022, 12, 15),
        date(2023, 6, 15),
        date(2023, 9, 15),
        date(2023, 12, 15),
        date(2024, 3, 15),
    ]
    obs = _measure(tmp_path, _income_case(tmp_path, dists, start, end))["observed"]
    assert obs["trailing_12m_totals"] == [0.5, 1.0]
    assert obs["distribution_growth_last_window"] == 1.0
    assert obs["cut_count"] == 0
