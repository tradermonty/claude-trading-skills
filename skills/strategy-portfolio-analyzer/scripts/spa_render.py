"""Markdown rendering of the report. Every user-supplied string is escaped; no raw HTML is emitted."""

from __future__ import annotations

import re

import spa_summary as SM

_CONTROL = re.compile(r"[\r\n\t]+")


def escape_cell(text):
    """Make text safe inside a Markdown table cell or list item."""
    if text is None:
        return ""
    out = _CONTROL.sub(" ", str(text))
    out = out.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    out = out.replace("|", "\\|").replace("`", "'")
    return _links(out)


def _links(text, chars="[]()"):
    """Escape brackets (and parentheses) so user text can never form a Markdown link or image."""
    for ch in chars:
        text = text.replace(ch, "\\" + ch)
    return text


def plain(text):
    """Escape generated text (numbers, validated IDs) for a list item: keeps '->' readable."""
    out = _CONTROL.sub(" ", str(text)).replace("&", "&amp;").replace("<", "&lt;")
    return _links(out.replace("|", "\\|").replace("`", "'"), "[]")


def pct(x):
    return "n/a" if x is None else "%.1f%%" % (x * 100.0 + 0.0)


def _num(x, digits=2):
    return "n/a" if x is None else ("%." + str(digits) + "f") % x


def _section(title, items):
    lines = ["## " + title, ""]
    if not items:
        lines.append("- none")
    for item in items:
        lines.append("- " + plain(item["text"] if isinstance(item, dict) else item))
    lines.append("")
    return lines


def _lead(report):
    s = report["summary"]
    out = []
    out += _section("What changed", s["what_changed"])
    out += _section("What overlaps", s["what_overlaps"])
    out += _section("Cash and passive comparison", s["cash_and_passive"])
    out += _section("Crisis benefit and normal-period drag", s["crisis_and_drag"])
    out += _section("Limit breaches", s["limit_breaches"])
    out += _section("Missing evidence", s["missing_evidence"])
    return out


def _scenario_table(report):
    lines = [
        "## Scenarios",
        "",
        "| id | kind | class | selection | total return | max drawdown | volatility | Sharpe | costs |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in report["scenarios"]:
        m = r["metrics"]
        selection = r["selection_status"] + (" (diagnostic)" if r["diagnostic"] else "")
        lines.append(
            "| {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
                escape_cell(r["id"]),
                r["kind"],
                r["class"],
                escape_cell(selection),
                pct(m["total_return"]),
                pct(m["max_drawdown"]),
                pct(m["volatility"]),
                _num(m["sharpe"]),
                _num(m["total_costs"]),
            )
        )
    lines.append("")
    lines.append(
        "Labels: "
        + "; ".join(
            "{} = {}".format(escape_cell(r["id"]), escape_cell(r["label"]))
            for r in report["scenarios"]
        )
    )
    lines.append("")
    return lines


def _differences(report):
    lines = ["## Signed differences", ""]
    for r in report["scenarios"]:
        for key, comp in sorted(r["comparisons"].items()):
            lines.append(
                "- {} vs {} ({}):".format(
                    escape_cell(r["id"]), key.replace("_", " "), escape_cell(comp["scenario_id"])
                )
            )
            for metric in ("total_return", "max_drawdown", "volatility", "sharpe", "total_costs"):
                lines.append("  - " + plain(comp["differences"][metric]["label"]))
    lines.append("")
    return lines


def _redundancy(report):
    lines = [
        "## Redundancy from returns",
        "",
        "| pair | correlation | n | class | joint losses |",
        "|---|---|---|---|---|",
    ]
    for p in report["redundancy"]["returns"]["pairs"]:
        c = p["correlation"]
        value = (
            "undefined ({})".format(c["undefined_reason"])
            if c["value"] is None
            else "{:.3f}".format(c["value"])
        )
        lines.append(
            f"| {escape_cell(p['a'])} / {escape_cell(p['b'])} | {value} | {c['n']} | {p['class']} | "
            f"{p['joint_losses']['both_negative_days']} of {p['joint_losses']['a_negative_days']} |"
        )
    h = report["redundancy"]["holdings"]
    lines += [
        "",
        "## Redundancy from holdings (separate evidence)",
        "",
        "Status: " + h["status"],
        "",
    ]
    for sid, snap in sorted(h["snapshots"].items()):
        lines.append(
            "- {}: {}{}".format(
                escape_cell(sid), snap["status"], " (stale)" if snap["stale"] else ""
            )
        )
    lines.append("")
    return lines


def _risk(report):
    lines = ["## Risk contributions (target weights)", ""]
    for r in report["scenarios"]:
        t = r["risk"]["target"]
        if t["rc_pct"] is None:
            lines.append("- {}: undefined ({})".format(escape_cell(r["id"]), t["undefined_reason"]))
            continue
        parts = ", ".join(f"{escape_cell(k)} {pct(v)}" for k, v in t["rc_pct"].items())
        flag = "; capital balanced but risk concentrated" if r["risk"]["flag"]["flag"] else ""
        lines.append("- {}: {}{}".format(escape_cell(r["id"]), parts, flag))
    lines.append("")
    return lines


def _findings(report):
    items = ["{}: {}".format(f["code"], f["detail"]) for f in report["findings"]]
    return _section("Findings", items)


def _assumptions(report):
    a, al = report["assumptions"], report["alignment"]
    lines = [
        "## Assumptions and alignment",
        "",
        f"- window {report['window']['start']} to {report['window']['end']}, "
        f"{al['aligned_return_days']} aligned return days, anchor {al['anchor']}, mode {al['mode']}",
        "- rebalance {}; costs: sum of absolute traded notional times bps, initial funding {}".format(
            escape_cell(a["rebalance"]), a["costs"]["initial_funding"]
        ),
        "- cash: {}; Sharpe uses a zero risk-free rate".format(escape_cell(a["cash"])),
        "- starting capital {} {}".format(
            "{:,.2f}".format(report["initial_capital"]), report["currency"]
        ),
        "",
    ]
    for ex in al.get("exclusions", []):
        lines.append(
            f"- exclusion {escape_cell(ex['strategy_id'])}: {ex['count']} dates, {ex['reason']}"
        )
    return lines


def render_markdown(report):
    out = ["# Strategy portfolio analysis", "", "> " + SM.FOOTER, ""]
    out += _lead(report)
    out += _scenario_table(report)
    out += _differences(report)
    out += _redundancy(report)
    out += _risk(report)
    out += _findings(report)
    out += _assumptions(report)
    out += ["---", "", SM.FOOTER, ""]
    return "\n".join(out)
