"""Markdown and static HTML renderers. Both read only the parsed audit.json dict."""

from __future__ import annotations

import html
import json
import re

from auditor_series import pct

DISCLAIMER = "research only; not approval to trade"
MAX_CELL = 400
_MD_SPECIAL = re.compile(r"([|\\`*_\[\]()#])")

STYLE = (
    "body{font-family:system-ui,sans-serif;margin:2rem;max-width:68rem;color:#1a1a1a}"
    "table{border-collapse:collapse;width:100%;margin:.5rem 0 1.5rem}"
    "th,td{border:1px solid #bbb;padding:.3rem .5rem;text-align:left;vertical-align:top;font-size:.9rem}"
    "th{background:#f0f0f0}.disp{font-size:1.4rem;font-weight:bold}"
    ".FAIL{color:#a40000}.WARN{color:#8a5a00}.NOT_TESTED{color:#555}.PASS{color:#1b6e1b}"
)


def _short(h):
    return h[:12] if isinstance(h, str) else ""


def _compact(value):
    if value is None or value == "" or value == [] or value == {}:
        return ""
    text = (
        value if isinstance(value, str) else json.dumps(value, sort_keys=True, ensure_ascii=False)
    )
    return text if len(text) <= MAX_CELL else text[:MAX_CELL] + "..."


_AUTOLINK = re.compile(r"(?i)\b((?:https?|ftp)):(//)|\b(www)\.")


def _break_autolink(match):
    if match.group(1):
        return match.group(1) + "\\:" + match.group(2)
    return match.group(3) + "\\."


def md_escape(value):
    """Escape for a Markdown table cell: HTML-significant characters, markup and autolinks.

    Quotes and apostrophes stay as typed; only & < > become entities, so nothing is
    double-escaped.
    """
    text = str(value).replace("\n", " ").replace("\r", " ")
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = _MD_SPECIAL.sub(r"\\\1", text)
    return _AUTOLINK.sub(_break_autolink, text)


def h(value):
    return html.escape(str(value), quote=True)


def _check_rows(report):
    for check in report["checks"]:
        yield check, None
        for probe in check["probes"]:
            yield check, probe


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------


def render_markdown(report):
    out = [
        f"# Trading Strategy Audit: {md_escape(report['run_id'])}",
        "",
        f"**Disposition: {md_escape(report['disposition'])}**",
        "",
        f"_{DISCLAIMER}_ (trade_authorization: {md_escape(report['trade_authorization'])})",
        "",
        f"- Requested mode: {md_escape(report['requested_mode'])}; achieved mode: "
        f"{md_escape(report['achieved_mode'])}",
        f"- Manifest: {md_escape(report['manifest']['name'])} "
        f"sha256 {_short(report['manifest']['sha256'])}",
        f"- Auditor version: {md_escape(report['generated_by']['auditor_version'])}",
        f"- Strategy: {md_escape(_strategy_text(report))}",
    ]
    for note in report["mode_notes"]:
        out.append(f"- Mode note: {md_escape(note)}")
    out += ["", "## Blocking reasons", ""]
    if report["blocking_reasons"]:
        out += ["| Floor | Code | Check | Message |", "|---|---|---|---|"]
        for b in report["blocking_reasons"]:
            where = " / ".join(x for x in (b["check_id"], b["probe_id"]) if x)
            out.append(
                f"| {md_escape(b['floor'])} | {md_escape(b['code'])} | {md_escape(where)} | "
                f"{md_escape(b['message'])} |"
            )
    else:
        out.append("None.")
    out += ["", "## Checks", ""]
    out += ["| Check | Probe | Class | Status | Origin | Reason |", "|---|---|---|---|---|---|"]
    for check, probe in _check_rows(report):
        if probe is None:
            origin = ", ".join(check["evidence_origin"])
            out.append(
                f"| **{md_escape(check['id'])}** {md_escape(check['title'])} | | "
                f"{md_escape(check['applicability'])} | {md_escape(check['status'])} | "
                f"{md_escape(origin)} | {md_escape(check['reason'])} |"
            )
        else:
            note = probe.get("pass_basis") or probe["reason"]
            out.append(
                f"| {md_escape(check['id'])} | {md_escape(probe['id'])} | {md_escape(probe['class'])} | "
                f"{md_escape(probe['status'])} | {md_escape(probe['evidence_origin'] or '')} | "
                f"{md_escape(note)} |"
            )
    out += _md_scope_lines(report)
    out += _md_leave_one_out(report)
    out += _md_objectives(report)
    out += ["", "## Series validation", ""]
    out += [f"- {md_escape(line)}" for line in _series_lines(report)] or [
        _series_empty_text(report)
    ]
    out += ["", "## Missing evidence", ""]
    if report["missing_evidence"]:
        for item in report["missing_evidence"]:
            out.append(
                f"- {md_escape(item['check_id'])} {md_escape(item['probe_id'])} "
                f"({md_escape(item['class'])}): {md_escape(item['artifact_role'] or 'evidence')}. "
                f"{md_escape(item['description'])}"
            )
    else:
        out.append("None.")
    out += [
        "",
        "## Artifacts",
        "",
        "| Id | Role | Status | Declared sha256 | Reasons |",
        "|---|---|---|---|---|",
    ]
    for a in report["artifacts"]:
        out.append(
            f"| {md_escape(a['id'])} | {md_escape(a['role'])} | {md_escape(a['status'])} | "
            f"{_short(a['sha256_declared'])} | {md_escape('; '.join(a['reasons']))} |"
        )
    for a in report["artifacts"]:
        echo = a.get("unverified_upstream_reasons")
        if echo:
            out.append("")
            out.append(f"Upstream reasons from {md_escape(a['id'])} ({md_escape(echo['label'])}):")
            out += [f"- {md_escape(x)}" for x in echo["items"]]
            if echo["omitted"]:
                out.append(f"- {echo['omitted']} more omitted")
    out += ["", "## Next actions", ""]
    for act in report["next_actions"]:
        out.append(f"- {md_escape(act['action'])}: {md_escape(act['detail'])}")
    out += ["", f"{DISCLAIMER}.", ""]
    return "\n".join(out)


