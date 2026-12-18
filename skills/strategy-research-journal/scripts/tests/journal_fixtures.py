"""Deterministic synthetic journals. The clock is passed to library functions only."""

from __future__ import annotations

import hashlib

import journal_store as store

FIXED_START = "2026-06-01T09:00:00Z"
FAMILY = "momentum-tilt"
HYP = "h-momentum"
BRANCH = "h-trend"


class FakeClock:
    """Advances by a fixed step on every call; always returns UTC seconds."""

    def __init__(self, start=FIXED_START, step=60):
        self.t = _to_seconds(start)
        self.step = step
        self.first = True

    def __call__(self):
        if self.first:
            self.first = False
        else:
            self.t += self.step
        return _fmt(self.t)


def _to_seconds(text):
    from datetime import datetime, timezone

    dt = datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return int(dt.timestamp())


def _fmt(seconds):
    from datetime import datetime, timezone

    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fp(label):
    """A deterministic fingerprint computed at build time (no hex literals in sources)."""
    return {"kind": "sha256", "value": hashlib.sha256(label.encode("utf-8")).hexdigest()}


def ev(etype, payload, event_id=None, **env):
    out = {"type": etype, "payload": payload}
    if event_id:
        out["event_id"] = event_id
    out.update(env)
    return out


def content(objective="cagr", direction="higher_is_better", budget=12, holdout="ho-2022"):
    return {
        "hypothesis": "Cross-sectional momentum tilts outperform an equal-weight basket",
        "mechanism": "Slow information diffusion keeps winners winning for several months",
        "falsifier": "No excess return versus the basket across the 2015-2021 sample",
        "objective": {"primary_metric": objective, "direction": direction},
        "comparator": "equal-weight basket",
        "evaluation_protocol": {
            "validation_scheme": "single holdout",
            "selection_rule": "best primary metric on the sample",
            "holdout_id": holdout,
            "cost_model": "10 bp per side",
        },
        "data": {
            "universe": "synthetic universe",
            "dataset_label": "synthetic-panel-v1",
            "period": {"start": "2015-01-01", "end": "2021-12-31"},
        },
        "search": {
            "trial_budget": budget,
            "trial_definition": "one parameter cell",
            "planned_grid": {"lookback": [25, 30, 35], "top_n": [10, 20]},
        },
        "stop_criteria": ["stop when the budget is exhausted"],
    }


def declarations():
    return [
        ev(
            "family_declared",
            {"family_id": FAMILY, "name": "Momentum tilt", "mechanism": "price momentum"},
            "ev-family",
            occurred_at="2026-05-02",
        ),
        ev(
            "history_scope_declared",
            {
                "family_id": FAMILY,
                "trials_completeness": "complete",
                "holdout_access_completeness": "complete",
                "covers_since": "2015-01-01",
            },
            "ev-scope",
            occurred_at="2026-05-02",
        ),
        ev(
            "hypothesis_declared",
            {"hypothesis_id": HYP, "family_id": FAMILY, "name": "Momentum hypothesis"},
            "ev-hyp",
            occurred_at="2026-05-02",
        ),
        ev(
            "holdout_declared",
            {
                "holdout_id": "ho-2022",
                "family_id": FAMILY,
                "hypothesis_id": HYP,
                "role": "holdout",
                "period": {"start": "2022-01-01", "end": "2023-12-31"},
            },
            "ev-ho-2022",
            occurred_at="2026-05-02",
        ),
        ev(
            "revision_declared",
            {"revision_id": "r1", "hypothesis_id": HYP, "content": content()},
            "ev-r1",
            occurred_at="2026-05-02",
        ),
        ev(
            "alias_added",
            {"target_id": FAMILY, "alias": "trend-tilt"},
            "ev-alias",
            occurred_at="2026-05-03",
        ),
    ]


def trial_and_run(i, sharpe=None, status="scored", day=4):
    tid = f"t{i:02d}"
    params = {"lookback": 20 + 5 * i, "top_n": 10 + i}
    period = {"start": "2015-01-01", "end": "2021-12-31"}
    occurred = f"2026-05-{day + (i % 20):02d}"
    out = [
        ev(
            "trial_registered",
            {
                "trial_id": tid,
                "revision_id": "r1",
                "params": params,
                "origin": "grid_cell",
                "data_period": period,
                "data_fingerprint": fp("panel-v1"),
            },
            "ev-" + tid,
            occurred_at=occurred,
        ),
        ev(
            "run_recorded",
            {
                "run_id": f"BT-2026.05:r{i}",
                "trial_id": tid,
                "status": status,
                "metrics": {"cagr": 0.05 + i / 100.0, "max_drawdown": 0.30 - i / 100.0},
                "sharpe": {
                    "value": sharpe if sharpe is not None else 0.4 + i / 20.0,
                    "unit": "annualized",
                    "periods_per_year": 252,
                },
                "strategy_version": f"v1.{i}",
                "ticket_id": f"TKT-{100 + i}",
                "code_fingerprint": {"kind": "git_commit", "value": f"c{i}"},
                "data_period": period,
                "data_fingerprint": fp("panel-v1"),
            },
            f"ev-run-{i}",
            occurred_at=occurred,
        ),
    ]
    return out


