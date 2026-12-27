from io import StringIO

import pytest

from scripts.pilot_summary import FIELDS, summarize

DONE = "1,15,1,none,2,1,1,3,2,0,0,1,0,1\n"
DROP = "1,5,0,setup,1,0,0,0,0,0,0,0,0,0\n"


def cohort(rows):
    return StringIO(",".join(FIELDS) + "\n" + rows)


def test_cohort():
    report = summarize(cohort(DONE * 10 + DROP + "0,discarded\n"))
    assert report["participants"] == 11
    assert report["completion_rate"] == report["retention_rate_day30"] == 10 / 11
    assert report["drop_off"]["setup"] == 1
    assert report["median_setup_minutes_completed"] == 15
    assert report["rates"] == {
        "recovered": 10 / 21,
        "journal_done": 2 / 3,
        "checks_done": None,
        "overrides": 0,
    }
    assert report["counts"]["rule_changes"] == 10


@pytest.mark.parametrize(
    "bad",
    [
        DONE * 9 + DROP,
        DONE * 10 + "1,5\n",
        DONE * 10 + DROP.replace("setup", "name"),
        DONE * 10 + DONE.replace("2,1,1", "2,3,1"),
        DONE * 10 + DONE.replace("15", "-1"),
        DONE * 10 + DONE.replace("none", "run"),
    ],
)
def test_reject_invalid_cohort(bad):
    with pytest.raises(ValueError):
        summarize(cohort(bad))


NO_REPLY = "1,15,1,none,2,1," + ",".join([""] * 8) + "\n"


def test_followup_nonresponse_preserves_initial_results():
    report = summarize(cohort(DONE * 9 + NO_REPLY + DROP + "0,discarded\n"))
    assert report["participants"] == 11
    assert report["completed"] == 10
    assert report["completion_rate"] == 10 / 11
    assert report["drop_off"]["setup"] == 1
    assert report["rates"]["recovered"] == 10 / 21
    assert report["day30_respondents"] == 10
    assert report["day30_nonresponses"] == 1
    assert report["retention_rate_day30"] == 9 / 10
    assert report["counts"]["rule_changes"] == 9
    assert report["rates"]["journal_done"] == 2 / 3


def test_no_followup_is_distinct_from_observed_zero():
    missing = summarize(cohort(NO_REPLY * 10))
    assert missing["day30_respondents"] == 0
    assert missing["day30_nonresponses"] == 10
    assert missing["retention_rate_day30"] is None
    assert all(missing["counts"][field] is None for field in FIELDS[6:])
    assert missing["rates"]["overrides"] is None
    observed = summarize(cohort(NO_REPLY * 10 + DROP))
    assert observed["retention_rate_day30"] == 0
    assert observed["counts"]["breaches"] == 0


@pytest.mark.parametrize(
    "row", [NO_REPLY.rstrip("\n")[:-1] + "\n", NO_REPLY.replace(",,,,", ",1,,,", 1)]
)
def test_reject_truncated_or_partial_followup(row):
    with pytest.raises(ValueError):
        summarize(cohort(DONE * 10 + row))