def _md_scope_lines(report):
    lines = []
    for check, probe in _check_rows(report):
        scope = (probe or {}).get("scope")
        if scope:
            lines.append(
                f"- {md_escape(check['id'])} {md_escape(probe['id'])} tested inputs: "
                f"{md_escape(_compact(scope.get('tested_inputs')) or 'none')}; untested inputs: "
                f"{md_escape(_compact(scope.get('untested_inputs')) or 'none')}"
            )
    return [""] + lines if lines else []


_SENSITIVITIES = {
    "leave_one_year_out": ("Leave one calendar year out", "years", "year"),
    "leave_one_stress_window_out": ("Leave one stress window out", "windows", "window"),
    "leave_top_episodes_out": ("Leave out the top contributing episodes", "prefixes", "k"),
}
_RETURN_HEAD = (
    "Left out",
    "Sessions left",
    "Strategy return",
    "Comparator return",
    "Difference",
    "Annualized difference",
    "Strategy max drawdown",
    "Comparator max drawdown",
    "Share of total excess",
)
_RETURN_KEYS = (
    "strategy_return",
    "comparator_return",
    "return_difference",
    "annualized_difference",
    "strategy_max_drawdown",
    "comparator_max_drawdown",
)
_RISK_HEAD = (
    "Left out",
    "Sessions removed",
    "Summed daily excess",
    "Strategy Sharpe",
    "Comparator Sharpe",
    "Primary improvement",
    "Meets minimum",
    "Within drawdown limit",
    "Changes or limitations",
)


def _percent(value, missing):
    return missing if value is None else pct(value)


def _left_out(row, key):
    name = f"Top {row[key]}" if key == "k" else row[key]
    if row.get("start") and row.get("end"):
        prefix = "adding " if key == "k" else ""
        return f"{name} ({prefix}{row['start']} to {row['end']})"
    return name


def _risk_cells(row, obs, missing):
    def number(key):
        value = row.get(key)
        return missing if value is None else f"{value:.6g}"

    answers = {None: missing, True: "yes", False: "no"}
    within = answers[row.get("within_drawdown_limit")]
    removed = row.get("sessions_removed", 0)
    notes = list(row.get("changes", []))
    if row.get("reason"):
        notes.append(row["reason"])
    return [
        removed if removed is not None else "n/a",
        _percent(row.get("paired_excess"), missing),
        number("strategy_sharpe"),
        number("comparator_sharpe"),
        number("primary_improvement"),
        answers[row.get("meets_minimum")],
        "not declared" if obs["max_drawdown_limit"] is None else within,
        ", ".join(notes) or ("none" if row.get("tested", True) else "not tested"),
    ]


