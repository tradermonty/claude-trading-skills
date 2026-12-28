"""Render paired sensitivity data solely from the JSON probe records."""

import auditor_render as render


def _pages(*probes):
    report = {"checks": [{"probes": probes}]}
    return (
        "\n".join(render._md_leave_one_out(report)),
        "\n".join(render._html_leave_one_out(report)),
    )


def test_sensitivity_tables_share_labels_counts_changes_and_escaped_evidence():
    full = dict(
        sessions=252,
        paired_excess=0.19,
        strategy_sharpe=1.234,
        comparator_sharpe=None,
        primary_improvement=0.02,
        meets_minimum=True,
        within_drawdown_limit=True,
    )
    common = dict(
        full_sample=full,
        label="sensitivity on masked returns, not a rerun",
        pair=["strategy", "index"],
        run_id="run-31",
        evidence_refs=[dict(artifact_id="proof", sha256="b" * 64)],
        method="Remove matched dates together.",
        exploratory=True,
        primary_metric="total_return",
        direction="higher_is_better",
        min_worthwhile_improvement=0.01,
        max_drawdown_limit=0.15,
        metric_abs=0.0005,
        minimum_sessions_left=126,
        periods_per_year=252,
    )
    period = dict(start="2022-01-03", end="2022-01-10", sessions_left=247, sessions_removed=5)
    crisis = dict(
        period,
        window='selloff | "><img>',
        within_drawdown_limit=False,
        changes=["drawdown limit breached"],
    )
    ranked = dict(period, k=1, share_of_total_excess=0.72, primary_improvement=-0.03)
    missing = dict(
        k=2, tested=False, sessions_removed=None, sessions_left=None, reason="too few episodes"
    )
    md, page = _pages(
        dict(id="leave_one_stress_window_out", observed=dict(common, windows=[crisis])),
        dict(
            id="leave_top_episodes_out",
            observed=dict(common, top_episode_k=2, prefixes=[ranked, missing]),
        ),
    )
    for text in (md, page):
        for expected in (
            "Exploratory",
            "run-31",
            "proof",
            "b" * 12,
            "1.234",
            "undefined",
            "drawdown limit breached",
            "15.00%",
            "19.00%",
            "72.00%",
            "Top 1",
            "2 ranked episodes cumulatively",
            "2022-01-03",
            "too few episodes",
            "not tested",
        ):
            assert expected in text
        assert "<img" not in text and "b" * 64 not in text and "None" not in text
    assert r"selloff \|" in md and "&quot;&gt;&lt;img&gt;" in page

    missing_probe = dict(
        id="leave_top_episodes_out",
        observed=dict(common, prefixes=[]),
        reason="overlapping episodes",
    )
    for text in _pages(missing_probe):
        assert "overlapping episodes" in text and "19.00%" in text


def test_unavailable_and_legacy_probes_do_not_require_new_fields():
    legacy = dict(
        label="masked returns",
        pair=["A", "B"],
        full_sample={"sessions": 252},
        years=[{"year": 2019}],
    )
    for text in _pages(
        dict(id="leave_one_year_out", observed=legacy),
        dict(id="leave_top_episodes_out", observed=None, reason="no verified episodes"),
    ):
        assert "2019" in text and "no verified episodes" in text
        assert "Strategy Sharpe" not in text
