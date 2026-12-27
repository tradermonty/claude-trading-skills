"""Write reproducible research artifacts and a short, unit-aware interpretation."""

import csv
import json
from pathlib import Path
from sys import platform
from tempfile import TemporaryDirectory

from rebound_analysis import HORIZONS
from rebound_input import require

EPISODE_COLUMNS = (
    "episode_id first_signal prior_peak regime signal_days entries add_ons skipped pending "
    "entry_date exit_date recovery_date reset_date recovery_sessions unrecovered exit_censored "
    "auditor_eligible capital_used first_only_net with_addons_net incremental_net same_spend_upfront_net "
    "timing_delta first_fill_net control_date control_entry control_exit control_reason control_net control_delta"
).split()
SIGNAL_COLUMNS = (
    "episode_id signal_date signal_type status reason signal_close reference_date entry_date "
    "entry_close committed_capital"
).split()
WINDOW_COLUMNS = (
    "available_sessions end_date overlap cross_episode_overlap net_return win mfe mae".split()
)


def _csv(path, keys, rows):
    with path.open("x", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=keys, lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _flatten(rows):
    for row in rows:
        yield {
            **row,
            **{f"{key}_{h}": value for h, w in row["forward"].items() for key, value in w.items()},
        }


def _pct(x):
    return "n/a" if x is None else f"{x:.2%}"


def _effect(x):
    return "n/a" if x is None else f"{x * 100:+.2f} pp"


def _paths(stats):
    lines = [
        "## Same capital limit",
        "",
        "Each return and win rate uses only closed episodes. The first-only path funds one tranche. Add-ons use the same tranche size. Timing compares staggered purchases with spending the same realized total at the first fill.",
        "",
        "| Group | Closed / total | First only | With add-ons | Add-on path win rate | Increment | Timing |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name, row in [("All", stats["overall"]), *stats["by_regime"].items()]:
        a, b = row["first_only_net"], row["with_addons_net"]
        lines.append(
            f"| {name} | {b['n']} / {row['n']} | {_pct(a['mean'])} | {_pct(b['mean'])} | "
            f"{_pct(row['win_rate']['mean'])} | {_effect(row['incremental_net']['mean'])} | "
            f"{_effect(row['timing_delta']['mean'])} |"
        )
    overall = stats["overall"]
    extra = overall["incremental_net"]
    control = overall["control_delta"]
    recovery = overall["recovery_sessions"]
    duration = "n/a" if not recovery["n"] else f"{recovery['mean']:.1f}"
    lines.extend(
        [
            "",
            f"Mean time from first signal to recovery was {duration} sessions "
            f"({recovery['n']} recovered). The mean first-fill return minus its matched control "
            f"was {_effect(control['mean'])} ({control['n']} completed pairs).",
        ]
    )
    if extra["influence"]:
        change = extra["influence"]
        lines.extend(
            [
                "",
                f"Incremental return, episode bootstrap 95% interval "
                f"[{_effect(extra['lower'])}, {_effect(extra['upper'])}]. "
                f"Removing the most influential episode `{change['episode_id']}` "
                f"changes the mean increment to {_effect(change['mean_without'])}.",
            ]
        )
    return lines


def summary(report):
    c, rules = report["counts"], report["design"]
    lines = [
        "# Rebound episodes",
        "",
        f"**{c['episodes']} episodes** from {c['signal_days']} signal days. "
        f"{c['entries']} fills including {c['add_ons']} add-ons, {c['skipped']} skipped, {c['pending']} pending.",
        "",
        "| Incomplete exits | Unrecovered | No control | Auditor rows |",
        "|---:|---:|---:|---:|",
        f"| {c['exit_censored']} | {c['unrecovered']} | {c['unmatched']} | {c['auditor_eligible']} |",
        "",
        f"Basis `{rules['price_basis']}`, execution lag {rules['execution_lag']}, "
        f"exit after {rules['exit_sessions']} sessions, {rules['cost_bps']} bps per side. "
        f"Capital limit {rules['capital_limit']}, up to {rules['max_entries']} entries. Seed {rules['seed']}.",
        "",
        *_paths(report["paths"]),
        "",
        "## Forward returns from the lagged close",
        "",
        "Each row uses complete windows only. Overlap counts windows sharing at least one observed return with another signal. Repeats include hypothetical skipped purchases.",
        "",
        "| Signal | Sessions | Windows | Episodes | Overlap | Incomplete | Net | Wins | MFE | MAE |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for group in ("first", "repeat"):
        for h, w in report["forward"][group].items():
            m = w["net_return"]
            lines.append(
                f"| {group} | {h} | {m['n']} | {m['episodes']} | {w['overlapping']} | "
                f"{w['incomplete']} | {_pct(m['mean'])} | {_pct(w['win']['mean'])} | "
                f"{_pct(w['mfe']['mean'])} | {_pct(w['mae']['mean'])} |"
            )
    lines.extend(
        [
            "",
            "## Interpretation",
            "",
            *["- " + line for line in report["notes"]],
            "",
            "Research only. No trade authorization.",
        ]
    )
    return "\n".join(lines) + "\n"


def write_report(report, directory):
    """Publish all five artifacts together, even when a write is interrupted."""
    out = Path(directory)
    require(
        not out.is_symlink() and (not out.exists() or (out.is_dir() and not any(out.iterdir()))),
        "use a new or empty output directory",
    )
    out.parent.mkdir(exist_ok=True, parents=True)
    # Stage on the same filesystem so the rename exposes only complete reports.
    with TemporaryDirectory(dir=out.parent, prefix=".rebound-") as temp:
        staged = Path(temp) / "report"
        staged.mkdir(mode=0o700)
        _write_files(report, staged)
        if platform == "win32" and out.exists():
            # Windows rename requires an absent target. rmdir refuses nonempty paths.
            out.rmdir()
        staged.rename(out)


def _write_files(report, out):
    with (out / "report.json").open("x", encoding="utf-8") as handle:
        json.dump(report, handle, allow_nan=False, indent=2)
        handle.write("\n")
    with (out / "summary.md").open("x", encoding="utf-8") as handle:
        handle.write(summary(report))
    _csv(out / "episodes.csv", EPISODE_COLUMNS, report["episodes"])
    columns = SIGNAL_COLUMNS + [f"{key}_{h}" for h in HORIZONS for key in WINDOW_COLUMNS]
    _csv(out / "signal_map.csv", columns, _flatten(report["signals"]))
    # The auditor interprets exit_date as the day of recovery, in calendar days.
    intervals = (
        {"entry_date": e["entry_date"], "exit_date": e["recovery_date"]}
        for e in report["episodes"]
        if e["auditor_eligible"]
    )
    _csv(out / "auditor_episodes.csv", ["entry_date", "exit_date"], intervals)