def _sensitivity_tables(obs, rows, key):
    full = obs["full_sample"]
    returns, risk = [], []
    for row in [full, *rows]:
        name = "none" if row is full else _left_out(row, key)
        sessions = row.get("sessions_left", row.get("sessions"))
        missing = "undefined" if row.get("tested", True) else "not tested"
        cells = [_percent(row.get(k), missing) for k in _RETURN_KEYS]
        share = "" if row is full else _percent(row.get("share_of_total_excess"), "undefined")
        returns.append([name, sessions if sessions is not None else "n/a", *cells, share])
        if "primary_metric" in obs:  # Older calendar-year reports have only the return table.
            risk.append([name, *_risk_cells(row, obs, missing)])
    yield _RETURN_HEAD, returns
    if risk:
        yield _RISK_HEAD, risk


def _sensitivity_notes(obs):
    yield f"{' vs '.join(obs['pair'])}. This is a {obs['label']}. It never changes the disposition."
    if "primary_metric" not in obs:
        return
    scope = "Exploratory. " if obs["exploratory"] else ""
    yield scope + obs["method"]
    if obs.get("top_episode_k") is not None:
        yield (
            f"Remove up to {obs['top_episode_k']} ranked episodes cumulatively. "
            "Dates identify the episode added at each step. The share covers all removed episodes."
        )
        if obs.get("episodes_excluded") or obs.get("zero_duration_episodes"):
            yield (
                f"Episodes skipped outside the audit period: {obs['episodes_excluded']}. "
                f"Same-day episodes with no daily return: {obs['zero_duration_episodes']}."
            )
    minimum = obs["min_worthwhile_improvement"]
    metric = obs["primary_metric"].replace("_", " ")
    direction = obs["direction"].replace("_", " ")
    limit = _percent(obs["max_drawdown_limit"], "not declared")
    yield (
        f"At least {obs['minimum_sessions_left']} sessions must remain. "
        f"Annualization uses {obs['periods_per_year']} sessions. "
        f"Lead cutoff {pct(obs['metric_abs'])}. Strategy drawdown limit {limit}. "
        f"Primary improvement in {metric} ({direction}) uses a minimum of {minimum:g} "
        "(decimal units except for Sharpe). These are point estimates, without retesting intervals."
    )
    refs = ", ".join(f"{x['artifact_id']} ({_short(x['sha256'])})" for x in obs["evidence_refs"])
    yield f"Run {obs['run_id']}. Evidence (IDs and SHA-256 prefixes) {refs or 'unavailable'}."


def _sensitivity_sections(report):
    """Share the same notes and both tables across Markdown and static HTML."""
    for _, probe in _check_rows(report):
        if not probe or probe["id"] not in _SENSITIVITIES:
            continue
        title, collection, key = _SENSITIVITIES[probe["id"]]
        obs = probe["observed"]
        if not obs:
            yield title, [probe["reason"]], []
            continue
        rows = obs.get(collection, [])
        notes = list(_sensitivity_notes(obs))
        if not rows:
            notes.append(probe["reason"])
        tables = _sensitivity_tables(obs, rows, key) if obs.get("full_sample") else []
        yield title, notes, tables


def _md_leave_one_out(report):
    out = []
    for title, notes, tables in _sensitivity_sections(report):
        out += ["", f"## {title}"]
        for note in notes:
            out += ["", md_escape(note)]
        for head, rows in tables:
            out += ["", "| " + " | ".join(head) + " |", "|---" * len(head) + "|"]
            out += ["| " + " | ".join(md_escape(x) for x in row) + " |" for row in rows]
    return out


def _md_objectives(report):
    section = _objective_section(report)
    if section is None:
        return []
    notes, head, rows = section
    out = ["", "## Declared objectives"]
    for note in notes:
        out += ["", md_escape(note)]
    out += ["", "| " + " | ".join(head) + " |", "|---" * len(head) + "|"]
    out += ["| " + " | ".join(md_escape(cell) for cell in row) + " |" for row in rows]
    return out


_OBJECTIVE_HEAD = (
    "Scenario",
    "Run",
    "Verdict",
    "Margins",
    "Unknown",
    "Required stress",
)


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------


