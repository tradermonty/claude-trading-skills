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


LEAVE_ONE_OUT_TITLE = "Leave one calendar year out"
LEAVE_ONE_OUT_HEAD = (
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
_LEAVE_ONE_OUT_KEYS = (
    "strategy_return",
    "comparator_return",
    "return_difference",
    "annualized_difference",
    "strategy_max_drawdown",
    "comparator_max_drawdown",
)


def _percent(value, missing):
    return missing if value is None else pct(value)


def _leave_one_out(report):
    """Return (note, table rows) of the diagnostic, or None when the report does not hold it."""
    for _check, probe in _check_rows(report):
        if probe and probe["id"] == "leave_one_year_out" and probe["observed"]:
            obs = probe["observed"]
            break
    else:
        return None
    full = obs["full_sample"]
    rows = [["none", full["sessions"]] + [_percent(full[k], "") for k in _LEAVE_ONE_OUT_KEYS]]
    rows[0].append("")
    for row in obs["years"]:
        cells = [_percent(row[k], "not tested") for k in _LEAVE_ONE_OUT_KEYS]
        share = _percent(row["share_of_total_excess"], "undefined")
        rows.append([row["year"], row["sessions_left"], *cells, share])
    note = (
        f"{' vs '.join(obs['pair'])}. This is a {obs['label']}. It never changes the disposition."
    )
    return note, rows


def _md_leave_one_out(report):
    found = _leave_one_out(report)
    if found is None:
        return []
    note, rows = found
    out = ["", f"## {LEAVE_ONE_OUT_TITLE}", "", md_escape(note), ""]
    out += ["| " + " | ".join(LEAVE_ONE_OUT_HEAD) + " |", "|---" * len(LEAVE_ONE_OUT_HEAD) + "|"]
    return out + ["| " + " | ".join(md_escape(x) for x in row) + " |" for row in rows]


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


def _html_leave_one_out(report):
    found = _leave_one_out(report)
    if found is None:
        return []
    note, rows = found
    out = [f"<h2>{h(LEAVE_ONE_OUT_TITLE)}</h2>", f"<p>{h(note)}</p>", "<table><tr>"]
    out += [f"<th>{h(x)}</th>" for x in LEAVE_ONE_OUT_HEAD] + ["</tr>"]
    for row in rows:
        cells = "".join(f"<td>{h(x)}</td>" for x in row)
        out.append(f'<tr data-left-out="{h(row[0])}">{cells}</tr>')
    return out + ["</table>"]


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