REJECTIONS = (
    ("t01", "costs"),
    ("t02", "costs"),
    ("t03", "costs"),
    ("t04", "no_benefit"),
    ("t05", "no_benefit"),
    ("t06", "risk"),
    ("t08", "risk"),
    ("t09", "redundancy"),
    ("t10", "inconclusive"),
)


def ten_variant():
    """Ten measured variants, a replay, nine rejections, a hypothesis revision after a holdout view."""
    events = declarations()
    for i in range(1, 11):
        events.extend(trial_and_run(i))
    events.append(
        ev(
            "holdout_viewed",
            {
                "view_id": "v1",
                "holdout_id": "ho-2022",
                "purpose": "final_evaluation",
                "hypothesis_id": HYP,
            },
            "ev-view-v1",
            occurred_at="2026-05-26",
        )
    )
    revised = content(objective="max_drawdown", direction="lower_is_better")
    events.append(
        ev(
            "revision_declared",
            {
                "revision_id": "r2",
                "hypothesis_id": HYP,
                "parent_revision_id": "r1",
                "content": revised,
                "change": {
                    "reason": "Drawdown matters more than return after the holdout view",
                    "triggering_event_ids": ["ev-view-v1"],
                    "affected_trial_ids": [f"t{i:02d}" for i in range(1, 11)],
                    "declared_kinds": ["objective"],
                },
            },
            "ev-r2",
            occurred_at="2026-05-27",
        )
    )
    base_run = trial_and_run(7)[1]["payload"]
    replay = dict(base_run)
    replay["run_id"] = "BT-2026.05:r7b"
    replay["replay_of_run_id"] = "BT-2026.05:r7"
    events.append(ev("run_recorded", replay, "ev-run-7b", occurred_at="2026-05-28"))
    events.append(
        ev(
            "selection_made",
            {
                "selection_id": "s1",
                "family_id": FAMILY,
                "hypothesis_id": HYP,
                "selected_trial_id": "t07",
                "selected_run_id": "BT-2026.05:r7",
                "selection_rule": "lowest max drawdown among scored variants",
                "candidate_trial_ids": [f"t{i:02d}" for i in range(1, 11)],
            },
            "ev-sel-s1",
            occurred_at="2026-05-29",
        )
    )
    for tid, category in REJECTIONS:
        events.append(
            ev(
                "variant_rejected",
                {
                    "rejection_id": f"rej-{tid}",
                    "scope": "variant",
                    "target_ids": [tid],
                    "category": category,
                    "reason": f"Rejected on {category} grounds in the sample",
                    "reopen_criteria": [f"Reconsider if {category} changes materially"],
                },
                f"ev-rej-{tid}",
                occurred_at="2026-05-30",
            )
        )
    events.extend(branch_events())
    return events


def branch_events():
    return [
        ev(
            "hypothesis_declared",
            {
                "hypothesis_id": BRANCH,
                "family_id": FAMILY,
                "name": "Trend tilt branch",
                "parent_hypothesis_id": HYP,
            },
            "ev-trend",
            occurred_at="2026-05-31",
        ),
        ev(
            "holdout_declared",
            {
                "holdout_id": "ho-2023",
                "family_id": FAMILY,
                "hypothesis_id": BRANCH,
                "role": "holdout",
                "period": {"start": "2023-07-01", "end": "2024-06-30"},
            },
            "ev-ho-2023",
            occurred_at="2026-05-31",
        ),
        ev(
            "revision_declared",
            {
                "revision_id": "r-trend-1",
                "hypothesis_id": BRANCH,
                "content": content(holdout="ho-2023"),
            },
            "ev-r-trend-1",
            occurred_at="2026-05-31",
        ),
    ]


def make_journal(path, events=None, clock=None, journal_id="jr-demo", one_by_one=True):
    """Create a journal at ``path`` and append events (contemporaneous)."""
    clock = clock or FakeClock()
    store.init_journal(str(path), journal_id, "Synthetic research journal", clock=clock)
    events = ten_variant() if events is None else events
    if one_by_one:
        for item in events:
            store.write_events(str(path), [item], capture="contemporaneous", clock=clock)
    else:
        store.write_events(str(path), events, capture="contemporaneous", clock=clock)
    return clock