def render_html(report):
    parts = [
        "<!DOCTYPE html>",
        '<html lang="en"><head><meta charset="utf-8">',
        "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">",
        f"<title>Trading Strategy Audit {h(report['run_id'])}</title>",
        f"<style>{STYLE}</style></head><body>",
        f"<h1>Trading Strategy Audit: {h(report['run_id'])}</h1>",
        f'<p class="disp" data-disposition="{h(report["disposition"])}">'
        f"Disposition: {h(report['disposition'])}</p>",
        f"<p><em>{h(DISCLAIMER)}</em> (trade_authorization: {h(report['trade_authorization'])})</p>",
        f"<p>Requested mode: {h(report['requested_mode'])}; achieved mode: {h(report['achieved_mode'])}. "
        f"Manifest {h(report['manifest']['name'])} sha256 {h(_short(report['manifest']['sha256']))}. "
        f"Auditor version {h(report['generated_by']['auditor_version'])}.</p>",
        f"<p>Strategy: {h(_strategy_text(report))}</p>",
    ]
    parts += [f"<p>Mode note: {h(n)}</p>" for n in report["mode_notes"]]
    parts += ["<h2>Blocking reasons</h2>"] + _html_blockers(report)
    parts += ["<h2>Checks</h2>"] + _html_checks(report)
    parts += _html_leave_one_out(report)
    parts += _html_objectives(report)
    parts += ["<h2>Series validation</h2><ul>"]
    parts += [f"<li>{h(line)}</li>" for line in _series_lines(report)] or [
        f"<li>{h(_series_empty_text(report))}</li>"
    ]
    parts += ["</ul>", "<h2>Missing evidence</h2>"] + _html_missing(report)
    parts += ["<h2>Artifacts</h2>"] + _html_artifacts(report)
    parts += _html_upstream(report)
    parts += ["<h2>Next actions</h2><ul>"]
    parts += [f"<li>{h(a['action'])}: {h(a['detail'])}</li>" for a in report["next_actions"]]
    parts += ["</ul>", f"<p>{h(DISCLAIMER)}.</p>", "</body></html>", ""]
    return "\n".join(parts)


def _html_blockers(report):
    if not report["blocking_reasons"]:
        return ["<p>None.</p>"]
    rows = ["<table><tr><th>Floor</th><th>Code</th><th>Check</th><th>Message</th></tr>"]
    for b in report["blocking_reasons"]:
        where = " / ".join(x for x in (b["check_id"], b["probe_id"]) if x)
        rows.append(
            f'<tr data-blocker-code="{h(b["code"])}" data-floor="{h(b["floor"])}">'
            f"<td>{h(b['floor'])}</td><td>{h(b['code'])}</td><td>{h(where)}</td>"
            f"<td>{h(b['message'])}</td></tr>"
        )
    return rows + ["</table>"]


def _html_checks(report):
    rows = [
        "<table><tr><th>Check</th><th>Probe</th><th>Class</th><th>Status</th>"
        "<th>Origin</th><th>Reason</th></tr>"
    ]
    for check, probe in _check_rows(report):
        if probe is None:
            rows.append(
                f'<tr data-check-id="{h(check["id"])}" data-status="{h(check["status"])}">'
                f"<td><b>{h(check['id'])}</b> {h(check['title'])}</td><td></td>"
                f"<td>{h(check['applicability'])}</td>"
                f'<td class="{h(check["status"])}">{h(check["status"])}</td>'
                f"<td>{h(', '.join(check['evidence_origin']))}</td><td>{h(check['reason'])}</td></tr>"
            )
        else:
            note = probe.get("pass_basis") or probe["reason"]
            rows.append(
                f'<tr data-check-id="{h(check["id"])}" data-probe-id="{h(probe["id"])}" '
                f'data-status="{h(probe["status"])}"><td>{h(check["id"])}</td><td>{h(probe["id"])}</td>'
                f"<td>{h(probe['class'])}</td>"
                f'<td class="{h(probe["status"])}">{h(probe["status"])}</td>'
                f"<td>{h(probe['evidence_origin'] or '')}</td><td>{h(note)}</td></tr>"
            )
            scope = probe.get("scope")
            if scope:
                rows.append(
                    f'<tr data-probe-id="{h(probe["id"])}"><td colspan="6">tested inputs: '
                    f"{h(_compact(scope.get('tested_inputs')) or 'none')}; untested inputs: "
                    f"{h(_compact(scope.get('untested_inputs')) or 'none')}</td></tr>"
                )
    return rows + ["</table>"]


def _objective_section(report):
    """Notes and one row per scenario. None when the manifest did not ask."""
    comparison = report.get("objective_comparison")
    if not comparison:
        return None
    exploratory = "Exploratory. " if comparison.get("exploratory") else ""
    notes = [
        exploratory + "Each row uses one scenario, one run and one set of conditions. "
        "A positive margin is headroom in that objective's own unit. "
        "Meeting every objective never changes the disposition. "
        "trade_authorization stays NOT_AUTHORIZED.",
    ]
    if comparison.get("first_failure"):
        first = comparison["first_failure"]
        notes.append(
            f"First predeclared stress level that does not pass: {first.get('level')} "
            f"({first.get('reason')}). Preceding levels: {', '.join(first.get('preceding') or []) or 'none'}."
        )
    notes.append(
        f"Scenarios meeting every objective: {comparison.get('meeting_all')}. "
        f"Declared objectives: {', '.join(comparison.get('objectives') or []) or 'none'}."
    )
    rows = []
    for row in comparison.get("rows") or []:
        margins = []
        for item in row.get("objectives") or []:
            margin = "n/a" if item.get("margin") is None else f"{item['margin']:.6g}"
            margins.append(f"{item['id']} {margin}")
        stress = {None: "not required", True: "yes", False: "no"}[
            row.get("survives_required_stress")
        ]
        rows.append(
            [
                row.get("scenario") or "",
                row.get("run") or "",
                row.get("verdict") or "",
                ", ".join(margins) or "none",
                ", ".join(row.get("unknown") or []) or "none",
                stress,
            ]
        )
    return notes, _OBJECTIVE_HEAD, rows


