"""Regenerate the committed examples with the real CLI.

Usage: python3 skills/trading-strategy-auditor/scripts/tests/build_examples.py
Inputs are synthetic and seeded. The expected outputs come from audit.py itself.
"""

from __future__ import annotations

import base64
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import audit  # noqa: E402
import auditor_pipeline as audit_pipeline  # noqa: E402
import fixture_builder as fb  # noqa: E402
import shadow_builder as sb  # noqa: E402

EXAMPLES = HERE.parent.parent / "assets" / "examples"
# A 1x1 transparent PNG used as a stand-in for a result screenshot.
PNG_B64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="


def _claim(**over):
    claim = fb.base_claim()
    claim["strategy"] = {"name": "Synthetic Timing Demo", "version": "1.0.0"}
    claim["universe"]["name"] = "SYNTH-ETF"
    claim.update(over)
    return claim


def build_quick_review(dest: Path):
    claim = _claim(
        reported_metrics=[
            {
                "metric": "cagr",
                "value": 0.85,
                "decimals": 2,
                "source_artifact": "shot",
                "convention": None,
            }
        ]
    )
    case = fb.Case(dest, claim, mode="quick_review")
    case.manifest["calendar"] = None
    case.add_file("shot", "screenshot", "result.png", base64.b64decode(PNG_B64))
    (dest / "summary.txt").write_text(
        "Synthetic example. A screenshot reports an 85% CAGR for a timing model. "
        "No dated NAV, fills, trial history or controls were supplied.\n"
    )
    return case


def build_standard_hold(dest: Path):
    """A full standard audit whose reported figures reproduce.

    The claim period is 364 days, so the CAGR is not tested and the reported CAGR is compared
    with the cumulative return instead (plan 3.4); both are reported here and both reproduce.
    """
    case = fb.standard_case(dest, claim_over=_claim())
    first = audit_pipeline.run_audit(case.write())
    metrics = first["series_validation"][0]["metrics"]
    total = round(metrics["total_return"], 4)
    case.manifest["claim"]["reported_metrics"] = [
        {
            "metric": "total_return",
            "value": total,
            "decimals": 4,
            "source_artifact": "art-strategy",
            "convention": {"basis": "nav_end_over_anchor", "period": "claim_period"},
        },
        {
            "metric": "cagr",
            "value": total,
            "decimals": 4,
            "source_artifact": "art-strategy",
            "convention": {"day_count": "act_365_25", "period": "claim_period"},
        },
        {
            "metric": "max_drawdown",
            "value": round(metrics["max_drawdown"], 4),
            "decimals": 4,
            "source_artifact": "art-strategy",
            "convention": {"basis": "nav_peak_to_trough", "peak_includes_anchor": True},
        },
    ]
    return case


def build_stopping_rule_archive(dest: Path):
    claim = _claim(
        risk_limits={"max_drawdown": 0.01},
        decision_criteria={
            "min_worthwhile_improvement": 0.01,
            "stop_rules": [{"kind": "risk_limit_breached"}],
        },
    )
    return fb.standard_case(dest, claim_over=claim)


def build_standard_positive(dest: Path):
    """Complete synthetic evidence: the only case that reaches SHADOW_REVIEW_CANDIDATE."""
    over = {
        "strategy": {"name": "Synthetic Timing Demo", "version": "1.0.0"},
    }
    return sb.shadow_case(dest, claim_over=over)


def build_illustrative_timing_hold(dest: Path):
    """The issue's illustration: a timing model against full equity and a 70% control."""
    return sb.timing_case(dest)


BUILDERS = {
    "quick-review": build_quick_review,
    "standard-hold": build_standard_hold,
    "stopping-rule-archive": build_stopping_rule_archive,
    "illustrative-timing-hold": build_illustrative_timing_hold,
    "standard-positive": build_standard_positive,
}


def main(target: Path = EXAMPLES):
    for name, builder in BUILDERS.items():
        dest = target / name
        if dest.exists():
            shutil.rmtree(dest)
        case = builder(dest)
        manifest = case.write()
        with tempfile.TemporaryDirectory() as tmp:
            code = audit.main(["--manifest", str(manifest), "--output-dir", tmp])
            assert code == 0
            produced = next(Path(tmp).glob("trading_strategy_audit_*"))
            expected = dest / "expected"
            expected.mkdir()
            for fname in ("audit.json", "audit.md", "audit.html"):
                shutil.copyfile(produced / fname, expected / fname)


if __name__ == "__main__":
    main()
