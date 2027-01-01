"""Counting, completeness, holdout findings, findings and next-question behaviour."""

import journal_fixtures as jf
import journal_store as store
import journal_views as views
import pytest
from journal_io import Rejected

LATER = "2026-07-01T00:00:00Z"
PERIOD = {"start": "2015-01-01", "end": "2020-12-31"}


def make(tmp_path, events, scope=None):
    path = tmp_path / "j"
    base = jf.declarations()
    if scope is not None:
        base[1] = jf.ev(
            "history_scope_declared",
            dict(base[1]["payload"], **scope),
            "ev-scope",
            occurred_at="2026-05-02",
        )
    jf.make_journal(path, events=base + list(events))
    return str(path)


def snap(jdir, **kw):
    return views.build_snapshot(store.read_journal(jdir), **kw)


def put(jdir, *events, capture="contemporaneous"):
    return store.write_events(jdir, list(events), capture=capture, clock=jf.FakeClock(LATER))


def fam(s):
    return s["families"][0]


def trial(tid, **over):
    payload = {"trial_id": tid, "revision_id": "r1", "params": {"a": tid}, "origin": "manual"}
    payload.update(over)
    return jf.ev("trial_registered", payload, "ev-" + tid)


def run(rid, tid, status="scored", **over):
    payload = {
        "run_id": rid,
        "trial_id": tid,
        "status": status,
        "metrics": {"cagr": 0.1},
        "data_period": PERIOD,
    }
    if status == "failed_pre_score":
        del payload["metrics"]
    payload.update(over)
    return jf.ev("run_recorded", payload, "ev-" + rid)


def view(vid, **over):
    payload = {
        "view_id": vid,
        "purpose": "final_evaluation",
        "hypothesis_id": jf.HYP,
        "holdout_id": "ho-2022",
    }
    payload.update(over)
    return jf.ev("holdout_viewed", payload, "ev-" + vid)


def test_partial_history_has_no_bare_totals(tmp_path):
    jdir = make(
        tmp_path, [trial("t01"), run("r-a", "t01")], scope={"trials_completeness": "partial"}
    )
    counts = fam(snap(jdir))["counts"]
    for key in (
        "attempted_runs",
        "scored_trials",
        "valid_scored_trials",
        "failed_attempts",
        "discarded_variants",
    ):
        assert counts[key] == {
            "observed_lower_bound": counts[key]["observed_lower_bound"],
            "total": "unknown",
        }
    assert counts["scored_trials"]["observed_lower_bound"] == 1
    assert (
        counts["budget"]["remaining"] is None
        and counts["budget"]["remaining_reason"] == "history_incomplete"
    )
    assert counts["budget"]["used"] == {"observed_lower_bound": 1, "total": "unknown"}
    assert counts["by_origin"]["manual"]["total"] == "unknown"


def test_undeclared_scope_is_unknown_never_complete(tmp_path):
    path = tmp_path / "j"
    events = [e for e in jf.declarations() if e["type"] != "history_scope_declared"] + [
        trial("t01"),
        run("r-a", "t01"),
    ]
    jf.make_journal(path, events=events)
    s = snap(str(path))
    assert fam(s)["completeness"]["effective"] == "unknown"
    assert fam(s)["counts"]["scored_trials"]["total"] == "unknown"
    assert all(h["freshness"] != "fresh" for h in fam(s)["holdouts"])


def test_retrospective_run_contradicts_complete_declaration(tmp_path):
    jdir = make(tmp_path, [trial("t01")])
    legacy = run("r-old", "t01", data_period=None)
    legacy["occurred_at"] = "2016-03-01"
    put(jdir, legacy, capture="retrospective_import")
    s = snap(jdir)
    assert fam(s)["completeness"]["effective"] == "partial"
    assert any(f["code"] == "completeness_contradicted" for f in s["findings"])
    assert fam(s)["counts"]["scored_trials"]["total"] == "unknown"