def _html_objectives(report):
    section = _objective_section(report)
    if section is None:
        return []
    notes, head, rows = section
    out = ["<h2>Declared objectives</h2>"]
    out += [f"<p>{h(note)}</p>" for note in notes]
    out.append('<div style="overflow-x:auto"><table><tr>')
    out += [f"<th>{h(cell)}</th>" for cell in head] + ["</tr>"]
    for row in rows:
        cells = "".join(f"<td>{h(cell)}</td>" for cell in row)
        out.append(f'<tr data-objective-verdict="{h(row[2])}">{cells}</tr>')
    out.append("</table></div>")
    return out


def _html_leave_one_out(report):
    out = []
    for title, notes, tables in _sensitivity_sections(report):
        out.append(f"<h2>{h(title)}</h2>")
        out += [f"<p>{h(note)}</p>" for note in notes]
        for head, rows in tables:
            out.append('<div style="overflow-x:auto"><table><tr>')
            out += [f"<th>{h(x)}</th>" for x in head] + ["</tr>"]
            for row in rows:
                cells = "".join(f"<td>{h(x)}</td>" for x in row)
                out.append(f'<tr data-left-out="{h(row[0])}">{cells}</tr>')
            out.append("</table></div>")
    return out


def _html_missing(report):
    if not report["missing_evidence"]:
        return ["<p>None.</p>"]
    rows = ["<ul>"]
    for item in report["missing_evidence"]:
        rows.append(
            f'<li data-check-id="{h(item["check_id"])}" data-probe-id="{h(item["probe_id"])}">'
            f"{h(item['check_id'])} {h(item['probe_id'])} ({h(item['class'])}): "
            f"{h(item['artifact_role'] or 'evidence')}. {h(item['description'])}</li>"
        )
    return rows + ["</ul>"]


def _html_artifacts(report):
    rows = [
        "<table><tr><th>Id</th><th>Role</th><th>Status</th><th>Declared sha256</th><th>Reasons</th></tr>"
    ]
    for a in report["artifacts"]:
        rows.append(
            f'<tr data-artifact-id="{h(a["id"])}" data-status="{h(a["status"])}">'
            f"<td>{h(a['id'])}</td><td>{h(a['role'])}</td><td>{h(a['status'])}</td>"
            f"<td>{h(_short(a['sha256_declared']))}</td><td>{h('; '.join(a['reasons']))}</td></tr>"
        )
    return rows + ["</table>"]


def _html_upstream(report):
    rows = []
    for a in report["artifacts"]:
        echo = a.get("unverified_upstream_reasons")
        if echo:
            rows.append(f"<p>Upstream reasons from {h(a['id'])} ({h(echo['label'])}):</p><ul>")
            rows += [f"<li>{h(x)}</li>" for x in echo["items"]]
            if echo["omitted"]:
                rows.append(f"<li>{h(echo['omitted'])} more omitted</li>")
            rows.append("</ul>")
    return rows


def _strategy_text(report):
    strategy = (report["claims"] or {}).get("strategy") or {}
    return f"{strategy.get('name', 'unknown')} {strategy.get('version', '')}".strip()


def _series_empty_text(report):
    """Nothing to list: either no series came in, or every supplied series passed."""
    count = len([e for e in report["series_validation"] if e.get("series")])
    if count == 0:
        return "No series supplied."
    return f"All {count} supplied series passed validation."


def _series_lines(report):
    """One line per non-PASS series or pair probe, with a short example list."""
    lines = []
    for entry in report["series_validation"]:
        who = entry.get("series") or " vs ".join(entry.get("pair", []))
        for probe in entry["probes"]:
            if probe["status"] == "PASS":
                continue
            detail = _compact(probe.get("observed"))
            extra = f" [{detail}]" if detail else ""
            lines.append(f"{who} {probe['id']} {probe['status']}: {probe['reason']}{extra}")
    return lines