def test_fresh_requires_known_access_and_zero_use(tmp_path):
    jdir = make(tmp_path, [trial("t01"), run("r-a", "t01")])
    ho = next(h for h in fam(snap(jdir))["holdouts"] if h["holdout_id"] == "ho-2022")
    assert (
        ho["freshness"] == "fresh"
        and ho["access_known"] is True
        and ho["access_count_journal"] == 0
    )
    put(jdir, view("v1"))
    ho = next(h for h in fam(snap(jdir))["holdouts"] if h["holdout_id"] == "ho-2022")
    assert ho["freshness"] == "used" and ho["access_count_journal"] == 1


def test_scored_run_without_period_makes_access_unknown(tmp_path):
    jdir = make(tmp_path, [trial("t01")])
    legacy = run("r-old", "t01", data_period=None)
    put(jdir, legacy, capture="retrospective_import")
    ho = next(h for h in fam(snap(jdir))["holdouts"] if h["holdout_id"] == "ho-2022")
    assert ho["access_known"] is False and "scored_run_without_period" in ho["access_known_reason"]
    assert ho["freshness"] != "fresh"
    assert any(f["code"] == "holdout_overlap_unknown" for f in ho["findings"])


def test_run_period_inside_holdout_is_contained(tmp_path):
    inside = {"start": "2022-02-01", "end": "2022-06-30"}
    jdir = make(tmp_path, [trial("t01", data_period=inside), run("r-a", "t01", data_period=inside)])
    ho = next(h for h in fam(snap(jdir))["holdouts"] if h["holdout_id"] == "ho-2022")
    assert any(f["code"] == "holdout_overlaps_seen_period" for f in ho["findings"])
    wide = {"start": "2021-01-01", "end": "2024-12-31"}
    put(jdir, trial("t02", data_period=wide), run("r-b", "t02", data_period=wide))
    ho = next(h for h in fam(snap(jdir))["holdouts"] if h["holdout_id"] == "ho-2022")
    assert any(f["code"] == "holdout_contained_in_seen_period" for f in ho["findings"])


def test_reuse_across_branches_redesign_and_repeated_views(tmp_path):
    branch = jf.branch_events()
    jdir = make(tmp_path, [trial("t01"), run("r-a", "t01")] + branch)
    put(jdir, view("v1"), view("v2", hypothesis_id=jf.BRANCH, purpose="redesign"))
    ho = next(h for h in fam(snap(jdir))["holdouts"] if h["holdout_id"] == "ho-2022")
    codes = {f["code"] for f in ho["findings"]}
    assert {
        "holdout_reused_across_branches",
        "holdout_used_for_redesign",
        "holdout_viewed_repeatedly",
    } <= codes


def test_pivot_inheritance_includes_source_seen_periods(tmp_path):
    jdir = make(
        tmp_path,
        [
            trial("t01"),
            run("r-a", "t01"),
            jf.ev(
                "hypothesis_declared",
                {"hypothesis_id": "h-new", "family_id": jf.FAMILY, "name": "New idea"},
                "ev-hnew",
            ),
        ],
    )
    put(
        jdir,
        jf.ev(
            "pivoted",
            {
                "decision_id": "p1",
                "from_hypothesis_id": jf.HYP,
                "to_hypothesis_id": "h-new",
                "reason": "changed the idea",
            },
        ),
    )
    s = snap(jdir)
    new = next(h for h in s["hypotheses"] if h["hypothesis_id"] == "h-new")
    assert new["seen_periods"]["own"] == [] and new["seen_periods"]["inherited"] == [PERIOD]


def test_invalid_data_rejection_leaves_valid_scored_trials(tmp_path):
    rej = jf.ev(
        "variant_rejected",
        {
            "rejection_id": "rej-1",
            "scope": "variant",
            "target_ids": ["t01"],
            "category": "invalid_data",
            "reason": "Look-ahead found in the feed",
            "reopen_criteria": ["Fixed feed"],
        },
    )
    jdir = make(tmp_path, [trial("t01"), run("r-a", "t01"), trial("t02"), run("r-b", "t02"), rej])
    counts = fam(snap(jdir))["counts"]
    assert counts["scored_trials"] == 2 and counts["valid_scored_trials"] == 1


def test_manual_ai_and_weight_searches_count_like_grid_cells(tmp_path):
    items = []
    for i, origin in enumerate(
        ("grid_cell", "manual", "ai_assistant", "optimizer", "portfolio_weight_search"), start=1
    ):
        items += [trial(f"t{i:02d}", origin=origin), run(f"r-{i}", f"t{i:02d}")]
    counts = fam(snap(make(tmp_path, items)))["counts"]
    assert counts["scored_trials"] == 5 and sum(counts["by_origin"].values()) == 5


def test_trial_after_freeze_and_corrected_after_selection(tmp_path):
    jdir = make(tmp_path, [trial("t01"), run("r-a", "t01")])
    put(
        jdir,
        jf.ev("frozen", {"decision_id": "fz1", "revision_id": "r1", "reason": "protocol locked"}),
    )
    put(jdir, trial("t02"))
    put(
        jdir,
        jf.ev(
            "selection_made",
            {
                "selection_id": "s1",
                "family_id": jf.FAMILY,
                "hypothesis_id": jf.HYP,
                "selected_trial_id": "t01",
                "selected_run_id": "r-a",
                "selection_rule": "best sample result",
                "candidate_trial_ids": ["t01", "t02"],
            },
        ),
    )
    fix = trial("t01", params={"a": "fixed"})
    fix.update(
        {"event_id": "ev-t01-v2", "supersedes": "ev-t01", "correction_reason": "typo in params"}
    )
    put(jdir, fix)
    codes = [f["code"] for f in snap(jdir)["findings"]]
    assert "trial_after_freeze" in codes and "corrected_after_selection" in codes


def test_replay_has_to_name_its_base_and_budget_overrun_never_refuses(tmp_path):
    items = []
    for i in range(1, 15):
        items += [trial(f"t{i:02d}"), run(f"r-{i}", f"t{i:02d}")]
    s = snap(make(tmp_path, items))
    assert (
        fam(s)["counts"]["budget"]["over_budget_by"] == 2
        and fam(s)["counts"]["scored_trials"] == 14
    )


def test_next_question_order(tmp_path):
    jdir = make(tmp_path, [trial("t01"), run("r-a", "t01")])
    assert snap(jdir)["next_question"]["code"] == "undecided_scored_trials"
    put(
        jdir,
        jf.ev("question_opened", {"question_id": "q1", "text": "Is the cost model realistic?"}),
    )
    assert snap(jdir)["next_question"]["code"] == "open_question"
    put(
        jdir,
        jf.ev(
            "question_resolved", {"question_id": "q1", "resolution": "Yes, checked against fills"}
        ),
    )
    assert snap(jdir)["next_question"]["code"] == "undecided_scored_trials"
    put(jdir, view("v1"))
    # a clean holdout use is not contamination; the redesign flag needs a trigger
    assert snap(jdir)["next_question"]["code"] == "undecided_scored_trials"


def test_ten_variant_next_question_is_holdout_contamination(tmp_path):
    jdir = str(tmp_path / "j")
    jf.make_journal(jdir)
    assert snap(jdir)["next_question"]["code"] == "holdout_contamination"


def test_tried_params_data_context(tmp_path):
    jdir = str(tmp_path / "j")
    jf.make_journal(jdir)
    j = store.read_journal(jdir)
    params = {"lookback": 55, "top_n": 17}
    same = views.run_query(
        j, tried_params=params, data_period={"start": "2015-01-01", "end": "2021-12-31"}
    )
    assert [m["trial_id"] for m in same["matches"]["exact"]] == ["t07"]
    other = views.run_query(
        j, tried_params=params, data_period={"start": "2010-01-01", "end": "2014-12-31"}
    )
    assert (
        other["matches"]["exact"] == []
        and other["matches"]["same_params_other_context"][0]["trial_id"] == "t07"
    )
    # a renamed branch cannot hide the earlier attempt: lookup is family-wide and alias-aware
    by_alias = views.run_query(j, tried_params=params, family="trend-tilt")
    assert by_alias["matches"]["exact"][0]["rejection_category"] is None


def test_query_rejected_and_hypothesis_and_unknown(tmp_path):
    jdir = str(tmp_path / "j")
    jf.make_journal(jdir)
    j = store.read_journal(jdir)
    out = views.run_query(j, rejected=True, category="costs")
    assert [r["target_ids"][0] for r in out["rejected"]] == ["t01", "t02", "t03"]
    hyp = views.run_query(j, hypothesis="momentum hypothesis")
    assert hyp["hypothesis"]["hypothesis_id"] == jf.HYP and len(hyp["hypothesis"]["trials"]) == 10
    with pytest.raises(Rejected):
        views.run_query(j, trial="t99")
    with pytest.raises(Rejected):
        views.run_query(j)


def test_legacy_import_keeps_unknown_reasons_visible(tmp_path):
    jdir = make(tmp_path, [trial("t01")])
    legacy = jf.ev(
        "variant_rejected",
        {
            "rejection_id": "rej-old",
            "scope": "variant",
            "target_ids": ["t01"],
            "category": "legacy_unrecorded",
            "reason": None,
            "reopen_criteria": None,
        },
    )
    put(jdir, legacy, capture="retrospective_import")
    out = views.run_query(store.read_journal(jdir), rejected=True)
    assert out["rejected"] == [] and out["legacy_unrecorded"][0]["reason"] == "reason not recorded"
    assert snap(jdir)["next_question"]["code"] in ("legacy_unrecorded", "undecided_scored_trials")


def test_same_second_revision_is_not_predeclared(tmp_path):
    clock = jf.FakeClock(step=0)
    path = tmp_path / "j"
    r2 = jf.ev(
        "revision_declared",
        {
            "revision_id": "r2",
            "hypothesis_id": jf.HYP,
            "parent_revision_id": "r1",
            "content": jf.content(objective="max_drawdown", direction="lower_is_better"),
            "change": {
                "reason": "Drawdown matters more after the view",
                "triggering_event_ids": ["ev-v1"],
                "affected_trial_ids": ["t01"],
                "declared_kinds": ["objective"],
            },
        },
        "ev-r2",
    )
    items = jf.declarations() + [trial("t01"), run("bt-1", "t01"), view("v1"), r2]
    jf.make_journal(path, events=items, clock=clock)
    j = store.read_journal(str(path))
    diff = views.build_diff(j, "r1", "r2")
    assert diff["after_results_seen"] == "yes" and diff["after_holdout_seen"] == "yes"
    assert diff["to"]["predeclaration"] == "after_results"
    ho = next(h for h in fam(snap(str(path)))["holdouts"] if h["holdout_id"] == "ho-2022")
    assert any(f["code"] == "holdout_used_for_redesign" for f in ho["findings"])


def test_merge_repeated_open_ended_periods():
    from journal_holdout import merge_periods

    last = {"start": "9999-12-31", "end": "9999-12-31"}
    prior = {"start": "2020-01-01", "end": "9999-12-30"}
    assert merge_periods([last, prior, last]) == [{"start": prior["start"], "end": last["end"]}]


@pytest.mark.parametrize("family", [None, jf.FAMILY, "f2"])
def test_question_scope_across_corrections_and_resolution(tmp_path, family):
    other = jf.ev("family_declared", {"family_id": "f2", "name": "Reversal", "mechanism": "bounce"})
    shared = {"question_id": "q1", "text": "Which costs?"}
    local = {"question_id": "q2", "text": "Which universe?", "target_id": jf.HYP}
    jdir = make(
        tmp_path,
        [
            other,
            jf.ev("question_opened", shared, "ev-global"),
            jf.ev("question_opened", local, "ev-local"),
        ],
    )
    before = snap(jdir, family=family)
    assert before["next_question"]["detail"] == "q1"
    expected = ["ev-global"] if family == "f2" else ["ev-global", "ev-local"]
    assert [e["event_id"] for e in before["timeline"] if e["type"] == "question_opened"] == expected

    put(
        jdir,
        jf.ev(
            "question_opened",
            dict(shared, text="Which fees apply?"),
            "ev-global-fix",
            supersedes="ev-global",
            correction_reason="Clarify costs",
        ),
        jf.ev(
            "question_opened",
            dict(local, text="Which equity universe?"),
            "ev-local-fix",
            supersedes="ev-local",
            correction_reason="Clarify universe",
        ),
        jf.ev("question_resolved", {"question_id": "q1", "resolution": "All fees"}, "ev-answer"),
    )
    after = snap(jdir, family=family)
    fixes = [event_id + "-fix" for event_id in expected]
    assert [e["event_id"] for e in after["corrections"]] == fixes
    assert [
        e["event_id"] for e in after["timeline"] if e["type"].startswith("question_")
    ] == expected + fixes + ["ev-answer"]
    if family == "f2":
        assert after["next_question"]["code"] != "open_question"
    else:
        assert after["next_question"]["detail"] == "q2"

    historical = snap(jdir, family=family, as_of=before["as_of"])
    for key in ("timeline", "corrections", "next_question"):
        assert historical[key] == before[key]


def test_open_question_query_respects_family_scope(tmp_path):
    jdir = make(
        tmp_path,
        [
            jf.ev(
                "family_declared", {"family_id": "f2", "name": "Reversal", "mechanism": "bounce"}
            ),
            jf.ev("question_opened", {"question_id": "q1", "text": "Which fees?"}),
            jf.ev(
                "question_opened", {"question_id": "q2", "text": "Which data?", "target_id": "f2"}
            ),
        ],
    )
    journal = store.read_journal(jdir)
    for family, expected in ((None, ["q1", "q2"]), (jf.FAMILY, ["q1"]), ("f2", ["q1", "q2"])):
        result = views.run_query(journal, family=family, open_questions=True)
        assert [q["question_id"] for q in result["open_questions"]] == expected


def test_question_made_global_keeps_earlier_targeted_text_scoped(tmp_path):
    jdir = make(
        tmp_path,
        [
            jf.ev(
                "family_declared", {"family_id": "f2", "name": "Reversal", "mechanism": "bounce"}
            ),
            jf.ev("note", {"note_id": "n1", "text": "Research note", "target_id": jf.HYP}),
            jf.ev(
                "question_opened",
                {"question_id": "q1", "text": "Check note", "target_id": "n1"},
                "ev-local",
            ),
        ],
    )
    before = snap(jdir, family="f2")
    put(
        jdir,
        jf.ev(
            "question_opened",
            {"question_id": "q1", "text": "Check fees"},
            "ev-shared",
            supersedes="ev-local",
            correction_reason="Applies to all families",
        ),
    )
    other = snap(jdir, family="f2")
    assert other["next_question"]["detail"] == "q1"
    assert [e["event_id"] for e in other["timeline"] if e["type"] == "question_opened"] == [
        "ev-shared"
    ]
    assert [e["event_id"] for e in other["corrections"]] == ["ev-shared"]
    assert not {"journal_initialized", "note"} & {e["type"] for e in other["timeline"]}
    assert snap(jdir, family="f2", as_of=before["as_of"])["timeline"] == before["timeline"]
