#!/usr/bin/env python3
"""Trading Skills Navigator — deterministic workflow / skillset recommender.

Turns a natural-language trading goal into a concrete recommendation:
which workflow to run, which skillset (skills-index category) it belongs to,
the API requirement, and a pointer to the setup path.

Design contract: see ../references/intent_routing.md and the 10-question
golden suite in tests/test_recommend.py. The routing logic here is the
single source of truth; the reference doc explains it.

Metadata resolution order (same deterministic engine in both):
  1. repo-root SSoT  — skills-index.yaml + workflows/*.yaml (Claude Code)
  2. bundled snapshot — assets/metadata_snapshot.json        (Claude Web App)

Output JSON is stable and idempotent (json.dumps sort_keys=True). The
snapshot is generated from the SSoT by build_snapshot.py using the SAME
normalize_* functions, so repo-root and snapshot paths are byte-identical
(the parity invariant — golden-tested).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

# Paid-API integration ids. A workflow is "needs a paid key" if its
# api_profile says so OR any required skill has one of these integrations
# at requirement == "required". (public_csv "required" is NOT paid.)
PAID_INTEGRATION_IDS = frozenset({"fmp", "finviz", "alpaca"})
API_REQUIRED_PROFILES = frozenset({"fmp-required", "finviz-required", "alpaca-required"})

SKILL_ROOT = Path(__file__).resolve().parents[1]
BUNDLED_SNAPSHOT = SKILL_ROOT / "assets" / "metadata_snapshot.json"
SETUP_PATH_REF = "references/setup_paths.md"

SCHEMA_VERSION = 1


# ---------------------------------------------------------------------------
# Normalization — the parity contract.
#
# Both the SSoT loader and build_snapshot.py call these. Whatever fields the
# JSON output can surface MUST be carried here so repo-root and snapshot
# produce byte-identical recommendations.
# ---------------------------------------------------------------------------


def normalize_skill(raw: dict[str, Any]) -> dict[str, Any]:
    integrations = []
    for ig in raw.get("integrations") or []:
        if not isinstance(ig, dict):
            continue
        integrations.append(
            {
                "id": str(ig.get("id") or "unknown"),
                "type": str(ig.get("type") or "unknown"),
                "requirement": str(ig.get("requirement") or "unknown"),
            }
        )
    raw_role = raw.get("operational_role")
    role = raw_role if isinstance(raw_role, dict) else {}
    operational_role = {"type": str(role.get("type") or "unknown")}
    if isinstance(role.get("rationale"), str) and role["rationale"].strip():
        operational_role["rationale"] = role["rationale"].strip()
    return {
        "id": str(raw.get("id") or "").strip(),
        "display_name": str(raw.get("display_name") or raw.get("id") or "").strip(),
        "category": str(raw.get("category") or "meta"),
        "status": str(raw.get("status") or "unknown"),
        "summary": str(raw.get("summary") or "").strip(),
        "timeframe": str(raw.get("timeframe") or "unknown"),
        "difficulty": str(raw.get("difficulty") or "unknown"),
        "integrations": integrations,
        "operational_role": operational_role,
    }


def _normalize_prerequisites(raw: Any) -> list[str]:
    out: list[str] = []
    for item in raw or []:
        if isinstance(item, dict):
            pid = item.get("id")
            if pid:
                out.append(str(pid))
        elif item:
            out.append(str(item))
    return out


def normalize_workflow(raw: dict[str, Any]) -> dict[str, Any]:
    est = raw.get("estimated_minutes")
    try:
        est_val: int | None = int(est) if est is not None else None
    except (TypeError, ValueError):
        est_val = None
    return {
        "id": str(raw.get("id") or "").strip(),
        "display_name": str(raw.get("display_name") or raw.get("id") or "").strip(),
        "cadence": str(raw.get("cadence") or "unknown"),
        "estimated_minutes": est_val,
        "api_profile": str(raw.get("api_profile") or "unknown"),
        "difficulty": str(raw.get("difficulty") or "unknown"),
        "target_users": [str(u) for u in (raw.get("target_users") or [])],
        "required_skills": [str(s) for s in (raw.get("required_skills") or [])],
        "optional_skills": [str(s) for s in (raw.get("optional_skills") or [])],
        "prerequisite_workflows": _normalize_prerequisites(raw.get("prerequisite_workflows")),
    }


def normalize_skillset(raw: dict[str, Any]) -> dict[str, Any]:
    """Minimal skillset digest (mirrors normalize_workflow). Carries every
    field the snapshot needs so SSoT↔snapshot stays byte-identical."""
    return {
        "id": str(raw.get("id") or "").strip(),
        "display_name": str(raw.get("display_name") or raw.get("id") or "").strip(),
        "category": str(raw.get("category") or raw.get("id") or "").strip(),
        "timeframe": str(raw.get("timeframe") or "unknown"),
        "difficulty": str(raw.get("difficulty") or "unknown"),
        "api_profile": str(raw.get("api_profile") or "unknown"),
        "target_users": [str(u) for u in (raw.get("target_users") or [])],
        "required_skills": [str(s) for s in (raw.get("required_skills") or [])],
        "recommended_skills": [str(s) for s in (raw.get("recommended_skills") or [])],
        "optional_skills": [str(s) for s in (raw.get("optional_skills") or [])],
        "related_workflows": [str(w) for w in (raw.get("related_workflows") or [])],
    }


# ---------------------------------------------------------------------------
# Metadata loading — SSoT first, bundled snapshot fallback.
# ---------------------------------------------------------------------------


class MetadataError(RuntimeError):
    """Raised when neither the SSoT nor the bundled snapshot can be loaded."""


def load_ssot(project_root: Path) -> dict[str, Any]:
    """Load + normalize skills-index.yaml and workflows/*.yaml from a repo root."""
    import yaml  # lazy: pure-snapshot mode (Web App) never needs pyyaml

    index_path = project_root / "skills-index.yaml"
    workflows_dir = project_root / "workflows"
    with index_path.open("r", encoding="utf-8") as f:
        index = yaml.safe_load(f)
    skills = [
        normalize_skill(s)
        for s in (index.get("skills") or [])
        if isinstance(s, dict) and s.get("id")
    ]
    workflows = []
    for wf_path in sorted(workflows_dir.glob("*.yaml")):
        with wf_path.open("r", encoding="utf-8") as f:
            wf = yaml.safe_load(f)
        if isinstance(wf, dict) and wf.get("id"):
            workflows.append(normalize_workflow(wf))
    skillsets = []
    skillsets_dir = project_root / "skillsets"
    if skillsets_dir.is_dir():
        for ss_path in sorted(skillsets_dir.glob("*.yaml")):
            with ss_path.open("r", encoding="utf-8") as f:
                ss = yaml.safe_load(f)
            if isinstance(ss, dict) and ss.get("id"):
                skillsets.append(normalize_skillset(ss))
    return _finalize_metadata(skills, workflows, skillsets)


def load_snapshot(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        snap = json.load(f)
    # Snapshot is already normalized; re-finalize to guarantee identical
    # ordering regardless of how it was written. `skillsets` is tolerated
    # absent for backward compatibility with a pre-PR-N2 snapshot.
    return _finalize_metadata(
        list(snap.get("skills") or []),
        list(snap.get("workflows") or []),
        list(snap.get("skillsets") or []),
    )


def _finalize_metadata(
    skills: list[dict[str, Any]],
    workflows: list[dict[str, Any]],
    skillsets: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    skills_sorted = sorted(skills, key=lambda s: s["id"])
    workflows_sorted = sorted(workflows, key=lambda w: w["id"])
    skillsets_sorted = sorted(skillsets or [], key=lambda s: s["id"])
    return {
        "schema_version": SCHEMA_VERSION,
        "skills": skills_sorted,
        "workflows": workflows_sorted,
        "skillsets": skillsets_sorted,
    }


def resolve_metadata(
    project_root: Path, *, snapshot_path: Path | None = None
) -> tuple[dict[str, Any], str]:
    """Return (metadata, source) where source is 'ssot' or 'snapshot'."""
    index_path = project_root / "skills-index.yaml"
    workflows_dir = project_root / "workflows"
    if index_path.is_file() and workflows_dir.is_dir():
        try:
            return load_ssot(project_root), "ssot"
        except Exception as exc:  # noqa: BLE001 — fall back, then surface below
            ssot_error: Exception | None = exc
        else:
            ssot_error = None
    else:
        ssot_error = None

    snap = snapshot_path or BUNDLED_SNAPSHOT
    if snap.is_file():
        return load_snapshot(snap), "snapshot"
    if ssot_error is not None:
        raise MetadataError(f"SSoT load failed and no snapshot available: {ssot_error}")
    raise MetadataError(
        f"No metadata found: missing skills-index.yaml/workflows/ and no bundled snapshot at {snap}"
    )


# ---------------------------------------------------------------------------
# Personas — ordered; first match wins except no-api-path is a constraint
# when a substantive goal also matches. Encodes the 10-question contract
# (test_recommend.py) + PROJECT_VISION.md §7 target users.
# ---------------------------------------------------------------------------


# A sizing risk budget mentioning "my portfolio" is not a portfolio-review goal.
_RISK_PERCENT = (
    r"\b\d+(?:\.\d+)?(?:%| percent)"
    r"(?: of (?:my|our|the) (?:account|portfolio|capital|equity)\b)?"
)
_RISK_BUDGET = re.compile(
    rf"\bputs? (?:{_RISK_PERCENT}|\$\d[\d,.]*) at risk\b"
    rf"|{_RISK_PERCENT} (?:(?:is|are|will be) )?put at risk\b"
    # "with/if N% ... at risk" is a budget; "now that N% is at risk" is a state.
    rf"|\b(?:with|if) {_RISK_PERCENT} (?:(?:is|are|will be) )?at risk\b"
    rf"|\brisk(?:ing|s)? {_RISK_PERCENT}"
)
_OPTION_INTENT = re.compile(
    r"\boptions?\b"
    r"|\b(?:iron\s+(?:condor|butterfly)|condor|butterfly|straddle|strangle)\b"
    r"|\b(?:debit|credit|vertical|calendar|diagonal)\s+spreads?\b"
    r"|\b(?:bull|bear)\s+(?:call|put)\b"
    r"|\b(?:covered\s+calls?|cash[- ]secured\s+puts?|protective\s+puts?)\b"
    r"|\b(?:leaps|0dte)\b"
    r"|オプション|コール|プット|アイアンコンドル|ストラドル|ストラングル|スプレッド"
)
_OPTION_WORD = re.compile(r"\b(?:calls?|puts?)\b")
_VERB_WORD_DELIMITERS = r"(?:and|then|please)"
# A clause delimiter after "buy" is not an instrument qualifying an option noun.
_OPTION_INSTRUMENT_WORD = rf"(?!{_VERB_WORD_DELIMITERS}\b)[\w.-]+"
_OPTION_NOUN_BEFORE = re.compile(
    r"\b(?:a|an|the|this|that|these|those|my|our|your|their)\s+$"
    r"|\$\d[\d,.]*\s+$"
    rf"|\b(?:for|on|of)\s+(?:(?:a|an|the)\s+)?{_OPTION_INSTRUMENT_WORD}"
    r"(?:\s+\$\d[\d,.]*)?\s+$"
    r"|\b(?:hedge|hedging|buy|buying|sell|selling|write|writing) "
    rf"(?:(?:a|an|the) )?(?:{_OPTION_INSTRUMENT_WORD} )?$"
)
_OPTION_NOUN_AFTER = re.compile(
    r"\s+(?:contracts?|options?|(?:debit|credit|vertical|calendar|diagonal)\s+spreads?)\b"
)
_OPTION_VERB_BEFORE = re.compile(r"\b(?:i|we|you|they|he|she) (?:(?:only|just) )?$")
_OPTION_BASE_VERB_BEFORE = re.compile(
    r"\b(?:can|could|should|would|will|must) (?:(?:only|just) )?$"
    r"|\b(?:want|wants|wanted|plan|plans|planned|need|needs|needed|intend|intends|intended|"
    r"hope|hopes|hoped|try|tries|tried|willing|able|ready|going) to (?:(?:only|just) )?$"
)
_CALL_VERB_AFTER = re.compile(
    r"\s+(?:me|us|you|him|her|them)\b"
    r"|\s+(?:(?:my|our|your|his|her|their|the|a|an)\s+)?(?:brokers?|advis[oe]rs?)\b"
)
_CALL_OBJECT_CONTINUATION = re.compile(
    r"\s*(?:[.!?;:,]|$)|\s+(?:about|at|before|after|for|to|when|while|and|then)\b"
)
_CALL_PERSON_SUBJECT_BEFORE = re.compile(r"\b(?:brokers?|advis[oe]rs?)\s+$")
_CALL_SUBJECT_BEFORE = re.compile(r"\b(?:my|our|your|his|her|their|the|a|an) (?:[\w-]+ ){1,3}$")
_CALL_ACCUSATIVE_AFTER = re.compile(r"\s+(?:me|us|him|them)\b")
_TIME_NUMBER = (
    r"(?:\d+(?:\.\d+)?|an?|a few|a couple of|several|"
    r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|"
    r"fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty)"
    r"(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?)"
)
_TIME_DAY = r"(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
_CALL_TIME_ADJUNCT = re.compile(
    rf"\s+(?:in|within|before|after) (?:the next )?{_TIME_NUMBER} "
    r"(?:seconds?|minutes?|hours?|days?|weeks?|months?|years?)\b"
    r"|\s+(?:today|tonight|tomorrow|yesterday|now|soon|later)"
    r"(?: (?:morning|afternoon|evening|night))?\b"
    rf"|\s+(?:this|next|last) (?:morning|afternoon|evening|night|week|month|year|{_TIME_DAY})\b"
    rf"|\s+on {_TIME_DAY}\b"
    r"|\s+(?:at|around|by) \d{1,2}(?::\d{2})?(?:\s*(?:am|pm))?\b"
)
_PUT_VERB_AFTER = re.compile(
    r"\s+(?:my|our|your|his|her|their|the|a|an|this|that) "
    r"(?:stop(?:[- ]loss)?|entry|limit order)\b"
)
_PUT_RISK_AFTER = re.compile(rf"\s+(?:{_RISK_PERCENT}|\$\d[\d,.]*) at risk\b")
_PUT_RISK_BEFORE = re.compile(r"\b(?:stops?|shares?|trade|position)\s+$")
_PUT_PASSIVE_BEFORE = re.compile(rf"(?:{_RISK_PERCENT}|\b(?:is|are|be|was|were|been))\s+$")
_VERB_IMPERATIVE_BEFORE = re.compile(rf"(?:^|[.!?;:,]\s*|\b{_VERB_WORD_DELIMITERS}\s+)$")


def _ordinary_call_object(before: str, after: str, base_form: bool) -> bool:
    human = _CALL_VERB_AFTER.match(after)
    if human is None:
        return False
    # A person after an option noun may head a relative clause. Require a
    # local verb position as well: an imperative, a human-role subject, or a
    # determiner-led subject with an unambiguous object-case pronoun.
    if not (
        (base_form and _VERB_IMPERATIVE_BEFORE.search(before))
        or _CALL_PERSON_SUBJECT_BEFORE.search(before)
        or (_CALL_SUBJECT_BEFORE.search(before) and _CALL_ACCUSATIVE_AFTER.match(after))
    ):
        return False
    remainder = after[human.end() :]
    while time_phrase := _CALL_TIME_ADJUNCT.match(remainder):
        remainder = remainder[time_phrase.end() :]
    # Recheck after the full time phrase: "calls my broker tomorrow sold"
    # does not become a telephone verb just because it contains a time adverb.
    return _CALL_OBJECT_CONTINUATION.match(remainder) is not None


def _ordinary_option_verb(norm: str, word: re.Match[str]) -> bool:
    before, after = norm[: word.start()], norm[word.end() :]
    # Preserve noun evidence before considering any risk-budget or verb phrase.
    if _OPTION_NOUN_BEFORE.search(before) or _OPTION_NOUN_AFTER.match(after):
        return False
    # A bare "to" may be a preposition ("exposure to puts"). Modal and
    # infinitive contexts license only the base verb, not plural option nouns.
    if _OPTION_VERB_BEFORE.search(before) or (
        word.group() in {"put", "call"} and _OPTION_BASE_VERB_BEFORE.search(before)
    ):
        return True
    if word.group().startswith("call"):
        return _ordinary_call_object(before, after, word.group() == "call")
    if _PUT_VERB_AFTER.match(after):
        return True
    if _PUT_PASSIVE_BEFORE.search(before) and re.match(r"\s+at risk\b", after):
        return True
    return _PUT_RISK_AFTER.match(after) is not None and (
        _PUT_RISK_BEFORE.search(before) is not None
        or _VERB_IMPERATIVE_BEFORE.search(before) is not None
    )


def _has_option_intent(norm: str) -> bool:
    if _OPTION_INTENT.search(norm):
        return True
    # Inspect every occurrence on the original text: one ordinary verb must not
    # erase a separate option noun. Unresolved bare put/call words stay options.
    return any(not _ordinary_option_verb(norm, word) for word in _OPTION_WORD.finditer(norm))


# Plain short-selling requests ("I want to short", "how to short a stock",
# "short TSLA"). The rule is precision-first: "short" must be used as a verb
# with an intent word in front of it, as the object of a sell, or directly in
# front of a ticker that ends the clause. Adjective uses ("a short list",
# "stick to short holding periods", "short RSI period") and "short-term" /
# "short term" stay on their pre-existing routes.
_SHORT_NOT_TERM = r"short(?![\w\-–—‑])(?!\s*[-–—‑]?\s*terms?\b)"
# Options wording within a few words: "sell short OTM puts", "short weekly calls".
_SHORT_NOT_OPTIONS = (
    r"(?!(?:\s+\S+){0,3}\s+(?:puts?|calls?|strangles?|straddles?|spreads?|condors?|"
    r"verticals?|butterfl\w+|options?|premium)\b)"
)
# Words after "short" that make it an adjective, an idiom, a duration term or a
# non-native "briefly" ("to short list", "short on time", "short time trade").
_SHORT_NOT_VERB = (
    r"(?!\s+(?:my|your|our|lists?|listed|listing|circuit\w*|changed?|cuts?|on|of|notes?|"
    r"answers?|brief|horizon|run|bills?|t-bills?|this\s+text|"
    r"summary|summaries|summari[sz]e|explain|introduce|describe|tell|version|overview|"
    r"sentences?|staffed|sighted|handed|lived|hills|gamma|vega|delta|theta|vol|volatility|"
    r"dte|dated|duration|maturit\w+|holding|holds?|time|time\s*frames?|timeframes?|"
    r"periods?|swings?|trade|trading|covering|interest(?!\s+rates?))\b)"
)
_SHORT_VERB = _SHORT_NOT_TERM + _SHORT_NOT_VERB + _SHORT_NOT_OPTIONS
# Where a clause may stop after "short" or after its object.
_SHORT_CLAUSE_END = (
    r"(?=\s*(?:$|[?.!,;:)？。、！]|\s(?:with|here|now|today|tomorrow|if|when|before|"
    r"after|into|ahead|right\s+now|this\s+week|next\s+week)\b))"
)
_SHORT_INTENT_VERB = re.compile(
    # An intent word governs "to short": "want to short", "how to short".
    # A bare preposition does not: "stick to short holding periods".
    r"\b(?:want|wanna|wants|wanted|need|needs|like|love|going|gonna|plan|planning|look|"
    r"looking|try|trying|how|ways?|time|when|where|what|which|whether|ready|able|mean|means|"
    r"learn|learning|wish|decided|not|me|us|much)"
    r"\s+to\s+"
    + _SHORT_VERB
    # A noun before "to short" needs the clause to stop there: "best stocks to
    # short now", not "rotate from stocks to short Treasuries".
    + r"|\b(?:stocks?|names?|tickers?|candidates?|ideas?|shares)\s+to\s+"
    + _SHORT_NOT_TERM
    + _SHORT_CLAUSE_END
    # "let's short", "help me short".
    + r"|\b(?:let[’']?s|help\s+(?:me|us))\s+"
    + _SHORT_VERB
    # Auxiliary and subject in either order: "should I short", "we could short".
    + r"|\b(?:should|can|could|would|will|do|does|did|shall|may|might|must)\s+"
    r"(?:i|we|you|they|one|someone)\s+" + _SHORT_VERB + r"|\b(?:i|we|you|they)\s+"
    r"(?:should|can|could|would|will|might|may|must|wanna)\s+" + _SHORT_VERB
)
# The whole request is "short <generic object>": "short a stock", "short the
# market today". "Short stock market summary" and "Short IT sector" are not.
_SHORT_INTENT_OBJECT = re.compile(
    r"^"
    + _SHORT_NOT_TERM
    + r"\s+(?:a\s+stock|stocks|it|(?:this|that|the)\s+(?:market|stock|ticker|rally|bounce)|"
    r"this|that)\b" + _SHORT_CLAUSE_END
)
_SHORT_INTENT_SELL = re.compile(
    r"\bshort[\s-]+(?:sell|sale)(?![\w-])(?!\s+off\b)"
    + _SHORT_NOT_OPTIONS
    + r"|\bsell(?:ing)?\s+"
    + _SHORT_VERB
)
# Raw-query ticker form: "short" or "Short" (never all-caps "SHORT") followed by
# an optional "$" and a ticker. Without "$" the ticker must be uppercase.
_SHORT_INTENT_TICKER = re.compile(
    r"\b[Ss]hort\s+(?P<dollar>\$)?(?P<sym>[A-Za-z]{1,5}(?:\.[A-Za-z]{1,2})?)(?![\w$])"
)
# Uppercase words that follow "short" without naming a ticker ("short PDF").
_SHORT_TICKER_STOPLIST = frozenset(
    {
        "AND", "OR", "THE", "FOR", "ETF", "ETFS", "ETN", "PDF", "FAQ", "QA", "IPO",
        "US", "USA", "UK", "EU", "IT", "AI", "CEO", "CFO", "FOMC", "CPI", "GDP", "DTE",
        "TERM", "VS", "API", "CSV", "JSON", "ON", "OF", "IN", "TO", "IS", "AS", "AT", "BY",
        "NO", "OK", "PLEASE", "NOW", "ONLY", "ALL", "BUT", "NOT", "YES", "TLDR", "PPT",
        "XLSX", "DOC", "DOCX", "HTML", "SEC", "FED", "ECB", "BOJ", "PM", "AM", "FYI",
        "YTD", "EPS", "RSI", "EMA", "SMA", "ATR", "MACD", "VWAP", "OTM", "ITM", "ATM",
        "PUT", "PUTS", "CALL", "CALLS", "KPI", "ROI", "DCA", "NISA", "ESG", "PE", "PL",
        "MA", "WMA", "HMA", "DMA", "BB", "FX", "URL", "SWOT", "TL", "DR", "DD", "COT",
    }
)  # fmt: skip
# The word before "short" can make it an adjective or a position report ("a short
# TSLA recap", "funds net short ES", "I am short NVDA"). Only the last few
# characters are read, so a long query stays linear.
_SHORT_TICKER_LOOKBACK = 16
_SHORT_NOT_BEFORE_TICKER = re.compile(
    r"(?:^|[^\w$])(?:a|an|the|one|very|super|really|quick|brief|and|some|any|my|your|our|"
    r"this|that|it|net|am|is|are|was|were|be|been|being|stay|remain|already|currently)[ ,]{1,3}$",
    re.IGNORECASE,
)
# What may follow the ticker: the end of the clause or a trade qualifier. A noun
# after it ("short TSLA earnings recap", "short NVDA stock summary") is not a trade.
_SHORT_TICKER_AFTER = re.compile(
    r"[ \t]*(?:$|[?.!,;:)？。、！]|[ \t](?:with|here|now|today|tomorrow|if|when|before|"
    r"after|into|ahead|above|below)\b|[ \t]at[ \t]+\$?\d)",
    re.IGNORECASE,
)


def _has_short_ticker(raw: str) -> bool:
    for match in _SHORT_INTENT_TICKER.finditer(raw):
        if match.group("dollar"):
            return True
        sym = match.group("sym")
        base = sym.split(".")[0]
        if not sym.isupper() or len(base) < 2 or base in _SHORT_TICKER_STOPLIST:
            continue
        before = raw[max(0, match.start() - _SHORT_TICKER_LOOKBACK) : match.start()]
        if _SHORT_NOT_BEFORE_TICKER.search(before):
            continue
        if _SHORT_TICKER_AFTER.match(raw, match.end()):
            return True
    return False


def _has_short_intent(norm: str, raw: str | None = None) -> bool:
    """A plain short request matched by a verb, an object or a ticker form."""
    if (
        _SHORT_INTENT_VERB.search(norm)
        or _SHORT_INTENT_OBJECT.search(norm)
        or _SHORT_INTENT_SELL.search(norm)
    ):
        return True
    return raw is not None and _has_short_ticker(raw)


@dataclass(frozen=True)
class Persona:
    name: str
    any_terms: tuple[str, ...]
    primary: str | None = None
    secondary: tuple[str, ...] = ()
    gap_category: str | None = None
    no_api: bool = False
    rationale: str = ""
    require_groups: tuple[tuple[str, ...], ...] = ()
    exclude_terms: tuple[str, ...] = ()
    standalone_skill: str | None = None

    def matches(self, q: str, raw: str | None = None) -> bool:
        if self.name == "dividend-long-term-investor" and "my portfolio" in q:
            q = _without_sizing_risk_budget(q)
        if self.name == "position-sizing-calculator":
            # An adaptive study name contains a calculator name. Keep any
            # separate calculator request visible in the routing diagnostics.
            for term in _ADAPTIVE_SIZING_TERMS:
                q = q.replace(term, " ")
        if (
            self.name == "position-sizing-calculator"
            and _has_option_intent(q)
            and not any(pattern.search(q) for _, pattern in _SIZING_DIRECT_ID_PATTERNS)
        ):
            return False
        if not (
            any(term in q for term in self.any_terms)
            or (self.name == "short-strategy-trader" and _has_short_intent(q, raw))
        ):
            return False
        for group in self.require_groups:
            if not any(term in q for term in group):
                return False
        if any(term in q for term in self.exclude_terms):
            return False
        return True


_SHADOW_MONITORING_TERMS = (
    "research-shadow-monitoring",
    "shadow monitoring",
    "shadow observation",
    "forward test monitoring",
    "forward-test monitoring",
    "monitor my forward test",
    "monitor a forward test",
    "シャドー観測",
    "シャドウ観測",
    "フォワードテストの観測",
    "フォワードテストの監視",
)

_SEQUENCE_TERMS = (
    "research-sequence-runner",
    "research sequence",
    "resume a research",
    "resume my research",
    "resume an overnight study",
    "resume my overnight study",
    "resume a strategy study",
    "resume interrupted research",
    "研究シーケンス",
    "戦略研究を再開",
    "中断した研究を再開",
    "検証を途中から再開",
    "夜間の戦略検証を再開",
)

_ADAPTIVE_SIZING_TERMS = (
    "adaptive-position-sizer",
    "adaptive position sizer",
    "adaptive position sizing",
    "ml position sizing",
    "machine learning position sizing",
    "機械学習でポジションサイズ",
    "機械学習によるポジションサイズ",
    "動的ポジションサイズ",
    "動的ロット管理",
    "ロット管理に機械学習",
)

_AI_JUDGMENT_TERMS = (
    "ai-judgment-backtester",
    "ai judgment backtester",
    "backtest ai judgment",
    "backtest jev judgment",
    "ai判定をバックテスト",
    "ai判定のバックテスト",
    "jevの判定をバックテスト",
    "jev判定をバックテスト",
    "jev判定のバックテスト",
)

_GENETIC_SEARCH_TERMS = (
    "genetic-strategy-search",
    "genetic strategy search",
    "genetic search",
    "genetic algorithm",
    "genetic and random search",
    "genetic vs random search",
    "genetic vs. random search",
    "genetic versus random search",
    "rule evolution",
    "evolving rules",
    "evolve trading rules",
    "evolve daily rules",
    "遺伝的アルゴリズム",
    "遺伝的探索",
)

_TRADE_MONITOR_TERMS = (
    "trade-signal-monitor",
    "trade signal monitor",
    "intraday watchlist changes",
    "監視銘柄の候補の変化",
    "監視リストで候補の変化",
    "日中の候補の期限切れ",
)

_SIGNAL_LIBRARY_TERMS = (
    "strategy-signal-library",
    "strategy signal library",
    "point-in-time signal",
    "point in time signal",
    "判断時点のシグナル",
    "日足のシグナルを検証",
)


PERSONAS: tuple[Persona, ...] = (
    # Q7 — honest gap: short / advanced-satellite strategies.
    Persona(
        name="short-strategy-trader",
        any_terms=(
            "short strateg",
            "short selling",
            "short-selling",
            "shorting",
            "go short",
            "short the ",
            "short position",
            "short candidate",
            "short setup",
            "bearish short",
            "short squeeze",
            "parabolic short",
            # JA
            "ショート戦略",
            "ショートポジション",
            "空売り",
            "売り戦略",
            "売り建て",
            "ショートしたい",
            "ショート狙い",
            "パラボリックショート",
        ),
        gap_category="advanced-satellite",
        rationale=(
            "short-strategy trader — short/event strategies are Advanced "
            "Satellite; no dedicated workflow shipped yet"
        ),
    ),
    # Q10 — offline strategy research and evaluation of separately measured results.
    Persona(
        name="strategy-researcher",
        any_terms=(
            *_SHADOW_MONITORING_TERMS,
            *_SEQUENCE_TERMS,
            *_ADAPTIVE_SIZING_TERMS,
            *_AI_JUDGMENT_TERMS,
            *_GENETIC_SEARCH_TERMS,
            *_TRADE_MONITOR_TERMS,
            *_SIGNAL_LIBRARY_TERMS,
            "backtest",
            "back-test",
            "back test",
            "hypothes",
            "research strateg",
            "research and backtest",
            "strategy idea",
            "develop strateg",
            "develop a strateg",
            "new strateg",
            "edge research",
            "strategy research",
            "validate strateg",
            "test a strateg",
            "test my strateg",
            "build a strateg",
            # JA
            "バックテスト",
            "戦略を検証",
            "戦略の検証",
            "戦略アイデア",
            "戦略研究",
            "新しい戦略",
            "仮説を検証",
            "仮説検証",
            "戦略を開発",
            "リサーチして",
        ),
        primary="strategy-research-pipeline",
        rationale=(
            "strategy researcher/developer — offline candidate and hint research "
            "followed by evaluation of separately measured backtest metrics"
        ),
    ),
    # Shapiro COT contrarian pipeline (Issue #244) — crowded futures
    # positioning fade. Ships as a real workflow (shapiro-contrarian.yaml),
    # NOT an honest gap; the setup_bundle collision this used to cause
    # against the market-regime skillset is fixed in _skillset() (see its
    # docstring), not here.
    Persona(
        name="shapiro-contrarian-futures-trader",
        any_terms=(
            "shapiro",
            "jason shapiro",
            "cot report",
            "cot data",
            "cot contrarian",
            "commitment of traders",
            "crowded positioning",
            "crowded speculator",
            "crowded futures",
            "fade the crowd",
            "fade a crowded",
            "futures contrarian",
            "contrarian futures",
            "contrarian fade",
            # JA — normalize_query lowercases, so "COT" -> "cot"
            "シャピロ",
            "ジェイソン・シャピロ",
            "cotレポート",
            "cotデータ",
            "コミットメントオブトレーダーズ",
            "建玉の偏り",
            "建玉の混み合い",
            "投機筋の偏り",
            "先物逆張り",
            "先物の逆張り",
            "逆張り先物",
            "混雑ポジション",
            "混み合った先物",
            "混み合う先物",
            "混み合っている先物",
            "混み合ったポジション",
            "混雑した先物",
        ),
        primary="shapiro-contrarian",
        rationale=(
            "Shapiro COT contrarian trader — weekly crowded-futures-positioning "
            "fade pipeline (COT crowding, news-reaction failure, price-action "
            "reversal, gated sizing)"
        ),
    ),
    # Q8 — no-API path.
    Persona(
        name="no-api-path",
        any_terms=(
            "without api",
            "without an api",
            "without any api",
            "no api",
            "no-api",
            "without paid",
            "without a subscription",
            "no subscription",
            "free only",
            "no paid",
            # JA — note: normalize_query lowercases, so "API" -> "api"
            "api無し",
            "api 無し",
            "apiなし",
            "api なし",
            "api不要",
            "api 不要",
            "キー無し",
            "キーなし",
            "課金なし",
            "課金無し",
            "無料で使える",
            "無料のもの",
            "サブスクなし",
            "サブスク無し",
            "サブスクリプション無し",
        ),
        primary="market-regime-daily",
        secondary=("trade-memory-loop", "monthly-performance-review"),
        no_api=True,
        rationale="no-API path — only workflows that work without paid API keys",
    ),
    Persona(
        name="stockbee-20pct-researcher",
        any_terms=(
            "20% mover study",
            "20 percent mover study",
            "twenty percent mover",
            "+20% mover",
            "-20% mover",
            "20% movers",
            "explosive mover model book",
            "stockbee 20%",
            "stockbee twenty percent",
            # JA
            "20%変動研究",
            "20%変動銘柄",
            "20パーセント変動",
            "プラス20%銘柄",
            "マイナス20%銘柄",
            "急騰急落モデルブック",
            "ストックビー20%",
        ),
        primary="stockbee-20pct-study-daily",
        rationale=(
            "Stockbee 20% researcher — study large daily movers and mature "
            "their outcomes without treating them as trade signals"
        ),
    ),
    Persona(
        name="stockbee-episodic-pivot-trader",
        any_terms=(
            "episodic pivot",
            "episodic-pivot",
            "day 1 ep",
            "day-one ep",
            "stockbee ep",
            "ep candidate",
            "ep candidates",
            "delayed ep",
            "game-changing catalyst",
            "game changing catalyst",
            # JA
            "エピソディックピボット",
            "エピソードピボット",
            "day 1 ep",
            "ep候補",
            "遅延ep",
            "ストックビーep",
            "状況を変えるカタリスト",
        ),
        primary="stockbee-ep-daily",
        rationale=(
            "Stockbee episodic-pivot trader — classify catalyst-driven Day 1 "
            "EP candidates and route them through validation and risk gates"
        ),
    ),
    Persona(
        name="stockbee-fluency-learner",
        any_terms=(
            "setup fluency",
            "stockbee fluency",
            "momentum burst model book",
            "setup model book",
            "study failed setups",
            "setup recognition practice",
            "practice setup recognition",
            "setup learning loop",
            "3-day and 5-day outcomes",
            "3 day and 5 day outcomes",
            # JA
            "セットアップ習熟",
            "セットアップを習熟",
            "セットアップ練習帳",
            "ストックビーのモデルブック",
            "セットアップのモデルブック",
            "失敗セットアップを研究",
            "セットアップ認識の練習",
            "3日後と5日後の結果",
        ),
        primary="stockbee-fluency-loop",
        rationale=(
            "Stockbee setup-fluency learner — maintain a model book and study "
            "matured outcomes before changing trading rules"
        ),
    ),
    Persona(
        name="multi-asset-opportunity-trader",
        any_terms=(
            "multi-asset opportunity",
            "multi asset opportunity",
            "cross-asset opportunit",
            "cross asset opportunit",
            "macro theme opportunity",
            "ranked opportunity cards",
            "scan themes across assets",
            "equities commodities and options",
            # JA
            "マルチアセット投資機会",
            "マルチアセットの機会",
            "複数資産の投資機会",
            "資産横断の投資機会",
            "マクロとテーマを横断",
            "優先順位付きの仮説カード",
            "株式と商品とオプション",
        ),
        primary="multi-asset-opportunity-daily",
        rationale=(
            "multi-asset opportunity trader — combine macro, themes, and news "
            "into manually reviewed hypothesis cards after the regime gate"
        ),
    ),
    # Q1 — swing trade gated on market regime (swing AND regime-conditional).
    Persona(
        name="part-time-swing-trader-regime-gated",
        any_terms=("swing", "スイング"),
        require_groups=(
            (
                "only when",
                "favorable",
                "when the market",
                "when conditions",
                "if the market",
                "market allows",
                "market is good",
                "market permitting",
                "market environment",
                "when it's safe",
                "when its safe",
                "market is favorable",
                # JA regime-conditional
                "相場が良い",
                "相場が良い時",
                "相場次第",
                "地合いが良い",
                "市場が良い",
                "市場環境が良い",
                "環境が良い時",
                "良い時だけ",
                "条件が良い",
            ),
        ),
        primary="market-regime-daily",
        secondary=("swing-opportunity-daily",),
        rationale=(
            "part-time swing trader who only takes swing risk when the market "
            "regime is favorable — regime check first, then swing candidates"
        ),
    ),
    # Q2 — time-boxed morning risk check.
    Persona(
        name="morning-risk-check",
        any_terms=(
            "each morning",
            "every morning",
            "this morning",
            "in the morning",
            "15 min",
            "minutes each",
            "minutes every",
            "minutes before",
            "quick check",
            "take risk today",
            "risk today",
            "can i take risk",
            "is it safe to trade",
            "should i take risk",
            "take on risk today",
            "risk on today",
            # JA
            "毎朝",
            "朝の15分",
            "15分",
            "今日リスク",
            "今日はリスク",
            "リスクを取れる",
            "リスクを取って",
            "リスクオン",
            "今日エントリー",
            "今日トレードして",
            "相場に入れる",
        ),
        primary="market-regime-daily",
        rationale=(
            "time-constrained daily risk check — market regime / exposure posture for today"
        ),
    ),
    # Q3 — separate long-term holdings from short-term risk.
    Persona(
        name="separate-core-satellite",
        any_terms=(
            "separate",
            "core and satellite",
            "core vs satellite",
            "core-satellite",
            "long-term holdings from",
            "long term holdings from",
            "offense from defense",
            "keep long-term separate",
            "split",
            "isolate short-term",
            "short-term risk from",
            "short term risk from",
            # JA
            "分けたい",
            "分離",
            "切り分け",
            "区別したい",
            "コアとサテライト",
            "長期と短期を分け",
            "長期保有と短期",
        ),
        require_groups=(
            (
                "hold",
                "risk",
                "invest",
                "portfolio",
                "long-term",
                "long term",
                "trad",
                # JA
                "保有",
                "リスク",
                "投資",
                "ポートフォリオ",
                "長期",
                "短期",
                "トレード",
            ),
        ),
        exclude_terms=("dividend", "配当"),
        primary="market-regime-daily",
        secondary=("core-portfolio-weekly",),
        rationale=(
            "growth investor separating long-term core holdings from "
            "short-term trading risk — regime layer governs the satellite sleeve"
        ),
    ),
    # Kanchi-style dividend candidate sourcing (Issue #260) — MUST stay
    # before dividend-long-term-investor (first-match-wins): that persona's
    # broad "dividend"/"yield"/"配当" terms would otherwise swallow these
    # queries and route to core-portfolio-weekly (holdings maintenance, not
    # candidate sourcing). Every any_term here is deliberately narrow/
    # specific — dry-run-checked against the full test_recommend.py string
    # corpus (see test_kanchi_persona_terms_do_not_collide_with_corpus) so
    # it can never appear as a substring of an existing pinned query (e.g.
    # CONTRACT Q4's "dividend candidates" or Q6's "dividend stocks" — hence
    # no bare "dividend candidate" or "dividend stocks" term below).
    Persona(
        name="kanchi-dividend-investor",
        any_terms=(
            "kanchi",
            "kanchi dividend",
            "kanchi high-dividend",
            "high-yield dividend stocks",
            "high-yield dividend screen",
            "underwrite dividend",
            # JA
            "かんち",
            "かんち式",
            "かんちさん",
            "高配当株スクリーニング",
            "高配当株を探",
            "配当株スクリーニング",
        ),
        primary="kanchi-dividend-weekly",
        rationale=(
            "Kanchi-style dividend investor — weekly US dividend candidate "
            "sourcing and underwriting (screen, 5-step deep dive, thesis "
            "registration), distinct from core-portfolio-weekly's existing-"
            "holdings maintenance"
        ),
    ),
    # Q4 + Q6 — dividend / long-term core portfolio.
    Persona(
        name="dividend-long-term-investor",
        any_terms=(
            "dividend",
            "holdings",
            "my portfolio",
            "review my holdings",
            "rebalance",
            "allocation",
            "portfolio review",
            "portfolio structure",
            "income stock",
            "long-term investor",
            "long term investor",
            "buy and hold",
            "yield",
            # JA
            "配当",
            "配当株",
            "高配当",
            "増配",
            "インカム",
            "利回り",
            "保有銘柄",
            "保有を見直",
            "ポートフォリオを見直",
            "ポートフォリオを確認",
            "長期投資",
            "長期保有",
            "リバランス",
        ),
        primary="core-portfolio-weekly",
        rationale=(
            "dividend / long-term investor — weekly core-portfolio review and dividend candidates"
        ),
    ),
    # Weekly earnings-momentum routine (Issue #216): score the past week's
    # earnings reactions, screen PEAD weekly setups, then size and journal.
    # Distinct from stockbee-ep-daily (Day 1 catalyst classification). Must precede
    # swing-trader: its generic JA term "モメンタム" is a substring of "決算モメンタム".
    Persona(
        name="earnings-momentum-trader",
        any_terms=(
            "earnings momentum",
            "earnings-momentum",
            "post-earnings",
            "post earnings",
            "earnings drift",
            "earnings reaction",
            "earnings season",
            "pead",
            # JA
            "決算モメンタム",
            "決算後のドリフト",
            "決算後ドリフト",
            "決算ドリフト",
            "決算反応",
            "決算シーズン",
        ),
        # Substring matching: these terms are broad, so journaling, calendar,
        # options and short intents must keep their pre-persona routing.
        exclude_terms=(
            "journal",
            "postmortem",
            "post-mortem",
            "closed trade",
            "lessons",
            "review of my",
            "calendar",
            "season dates",
            "upcoming",
            "option",
            "short",
            "振り返り",
            "反省",
            "ジャーナル",
            "カレンダー",
            "日程",
            "オプション",
            "ショート",
        ),
        primary="earnings-weekly",
        rationale=(
            "earnings-momentum trader — weekly scoring of earnings reactions, "
            "PEAD weekly-candle screening, chart confirmation, sizing, and "
            "journaling behind the regime and discipline gates"
        ),
    ),
    # Q5 — generic swing trading (no regime gate; AFTER Q1 persona).
    Persona(
        name="swing-trader",
        any_terms=(
            "swing",
            "breakout",
            "momentum trade",
            "trade candidate",
            "trade setups",
            # JA
            "スイング",
            "スイングトレード",
            "ブレイクアウト",
            "押し目",
            "モメンタム",
            "短期売買",
        ),
        primary="swing-opportunity-daily",
        rationale=(
            "part-time swing trader — daily swing candidate generation and "
            "trade planning (run the market-regime check first)"
        ),
    ),
    # Q9 — beginner / starting path.
    Persona(
        name="beginner-onramp",
        any_terms=(
            "beginner",
            "starting path",
            "where do i start",
            "where should i start",
            "get started",
            "getting started",
            "new to",
            "just starting",
            "first time",
            "first skill",
            "onboard",
            "what should i start",
            "i'm new",
            "im new",
            "not sure where to start",
            "help me start",
            # JA
            "初心者",
            "初心者向け",
            "どこから始め",
            "何から始め",
            "始め方",
            "入門",
            "初めて",
            "最初に何",
            "使い方がわからない",
            "おすすめのスキル",
            "どれを使えば",
        ),
        primary="market-regime-daily",
        rationale=("beginner-friendly on-ramp — start with the no-API daily market-regime routine"),
    ),
    # Monthly review must precede the generic journal persona: Japanese
    # phrases such as "今月の振り返り" intentionally match both, and the more
    # specific monthly intent wins while diagnostics reports the ambiguity.
    Persona(
        name="monthly-reviewer",
        any_terms=(
            "monthly review",
            "monthly performance",
            "review the month",
            "end of month",
            "month-end review",
            "monthly retrospective",
            "review last month",
            "performance review",
            # JA
            "月次レビュー",
            "月次",
            "月末レビュー",
            "月間パフォーマンス",
            "今月の振り返り",
            "先月の振り返り",
            "月次の振り返り",
        ),
        primary="monthly-performance-review",
        rationale=(
            "monthly performance review — close the Plan->Trade->Record->Review->Improve loop"
        ),
    ),
    # Trade journaling / postmortem loop (PROJECT_VISION §7 shared layer).
    Persona(
        name="trade-journaler",
        any_terms=(
            "journal",
            "postmortem",
            "post-mortem",
            "record my trade",
            "closed trade",
            "review a closed",
            "lessons learned",
            "what went wrong with",
            "log my trade",
            "trade review after",
            # Post-trade coaching entry terms (added 2026-05-25 alongside the
            # trade-performance-coach skill integration in PR-G); without these,
            # natural-language queries like "post-trade coaching" fall back to
            # the beginner persona instead of trade-memory-loop.
            "post-trade coach",
            "post-trade coaching",
            "trade coach",
            "trade coaching",
            "performance coach",
            "trade-performance-coach",
            # JA
            "ジャーナル",
            "トレード記録",
            "トレードの記録",
            "売買記録",
            "振り返り",
            "ポストモーテム",
            "決済済み",
            "決済したトレード",
            "損切り後",
            "反省",
            "教訓",
            "トレードコーチ",
            "売買コーチ",
            "取引後レビュー",
            "トレード後レビュー",
        ),
        primary="trade-memory-loop",
        rationale="trade journaling / postmortem / post-trade coaching loop after a closed position",
    ),
    # Standalone position-sizing calculators (Issue #1101) — no dedicated
    # sizing workflow ships; route to trade-planning standalone suggestions
    # ordered with the matching calculator first, or a short comparison across
    # all three calculators when sizing intent is ambiguous. Placed last so
    # research, portfolio review, short-strategy, and full Shapiro workflows
    # keep precedence; no-api-path remains a constraint.
    Persona(
        name="position-sizing-calculator",
        any_terms=(
            # Direct skill IDs
            "position-sizer",
            "futures-position-sizer",
            "volatility-target-sizer",
            # EN equity & general sizing
            "position size",
            "position sizing",
            "size a position",
            "size my position",
            "size a stock",
            "size an equity",
            "size a trade",
            "size my trade",
            "how many shares",
            "shares can i buy",
            "shares should i buy",
            "shares to buy",
            "share count",
            "number of shares",
            "stop distance",
            "stop-loss distance",
            "atr sizing",
            "atr-based sizing",
            "kelly criterion",
            "fractional-share sizing",
            "fractional share sizing",
            # EN futures sizing
            "size a futures",
            "size futures",
            "futures sizing",
            "how many futures contracts",
            "futures contract sizing",
            "how many contracts",
            "contracts can i",
            "contracts should i",
            "contracts to trade",
            "contract count",
            # EN volatility-target sizing
            "volatility target",
            "volatility-target",
            "target volatility",
            "holding weight",
            "volatility sizing",
            "size by volatility",
            "size with volatility",
            # JA equity & general sizing
            "ポジションサイズ",
            "ポジションサイジング",
            "株数を計算",
            "株数計算",
            "何株買",
            "何株購入",
            "購入株数",
            "買付株数",
            "損切り幅から",
            "損切り幅で",
            "ケリー基準",
            # JA futures sizing
            "先物の枚数",
            "先物枚数",
            "先物ポジションサイズ",
            "先物のポジションサイズ",
            "枚数を計算",
            "枚数計算",
            "何枚買",
            "何枚取引",
            "コントラクト数",
            # JA volatility-target sizing
            "目標ボラティリティ",
            "ターゲットボラティリティ",
            "ボラティリティターゲット",
            "ボラティリティに合わせ",
            "保有比率を決め",
            "保有比率を計算",
            "保有ウェイト",
        ),
        gap_category="trade-planning",
        rationale=(
            "position sizing calculator — standalone local sizing tools "
            "(equity shares, futures contracts, or volatility-targeted holding weight); "
            "no dedicated sizing workflow shipped"
        ),
    ),
)
_SIZING_PERSONA = next(p for p in PERSONAS if p.name == "position-sizing-calculator")


# ---------------------------------------------------------------------------
# Engine
# ---------------------------------------------------------------------------


@dataclass
class Recommendation:
    query: str
    rationale: list[str] = field(default_factory=list)


def normalize_query(query: str) -> str:
    return " ".join(query.lower().split())


def match_personas(query: str) -> list[Persona]:
    """Return all matching personas in deterministic first-match order."""
    norm = normalize_query(query)
    return [persona for persona in PERSONAS if persona.matches(norm, query)]


def _routing_diagnostics(matches: list[Persona]) -> dict[str, Any]:
    candidates = [persona.name for persona in matches]
    if not matches:
        return {
            "status": "fallback",
            "selected_persona": None,
            "candidate_personas": [],
            "explanation": "No persona matched; used the universal beginner fallback.",
        }
    selected = matches[0].name
    if len(matches) == 1:
        return {
            "status": "exact",
            "selected_persona": selected,
            "candidate_personas": candidates,
            "explanation": f"Matched persona '{selected}'.",
        }
    return {
        "status": "ambiguous",
        "selected_persona": selected,
        "candidate_personas": candidates,
        "explanation": (
            f"Multiple personas matched; selected the first ordered persona '{selected}'."
        ),
    }


def workflow_paid_api_reason(
    workflow: dict[str, Any], skills_by_id: dict[str, dict[str, Any]]
) -> str | None:
    """Return a human reason if the workflow needs a paid API, else None.

    'mixed' api_profile is NEVER trusted on its own — required-skill
    credentials are always inspected.
    """
    if workflow.get("api_profile") in API_REQUIRED_PROFILES:
        return f"api_profile is {workflow['api_profile']}"
    for sid in workflow.get("required_skills") or []:
        skill = skills_by_id.get(sid)
        if not skill:
            continue
        for ig in skill.get("integrations") or []:
            if ig.get("id") in PAID_INTEGRATION_IDS and ig.get("requirement") == "required":
                return f"required skill '{sid}' needs {ig['id']} (required)"
    return None


def dominant_category(workflow: dict[str, Any], skills_by_id: dict[str, dict[str, Any]]) -> str:
    """Skillset = the skills-index category of the workflow's FIRST required skill.

    First-required-skill (not most-common) is the contract rule: e.g.
    swing-opportunity-daily's required skills span swing-opportunity /
    trade-planning / trade-memory; only the first (vcp-screener →
    swing-opportunity) yields the contract-correct skillset.
    """
    for sid in workflow.get("required_skills") or []:
        skill = skills_by_id.get(sid)
        if skill:
            return skill.get("category", "meta")
    return "meta"


def _workflow_public_view(workflow: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": workflow["id"],
        "display_name": workflow["display_name"],
        "cadence": workflow["cadence"],
        "estimated_minutes": workflow["estimated_minutes"],
        "api_profile": workflow["api_profile"],
        "difficulty": workflow["difficulty"],
        "required_skills": list(workflow["required_skills"]),
        "optional_skills": list(workflow["optional_skills"]),
        "prerequisite_workflows": list(workflow["prerequisite_workflows"]),
    }


def _skillset_manifest_view(ss: dict[str, Any]) -> dict[str, Any]:
    # PR-N3: 5-key public view of a skillset manifest (no `id` — the id lives
    # on the outer skillset object). Mirrors _workflow_public_view. List order
    # is preserved from the manifest YAML (meaningful authored order).
    return {
        "display_name": ss["display_name"],
        "required_skills": list(ss["required_skills"]),
        "recommended_skills": list(ss["recommended_skills"]),
        "optional_skills": list(ss["optional_skills"]),
        "related_workflows": list(ss["related_workflows"]),
    }


def _skillset(
    category: str,
    skillset_ids: frozenset[str],
    skillsets_by_id: dict[str, dict[str, Any]],
    *,
    primary_workflow_id: str | None = None,
) -> dict[str, Any]:
    # PR-N2: "active" iff a skillsets/<category>.yaml manifest exists (its id
    # == the skills-index category). Honest-gap categories have no manifest
    # → "deferred". PR-N3: `manifest` is ALWAYS present (symmetric schema) —
    # the 5-key view when active, else None.
    #
    # Issue #244 rebase review: category is just the FIRST required skill's
    # skills-index category (dominant_category()) — it can coincidentally
    # collide with a manifest that was purpose-built for a DIFFERENT
    # workflow. E.g. shapiro-contrarian's first required skill,
    # cot-contrarian-detector, is category=market-regime, but the
    # market-regime skillset manifest was authored for market-regime-daily's
    # own 3 skills (its related_workflows), not shapiro-contrarian's 6. When
    # `primary_workflow_id` is given, the manifest is only "active" if it
    # actually names that workflow in `related_workflows` — otherwise this
    # behaves exactly like an honest-gap category (deferred, manifest=None),
    # which is what keeps setup_bundle() from silently replacing a
    # multi-category workflow's own required_skills with an unrelated
    # manifest's.
    manifest = skillsets_by_id.get(category) if category in skillset_ids else None
    active = manifest is not None and (
        primary_workflow_id is None or primary_workflow_id in manifest["related_workflows"]
    )
    return {
        "id": category,
        "source": "skills-index.category",
        "manifest_status": "active" if active else "deferred",
        "manifest": _skillset_manifest_view(manifest) if active else None,
    }


def _ordered_unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


def _setup_bundle(
    skillset_id: str,
    skillset_manifest: dict[str, Any] | None,
    primary_wf: dict[str, Any] | None,
    secondary_wfs: list[dict[str, Any]],
) -> dict[str, Any]:
    """Deterministic install union over the primary skillset/workflow + every
    secondary workflow. `skillset_id` is threaded explicitly because the 5-key
    manifest view has no `id`. Tier precedence: required > recommended >
    optional (a skill never appears in two tiers). Order: primary first, then
    secondaries in order. Pure function of metadata → parity-safe."""
    required: list[str] = []
    recommended: list[str] = []
    optional: list[str] = []
    sources: list[str] = []

    if skillset_manifest is not None:
        required += skillset_manifest["required_skills"]
        recommended += skillset_manifest["recommended_skills"]
        optional += skillset_manifest["optional_skills"]
        sources.append(f"skillset:{skillset_id}")
    elif primary_wf is not None:
        required += primary_wf["required_skills"]
        optional += primary_wf["optional_skills"]
        sources.append(f"workflow:{primary_wf['id']}")

    for wf in secondary_wfs:
        required += wf["required_skills"]
        optional += wf["optional_skills"]
        sources.append(f"workflow:{wf['id']}")

    required = _ordered_unique(required)
    req_set = set(required)
    recommended = [s for s in _ordered_unique(recommended) if s not in req_set]
    rec_set = set(recommended)
    optional = [s for s in _ordered_unique(optional) if s not in req_set and s not in rec_set]
    return {
        "required": required,
        "recommended": recommended,
        "optional": optional,
        "sources": sources,
    }


def _parse_time_budget(value: str | None) -> int | None:
    if not value or value == "any":
        return None
    digits = value.rstrip("m").strip()
    try:
        return int(digits)
    except ValueError:
        return None


def _order_secondary(
    ids: list[str],
    workflows_by_id: dict[str, dict[str, Any]],
    *,
    experience: str | None,
    time_budget: int | None,
) -> list[str]:
    """Deterministic secondary ordering + soft time-budget filter."""

    def sort_key(wid: str) -> tuple[Any, ...]:
        wf = workflows_by_id.get(wid, {})
        est = wf.get("estimated_minutes")
        est_key = est if isinstance(est, int) else 9999
        beginner_first = 0
        if experience == "beginner":
            beginner_first = 0 if wf.get("difficulty") == "beginner" else 1
        return (beginner_first, est_key, wid)

    ordered = sorted(dict.fromkeys(ids), key=sort_key)
    if time_budget is not None:
        ordered = [
            wid
            for wid in ordered
            if not isinstance(workflows_by_id.get(wid, {}).get("estimated_minutes"), int)
            or workflows_by_id[wid]["estimated_minutes"] <= time_budget
        ]
    return ordered


_CSV_INPUT_PATTERNS = (
    # CSV named as where the portfolio comes from. These always win.
    r"\bfrom\s+(?:an?\s+|my\s+|the\s+)?(?:[\w-]+\s+){0,2}csv\b",
    r"\b(?:import|upload|load|read|ingest|parse|using|use|based on)\b[^.;]{0,30}\bcsv\b",
    r"\b(?:holdings|positions|portfolio)\b[^.;]{0,20}\bin\s+(?:an?\s+)?csv\b",
    r"[\w/\\-]+\.csv\b",
    r"\bcsv\b[^.;]{0,20}\bfrom\s+(?:my|the|an?|your)\s+(?:[\w-]+\s+)?(?:broker|brokerage|bank|account)\b",
    r"csv\s*(?:から|を取り込|を取込|を読み込|を読込|をインポート|をアップロード|の保有|のポジション)",
    r"(?:保有|ポジション|銘柄).{0,10}csv",
    r"csv.{0,10}(?:取り込|取込|読み込|インポート|アップロード)",
)
_CSV_OUTPUT_PATTERNS = (
    r"\b(?:export|save|write|send|output|email|mail)\b[^.;]{0,25}\bcsv\b",
    r"\bdownload\s+(?:the\s+|my\s+)?(?:results?|report|summary)\b[^.;]{0,25}\bcsv\b",
    r"\b(?:results?|reports?|summary|output|give|send|show|return|provide|deliver)\b[^.;]{0,25}\bas\s+(?:an?\s+)?csv\b",
    r"\b(?:to|into)\s+(?:an?\s+)?csv\b",
    r"\bcsv\s+(?:export|output|report)\b",
    r"csv\s*(?:に|で)\s*(?:出力|保存|書き出|エクスポート)",
    r"csv\s*を\s*(?:出力|エクスポート|書き出)",
)
_SAVED_SOURCE = (
    r"saved\s+(?:(?:alpaca|broker|brokerage|portfolio|local)\s+){0,2}"
    r"(?:positions?|holdings|snapshot|json)(?:\s+(?:snapshot|json))?(?:\s+file)?"
)
_LOCAL_SOURCE = rf"(?:{_SAVED_SOURCE}|csv|json|snapshot)"
# Matching is keyword based. A misread negation falls through to the full route,
# which is safer than telling someone to supply a file they said they lack.
_NEGATED_SOURCE_RE = re.compile(
    # Cue before the source, unless the clause turns to something else first:
    # "I don't have Alpaca so use my CSV" still names the CSV as the source.
    r"\b(?:not|without|no|never|lack|instead\s+of|rather\s+than"
    r"|(?:don|doesn|won|can|haven|hasn|didn)['’]?t|cannot)\b"
    r"(?:(?!alpaca|\bapi\b|broker|account|\bbut\b|\bso\b|\bjust\b|\bonly\b)[^.;,!?]){0,40}?"
    + _LOCAL_SOURCE
    + r"\b"
    # Cue after the source.
    r"|\b" + _LOCAL_SOURCE + r"\s+(?:file\s+)?(?:is\s+|are\s+)?"
    r"(?:not\b|isn['’]?t\b|aren['’]?t\b|unavailable\b|unnecessary\b)"
    # Japanese places the negation after the source.
    r"|(?:csv|json|保存.{0,6}(?:ポジション|保有))\s*(?:ファイル)?\s*(?:から)?\s*(?:の用意)?\s*"
    r"(?:は|を|が)?\s*"
    r"(?:使わ|使用せず|使用しない|使いたくない|なし|無し|ない|無い|ありません"
    r"|持っていません|持ってない|持っていない|不要|以外|ではなく|じゃなく)"
)
_SAVED_FILE_PATTERNS = (
    r"\bsaved\s+(?:(?:alpaca|broker|brokerage|portfolio|local)\s+){0,2}"
    r"(?:positions?|holdings|snapshot|json)\b",
    r"\b(?:positions?|holdings|snapshot)[\w-]*\.json\b",
    r"保存.{0,15}(?:ポジション|保有|json|スナップショット)",
)
# With output wording present, require a source cue: a bare saved noun or
# holdings.json can instead name the requested output. Do not reorder the broad
# saved-file patterns above the output check.
_EXPLICIT_SAVED_INPUT_RE = re.compile(
    r"\b(?:from|using|use|read|load|import)\s+(?:an?\s+|my\s+|the\s+)?"
    rf"(?:{_SAVED_SOURCE}\b|(?:positions?|holdings|snapshot)[\w-]*\.json\b)"
    r"|\b(?:holdings|positions|portfolio)\s+in\s+(?:my\s+|the\s+)?"
    r"(?:positions?|holdings|snapshot)[\w-]*\.json\b"
    r"|保存[^。；、,;.!?]{0,15}(?:ポジション|保有|json|スナップショット)"
    r"(?:json)?\s*(?:から|で\s*(?:(?:ポートフォリオ|保有(?:銘柄)?|ポジション)を?\s*)?"
    r"(?:確認|見直|レビュー|分析)|を読み込|を読込|を取り込|を取込)"
)
_JSON_SOURCE_PATTERNS = (
    r"\bfrom\s+(?:an?\s+|my\s+|the\s+)?(?:[\w-]+\s+){0,3}json\b",
    r"json\s*(?:から|を取り込|を取込|を読み込|を読込|の保有|のポジション)",
    r"(?:保有|ポジション).{0,15}json",
)
_LIVE_JSON_RE = re.compile(
    r"\b(?:live|api|feed|stream|pull(?:ing)?|fetch(?:ing)?)\b|ライブ|リアルタイム"
)
_JSON_OUTPUT_RE = re.compile(
    r"\b(?:export|save|write|send|output|email)\b[^.;]{0,30}json\b"
    r"|\bto\s+[\w/\\.-]*json\b"
    r"|json\s*(?:に|で)\s*(?:出力|保存|書き出|エクスポート)"
)
_HOLDINGS_GOAL_RE = re.compile(
    r"\b(?:holdings?|portfolio|positions?)\b|保有|ポートフォリオ|ポジション"
)

SIZING_CALCULATOR_IDS: tuple[str, ...] = (
    "position-sizer",
    "futures-position-sizer",
    "volatility-target-sizer",
)
_SIZING_DIRECT_ID_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("position-sizer", re.compile(r"(?<![a-z0-9-])position-sizer(?![a-z0-9-])")),
    ("futures-position-sizer", re.compile(r"(?<![a-z0-9-])futures-position-sizer(?![a-z0-9-])")),
    (
        "volatility-target-sizer",
        re.compile(r"(?<![a-z0-9-])volatility-target-sizer(?![a-z0-9-])"),
    ),
)
_SIZING_FUTURES_TERMS: tuple[str, ...] = (
    "futures",
    "future contract",
    "tick size",
    "tick value",
    "contract multiplier",
    "先物",
    "ティック",
    "乗数",
)
_SIZING_VOLATILITY_TERMS: tuple[str, ...] = (
    "volatility target",
    "volatility-target",
    "target volatility",
    "target vol",
    "vol target",
    "annual volatility",
    "annualized volatility",
    "realized volatility",
    "volatility sizing",
    "size by volatility",
    "size with volatility",
    "holding weight",
    "target weight",
    "price csv",
    "no-trade band",
    "trend multiplier",
    "目標ボラティリティ",
    "ターゲットボラティリティ",
    "ボラティリティターゲット",
    "ボラティリティに合わせ",
    "ボラティリティ目標",
    "保有比率",
    "保有ウェイト",
    "価格csv",
)
_SIZING_EQUITY_EXPLICIT_TERMS: tuple[str, ...] = (
    "how many shares",
    "shares can i",
    "shares should i",
    "shares to buy",
    "share count",
    "number of shares",
    "stock position",
    "equity position",
    "equity share",
    "long stock",
    "size a stock",
    "size an equity",
    "fractional share",
    "fractional-share",
    "kelly",
    "株数",
    "何株",
    "株式",
    "個別株",
    "ケリー",
)
_SIZING_STOP_DISTANCE_TERMS: tuple[str, ...] = (
    "stop distance",
    "stop-loss distance",
    "entry and stop",
    "entry price and stop",
    "atr",
    "損切り幅",
    "ストップ幅",
    "エントリーと損切り",
)
_SIZING_CONTRACT_UNIT = re.compile(r"\bcontracts?\b|枚")
_SIZING_CALCULATOR_GUIDANCE: dict[str, dict[str, str]] = {
    "position-sizer": {
        "scope": "equity shares for long stock trades using stop distance or ATR (or Kelly stats)",
        "inputs": (
            "account size, entry price, and stop price (or ATR and multiplier, "
            "or Kelly win/loss stats)"
        ),
    },
    "futures-position-sizer": {
        "scope": "futures contracts using verified tick and multiplier data",
        "inputs": (
            "symbol, direction, entry price, stop-loss, and account risk budget "
            "(or a contrarian-setup-gate READY_FOR_PLAN JSON plus entry)"
        ),
    },
    "volatility-target-sizer": {
        "scope": (
            "a holding weight and rebalance trade quantity using price history "
            "and a chosen annual volatility target"
        ),
        "inputs": (
            "price history CSV, chosen annual volatility target, weight cap, "
            "no-trade band, lookback, and periods per year"
        ),
    },
}


def _skill_suggestion(skill: dict[str, Any]) -> dict[str, str]:
    return {
        "id": skill["id"],
        "display_name": skill["display_name"],
        "category": skill["category"],
        "status": skill["status"],
    }


def _match_sizing_calculators(norm: str) -> list[str]:
    """Return matching sizing calculator IDs in canonical order."""
    direct = [skill_id for skill_id, pattern in _SIZING_DIRECT_ID_PATTERNS if pattern.search(norm)]
    if direct:
        return direct
    if _has_option_intent(norm):
        return []
    is_futures = any(term in norm for term in _SIZING_FUTURES_TERMS)
    is_vol_target = any(term in norm for term in _SIZING_VOLATILITY_TERMS)
    is_equity = any(term in norm for term in _SIZING_EQUITY_EXPLICIT_TERMS)
    is_stop_distance = any(term in norm for term in _SIZING_STOP_DISTANCE_TERMS)

    matched: list[str] = []
    if is_equity or (
        is_stop_distance
        and not is_futures
        and not is_vol_target
        and not _SIZING_CONTRACT_UNIT.search(norm)
    ):
        matched.append("position-sizer")
    if is_futures:
        matched.append("futures-position-sizer")
    if is_vol_target:
        matched.append("volatility-target-sizer")
    return matched


def _without_sizing_risk_budget(q: str) -> str:
    """Drop a portfolio risk budget only when the rest is a sizing goal.

    "...with 1% of my portfolio at risk" names a risk budget, not a portfolio
    review. The budget is removed only if the position-sizing persona (which
    owns the direct sizer IDs and sizing phrases) matches what remains, so a
    plain question such as "Is 1% of my portfolio at risk?" keeps its routing.
    Option intent is judged on the original text, because the budget pattern
    can consume the word "put".
    """
    if _has_option_intent(q) and not any(
        pattern.search(q) for _, pattern in _SIZING_DIRECT_ID_PATTERNS
    ):
        return q
    stripped = _RISK_BUDGET.sub(" ", q)
    if stripped == q:
        return q
    return stripped if _SIZING_PERSONA.matches(stripped) else q


def _sizing_calculator_summary(skill_id: str, skill: dict[str, Any]) -> str:
    guidance = _SIZING_CALCULATOR_GUIDANCE[skill_id]
    status_label = f" ({skill['status']})" if skill.get("status") else ""
    return f"{skill_id}{status_label}: {guidance['scope']}; required inputs: {guidance['inputs']}"


def _build_sizing_gap(
    norm: str,
    skills_by_id: dict[str, dict[str, Any]],
    rationale: list[str],
) -> tuple[list[dict[str, str]], str]:
    available = {
        sid: skills_by_id[sid]
        for sid in SIZING_CALCULATOR_IDS
        if sid in skills_by_id and skills_by_id[sid]["status"] != "deprecated"
    }
    matched_ids = [sid for sid in _match_sizing_calculators(norm) if sid in available]

    if len(matched_ids) == 1:
        target_id = matched_ids[0]
        target = available[target_id]
        rationale.append(
            f"standalone sizing calculator '{target_id}' ({target['status']}) — local offline calculation"
        )
        note = (
            "No dedicated sizing workflow shipped; run standalone skill "
            f"{_sizing_calculator_summary(target_id, target)}. "
            "Works locally with no API key. Navigator recommends the calculator only "
            "and does not compute a trade or change calculator risk rules."
        )
        return [_skill_suggestion(target)], note

    ordered_ids = _ordered_unique([*matched_ids, *available.keys()])
    suggested = [_skill_suggestion(available[sid]) for sid in ordered_ids]
    comparison = "; ".join(_sizing_calculator_summary(sid, available[sid]) for sid in ordered_ids)
    rationale.append(
        "ambiguous sizing intent — showing short comparison across standalone sizing calculators"
    )
    note = (
        "No dedicated sizing workflow shipped and sizing intent is ambiguous. "
        f"Compare standalone calculators (all offline, no API key): {comparison}. "
        "Navigator recommends the calculator only and does not compute a trade "
        "or change calculator risk rules."
    )
    return suggested, note


def _gap_skillset(
    matched: Persona | None, category: str, skillsets: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    # The research bundle serves a different workflow.
    if matched is not None and matched.standalone_skill:
        return _skillset(category, frozenset(), {})
    return _skillset(category, frozenset(skillsets), skillsets)


def _build_honest_gap_suggestions(
    matched: Persona | None,
    gap_category: str,
    norm: str,
    metadata: dict[str, Any],
    skills_by_id: dict[str, dict[str, Any]],
    rationale: list[str],
) -> tuple[list[dict[str, str]], str]:
    if matched is not None and matched.name == "position-sizing-calculator":
        return _build_sizing_gap(norm, skills_by_id, rationale)
    if matched is not None and matched.standalone_skill:
        skill = skills_by_id.get(matched.standalone_skill)
        if not skill or skill["status"] == "deprecated":
            return [], f"{matched.standalone_skill} is unavailable in the loaded metadata."
        if matched.standalone_skill == "research-sequence-runner":
            return [_skill_suggestion(skill)], (
                "Use research-sequence-runner with the backtesting bundle and an existing "
                "research journal. Check status before resuming. Final holdout access requires "
                "explicit release of one frozen request. No observation or trading starts."
            )
        if matched.standalone_skill == "trade-signal-monitor":
            return [_skill_suggestion(skill)], (
                "Use trade-signal-monitor with intraday snapshots and ranked or rules-only "
                "decisions. It tracks arrivals and expiry offline for human review. "
                "It sends no live alerts or orders."
            )
        if matched.standalone_skill == "adaptive-position-sizer":
            return [_skill_suggestion(skill)], (
                "Use adaptive-position-sizer offline to compare fixed and variable risk "
                "per trade on the same signals. Supply dated features, fills, session "
                "marks and a fixed-risk reference. This study does not size a live order."
            )
        if matched.standalone_skill == "ai-judgment-backtester":
            return [_skill_suggestion(skill)], (
                "Use ai-judgment-backtester offline to compare recorded AI judgments with "
                "the original rules and a feature-only ranking. Keep costs, capital and "
                "execution rules fixed. Report missing observations separately."
            )
        if matched.standalone_skill == "genetic-strategy-search":
            return [_skill_suggestion(skill)], (
                "Use genetic-strategy-search to compare rule evolution with random search "
                "on the same trial budget. Install strategy-signal-library alongside it for "
                "planning. Supply daily conditions, costs, dates, seeds and limits. Keep the "
                "final holdout outside this offline search."
            )
        return [_skill_suggestion(skill)], (
            "Use strategy-signal-library directly for offline research. Supply blueprint "
            "features, daily OHLCV, a session calendar, decision times and conditions. "
            "It explains historical observations without an API key and does not execute a backtest."
        )
    suggested = sorted(
        (
            _skill_suggestion(s)
            for s in metadata["skills"]
            if s["category"] == gap_category and s["status"] != "deprecated"
        ),
        key=lambda s: s["id"],
    )
    note = (
        f"No dedicated workflow shipped yet for this intent. Suggested "
        f"individual skills from the '{gap_category}' category; a workflow "
        f"manifest is deferred to a later phase."
    )
    return suggested, note


def _wants_csv_portfolio_input(norm: str) -> bool:
    """True when a CSV mention should be read as the portfolio *source* (#511).

    Any CSV mention defaults to "input", because Navigator cannot read files.
    The exception is a CSV that is clearly an output (export/save/send, JA
    CSVに出力) with no input pattern anywhere; input patterns win. A negated
    CSV ("not from a CSV", "don't use a CSV", CSVは使わず) is ignored. Naming
    Alpaca never matters on its own.
    """
    text = _NEGATED_SOURCE_RE.sub(" ", norm)
    if "csv" not in text:
        return False
    if any(re.search(pat, text) for pat in _CSV_INPUT_PATTERNS):
        return True
    return not any(re.search(pat, text) for pat in _CSV_OUTPUT_PATTERNS)


def _wants_saved_positions_input(norm: str) -> bool:
    """True when a saved positions file, not a live account, is the source."""
    text = _NEGATED_SOURCE_RE.sub(" ", norm)
    if _EXPLICIT_SAVED_INPUT_RE.search(text):
        return True
    # A Japanese source particle binds directly to JSON. The English generic
    # source pattern can span "from Alpaca to JSON", so keep it below the
    # output check. Retain the live/API/feed guard for unsaved JSON sources.
    if not _LIVE_JSON_RE.search(text) and re.search(_JSON_SOURCE_PATTERNS[1], text):
        return True
    if _JSON_OUTPUT_RE.search(text):
        return False
    if any(re.search(pat, text) for pat in _SAVED_FILE_PATTERNS):
        return True
    if _LIVE_JSON_RE.search(text):
        return False
    return any(re.search(pat, text) for pat in _JSON_SOURCE_PATTERNS)


def _research_goal(persona: Persona, norm: str) -> tuple[Persona, str | None]:
    """Prioritize forward observation, then rule search, then signal checks."""
    if any(term in norm for term in _SHADOW_MONITORING_TERMS):
        return replace(
            persona,
            primary="research-shadow-monitoring",
            rationale="compare recorded sessions with a registered forward test plan",
        ), (
            "Formal observation requires SHADOW_REVIEW_CANDIDATE with no blockers, "
            "prior human approval and a registered plan. Run scripts/research_shadow.py "
            "from the repository. This offline review never places or authorizes orders."
        )
    if any(term in norm for term in _SEQUENCE_TERMS):
        return replace(
            persona,
            primary=None,
            gap_category="strategy-research",
            standalone_skill="research-sequence-runner",
            rationale="resume offline research with a single final holdout release",
        ), None
    if any(term in norm for term in _ADAPTIVE_SIZING_TERMS):
        return replace(
            persona,
            primary=None,
            gap_category="strategy-research",
            standalone_skill="adaptive-position-sizer",
            rationale="compare fixed and adaptive risk per trade while keeping signals unchanged",
        ), None
    if any(term in norm for term in _AI_JUDGMENT_TERMS):
        return replace(
            persona,
            primary=None,
            gap_category="strategy-research",
            standalone_skill="ai-judgment-backtester",
            rationale="compare recorded AI judgments with paired intraday baselines after costs",
        ), None
    if any(term in norm for term in _GENETIC_SEARCH_TERMS):
        return replace(
            persona,
            primary=None,
            gap_category="strategy-research",
            standalone_skill="genetic-strategy-search",
            rationale="compare genetic and random searches for daily rules on equal budgets",
        ), None
    if any(term in norm for term in _TRADE_MONITOR_TERMS):
        return replace(
            persona,
            primary=None,
            gap_category="strategy-research",
            standalone_skill="trade-signal-monitor",
            rationale="track changes and expiry for intraday review candidates",
        ), None
    if any(term in norm for term in _SIGNAL_LIBRARY_TERMS):
        return replace(
            persona,
            primary=None,
            gap_category="strategy-research",
            standalone_skill="strategy-signal-library",
            rationale="evaluate historical conditions at the decision time with a standalone skill",
        ), None
    if any(term in norm for term in ("backtest", "back-test", "back test", "バックテスト")):
        return persona, (
            "This workflow does not execute a backtest. It evaluates metrics "
            "computed by a separate backtest tool using historical data. "
            "No-API path describes this workflow only; it does not verify "
            "the separate tool's dependencies or data."
        )
    return persona, None


def recommend(
    query: str,
    metadata: dict[str, Any],
    *,
    no_api: bool = False,
    time_budget: str | None = None,
    experience: str | None = None,
) -> dict[str, Any]:
    """Pure function: (query, metadata, constraints) -> stable result dict."""
    norm = normalize_query(query)
    skills_by_id = {s["id"]: s for s in metadata["skills"]}
    workflows_by_id = {w["id"]: w for w in metadata["workflows"]}
    skillsets_by_id = {s["id"]: s for s in (metadata.get("skillsets") or [])}
    skillset_ids = frozenset(skillsets_by_id)

    rationale: list[str] = []
    note: str | None = None
    honest_gap = False
    gap_category: str | None = None
    primary_id: str | None = None
    secondary_ids: list[str] = []

    matches = [persona for persona in PERSONAS if persona.matches(norm, query)]
    matched = matches[0] if matches else None
    routing_diagnostics = _routing_diagnostics(matches)
    no_api_intent = any(persona.name == "no-api-path" for persona in matches)
    if no_api_intent:
        no_api = True
        # "without API" is a constraint on a substantive goal when both are
        # present, not a reason to replace that goal with the generic path.
        substantive = next((p for p in matches if p.name != "no-api-path"), None)
        if matched is not None and matched.name == "no-api-path" and substantive is not None:
            matched = substantive
            routing_diagnostics["selected_persona"] = substantive.name
            routing_diagnostics["explanation"] = (
                f"No-API intent is a constraint; selected goal persona '{substantive.name}'."
            )
    if matched is not None and matched.name == "strategy-researcher":
        matched, note = _research_goal(matched, norm)
    local_portfolio_input = (
        matched is not None
        and matched.primary == "core-portfolio-weekly"
        and (_wants_csv_portfolio_input(norm) or _wants_saved_positions_input(norm))
    )
    offline_workflow_id = "portfolio-holdings-review"
    offline_workflow_available = offline_workflow_id in workflows_by_id
    goal_workflow_id = matched.primary if matched is not None else None
    if local_portfolio_input and offline_workflow_available:
        goal_workflow_id = offline_workflow_id
    goal_workflow = workflows_by_id.get(goal_workflow_id) if goal_workflow_id else None
    goal_match: dict[str, Any] = {
        "persona": matched.name if matched is not None else None,
        "workflow": _workflow_public_view(goal_workflow) if goal_workflow else None,
        "runnability": "unmatched" if matched is None else "unshipped",
        "missing_requirements": [],
    }
    alternative_workflow: dict[str, Any] | None = None

    if matched is not None:
        rationale.append(f"matched persona: {matched.name} — {matched.rationale}")
        if matched.no_api:
            no_api = True
        if matched.gap_category is not None:
            honest_gap = True
            gap_category = matched.gap_category
        else:
            primary_id = goal_workflow_id
            secondary_ids = [] if local_portfolio_input else list(matched.secondary)
            if local_portfolio_input and offline_workflow_available:
                note = (
                    "Limited offline holdings allocation and per-position P&L only; "
                    "this is not a full account risk or brokerage review. Supply an actual "
                    "local file path and a timezone-aware --as-of timestamp to "
                    "portfolio-manager/scripts/review_csv.py; add --input-format alpaca-json "
                    "for a saved Alpaca positions file. Navigator does not read or "
                    "validate holdings files; workflow eligibility is a recommendation, "
                    "not confirmation of valid, complete or fresh input."
                )
                rationale.append(
                    "Local portfolio file selects the limited offline holdings workflow"
                )
    else:
        # Truly unmapped input: graceful beginner default (NOT honest-gap).
        primary_id = "market-regime-daily"
        rationale.append(
            "no specific intent matched — defaulting to the beginner-friendly market-regime on-ramp"
        )
        note = (
            "Query did not match a known persona; showing the universal "
            "beginner starting point. Rephrase with your goal (e.g. 'swing "
            "trading', 'dividend stocks', 'no API path') for a targeted "
            "recommendation."
        )

    time_budget_min = _parse_time_budget(time_budget)

    # ---- honest-gap branch -------------------------------------------------
    if honest_gap and gap_category is not None:
        suggested, note = _build_honest_gap_suggestions(
            matched, gap_category, norm, metadata, skills_by_id, rationale
        )
        gap_skillset = _gap_skillset(matched, gap_category, skillsets_by_id)
        operational_roles = _operational_role_map(
            [skill["id"] for skill in suggested], skills_by_id
        )
        return _finalize_result(
            query=query,
            primary=None,
            secondary=[],
            skillset=gap_skillset,
            # Honest gap: no manifest, no primary, no secondary → empty bundle.
            # The actionable install list for a gap is `suggested_skills`.
            setup_bundle=_setup_bundle(gap_skillset["id"], gap_skillset["manifest"], None, []),
            suggested_skills=suggested,
            operational_roles=operational_roles,
            no_api=no_api,
            no_api_path=None,  # honest gap has no path — contract column "—"
            honest_gap=True,
            note=note,
            rationale=rationale,
            routing_diagnostics=routing_diagnostics,
            goal_match=goal_match,
            alternative_workflow=None,
        )

    # ---- workflow branch ---------------------------------------------------
    assert primary_id is not None  # set in every non-gap path above

    missing_requirements: list[dict[str, str]] = []
    dropped_secondary: list[dict[str, str]] = []
    if no_api:
        reason = workflow_paid_api_reason(workflows_by_id.get(primary_id, {}), skills_by_id)
        if reason is not None:
            missing_requirements.append({"kind": "paid_api", "id": primary_id, "detail": reason})
        kept_secondary: list[str] = []
        for wid in secondary_ids:
            drop_reason = workflow_paid_api_reason(workflows_by_id.get(wid, {}), skills_by_id)
            if drop_reason is None:
                kept_secondary.append(wid)
            else:
                dropped_secondary.append({"id": wid, "reason": f"requires paid API: {drop_reason}"})
        secondary_ids = kept_secondary

    # A stale or incomplete snapshot must not silently send a CSV source to
    # the broader brokerage workflow. The recommender itself never reads files.
    if local_portfolio_input and not offline_workflow_available:
        missing_requirements.append(
            {
                "kind": "unsupported_capability",
                "id": "portfolio_csv_review",
                "detail": "No shipped CSV portfolio-review workflow in the loaded metadata (#512)",
            }
        )

    if missing_requirements:
        goal_match["runnability"] = "blocked"
        goal_match["missing_requirements"] = missing_requirements
        routing_diagnostics["status"] = "unavailable"
        routing_diagnostics["explanation"] = (
            f"Matched persona '{matched.name}', but goal workflow '{goal_workflow_id}' "
            "is unavailable: " + "; ".join(item["detail"] for item in missing_requirements)
        )
        rationale.append(routing_diagnostics["explanation"])
        limited = workflows_by_id.get(offline_workflow_id)
        if (
            no_api
            and goal_workflow_id == "core-portfolio-weekly"
            and limited is not None
            and workflow_paid_api_reason(limited, skills_by_id) is None
            and _HOLDINGS_GOAL_RE.search(norm)
            and not _NEGATED_SOURCE_RE.search(norm)
        ):
            alternative_workflow = {
                "workflow": _workflow_public_view(limited),
                "relationship": "limited_alternative",
                "no_api_path": True,
                "explanation": (
                    "Reviews a local CSV or saved positions JSON for gross allocation and "
                    "per-position P&L; not a full brokerage review"
                ),
            }
        elif no_api:
            fallback = workflows_by_id.get("market-regime-daily")
            if fallback is not None and workflow_paid_api_reason(fallback, skills_by_id) is None:
                alternative_workflow = {
                    "workflow": _workflow_public_view(fallback),
                    "relationship": "different_goal",
                    "no_api_path": True,
                    "explanation": "General market-regime on-ramp; does not serve the requested goal",
                }
        category = dominant_category(goal_workflow, skills_by_id) if goal_workflow else "meta"
        skillset = _skillset(
            category, skillset_ids, skillsets_by_id, primary_workflow_id=goal_workflow_id
        )
        return _finalize_result(
            query=query,
            primary=None,
            secondary=[],
            skillset=skillset,
            setup_bundle={"required": [], "recommended": [], "optional": [], "sources": []},
            suggested_skills=[],
            operational_roles={},
            no_api=no_api,
            no_api_path=None,
            honest_gap=True,
            note="The matched goal has no usable workflow under the stated constraints.",
            rationale=rationale,
            routing_diagnostics=routing_diagnostics,
            goal_match=goal_match,
            alternative_workflow=alternative_workflow,
            dropped_secondary_workflows=dropped_secondary,
        )

    if matched is not None:
        goal_match["runnability"] = "eligible"

    primary_wf = workflows_by_id.get(primary_id)
    if primary_wf is None:
        raise MetadataError(f"recommended workflow '{primary_id}' not in metadata")

    secondary_ids = [wid for wid in secondary_ids if wid != primary_id]
    secondary_ids = _order_secondary(
        secondary_ids,
        workflows_by_id,
        experience=experience,
        time_budget=time_budget_min,
    )

    skillset = _skillset(
        dominant_category(primary_wf, skills_by_id),
        skillset_ids,
        skillsets_by_id,
        primary_workflow_id=primary_wf["id"],
    )
    rationale.append(
        f"skillset '{skillset['id']}' = category of "
        f"'{primary_wf['required_skills'][0]}' "
        f"(first required skill of {primary_wf['id']})"
        if primary_wf["required_skills"]
        else f"skillset '{skillset['id']}'"
    )
    if (
        time_budget_min is not None
        and isinstance(primary_wf["estimated_minutes"], int)
        and primary_wf["estimated_minutes"] > time_budget_min
    ):
        rationale.append(
            f"note: primary needs ~{primary_wf['estimated_minutes']}m, over "
            f"your {time_budget_min}m budget — it stays primary as the best "
            f"intent match"
        )

    # no_api_path = the WHOLE recommended path (primary + every secondary)
    # works without paid API keys. This is the contract's "no-API" column
    # (distinct from `no_api`, which is the request-side constraint flag):
    # e.g. Q1/Q2 both recommend market-regime-daily, but Q1 also pulls in
    # fmp-required swing-opportunity-daily so its path is NOT no-API.
    no_api_path = workflow_paid_api_reason(primary_wf, skills_by_id) is None and all(
        workflow_paid_api_reason(workflows_by_id[wid], skills_by_id) is None
        for wid in secondary_ids
    )

    primary_view = _workflow_public_view(primary_wf)
    secondary_views = [_workflow_public_view(workflows_by_id[wid]) for wid in secondary_ids]

    setup_bundle = _setup_bundle(
        skillset["id"], skillset["manifest"], primary_view, secondary_views
    )
    setup_ids = setup_bundle["required"] + setup_bundle["recommended"] + setup_bundle["optional"]
    return _finalize_result(
        query=query,
        primary=primary_view,
        secondary=secondary_views,
        skillset=skillset,
        # Actionable install union: primary skillset (or primary workflow if no
        # manifest) + EVERY secondary workflow — so a multi-workflow rec never
        # drops a secondary's skills (e.g. Q1 keeps vcp-screener).
        setup_bundle=setup_bundle,
        suggested_skills=[],
        operational_roles=_operational_role_map(setup_ids, skills_by_id),
        no_api=no_api,
        no_api_path=no_api_path,
        honest_gap=False,
        note=note,
        rationale=rationale,
        routing_diagnostics=routing_diagnostics,
        goal_match=goal_match,
        alternative_workflow=alternative_workflow,
        dropped_secondary_workflows=dropped_secondary,
    )


def _finalize_result(
    *,
    query: str,
    primary: dict[str, Any] | None,
    secondary: list[dict[str, Any]],
    skillset: dict[str, Any],
    setup_bundle: dict[str, Any],
    suggested_skills: list[dict[str, str]],
    operational_roles: dict[str, dict[str, str]],
    no_api: bool,
    no_api_path: bool | None,
    honest_gap: bool,
    note: str | None,
    rationale: list[str],
    routing_diagnostics: dict[str, Any],
    goal_match: dict[str, Any],
    alternative_workflow: dict[str, Any] | None,
    dropped_secondary_workflows: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    return {
        "query": query,
        "primary_workflow": primary,
        "secondary_workflows": secondary,
        "skillset": skillset,
        "setup_bundle": setup_bundle,
        "suggested_skills": suggested_skills,
        "operational_roles": operational_roles,
        "no_api": no_api,
        "no_api_path": no_api_path,
        "honest_gap": honest_gap,
        "note": note,
        "rationale": rationale,
        "routing_diagnostics": routing_diagnostics,
        "goal_match": goal_match,
        "alternative_workflow": alternative_workflow,
        "dropped_secondary_workflows": dropped_secondary_workflows or [],
        "setup_path_ref": SETUP_PATH_REF,
    }


def _operational_role_map(
    skill_ids: list[str], skills_by_id: dict[str, dict[str, Any]]
) -> dict[str, dict[str, str]]:
    """Return stable role metadata for every selected or suggested skill."""
    result: dict[str, dict[str, str]] = {}
    for skill_id in sorted(set(skill_ids)):
        role = skills_by_id.get(skill_id, {}).get("operational_role")
        normalized = role if isinstance(role, dict) else {"type": "unknown"}
        view = {"type": str(normalized.get("type") or "unknown")}
        rationale = normalized.get("rationale")
        if isinstance(rationale, str) and rationale.strip():
            view["rationale"] = rationale.strip()
        result[skill_id] = view
    return result


def dumps(result: dict[str, Any]) -> str:
    """Canonical, idempotent JSON string (stable bytes for golden tests)."""
    return json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


# ---------------------------------------------------------------------------
# Text rendering (for SKILL.md narration; tests use --format json)
# ---------------------------------------------------------------------------


def render_text(result: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append(f"Query: {result['query']}")
    diagnostics = result["routing_diagnostics"]
    candidates = ", ".join(diagnostics["candidate_personas"]) or "none"
    lines.append(
        f"Routing: {diagnostics['status']} (selected={diagnostics['selected_persona'] or 'none'}; "
        f"candidates={candidates}) — {diagnostics['explanation']}"
    )
    goal = result["goal_match"]
    goal_wf = goal["workflow"]
    lines.append(
        f"Goal match: {goal['persona'] or 'none'}; "
        f"workflow={goal_wf['id'] if goal_wf else 'none'}; "
        f"runnability={goal['runnability']}"
    )
    for requirement in goal["missing_requirements"]:
        lines.append(f"  Missing requirement ({requirement['kind']}): {requirement['detail']}")
    if result["honest_gap"]:
        if goal["runnability"] == "unshipped":
            lines.append(f"Recommended workflow: (none shipped — {result['skillset']['id']})")
            lines.append("Suggested skills:")
            for s in result["suggested_skills"]:
                status = s.get("status")
                status_suffix = f" [{status}]" if status and status != "production" else ""
                lines.append(f"  - {s['display_name']} ({s['id']}){status_suffix}")
        else:
            lines.append("Recommended workflow: (none usable for the requested goal)")
            lines.append(f"Skillset: {result['skillset']['id']}")
    else:
        pw = result["primary_workflow"]
        lines.append(
            f"Primary workflow: {pw['display_name']} ({pw['id']}) — "
            f"{pw['cadence']}, ~{pw['estimated_minutes']}m, "
            f"api_profile={pw['api_profile']}"
        )
        for sw in result["secondary_workflows"]:
            lines.append(f"Secondary: {sw['display_name']} ({sw['id']})")
        for dropped in result["dropped_secondary_workflows"]:
            lines.append(f"Dropped secondary (no-API): {dropped['id']} — {dropped['reason']}")
        lines.append(
            f"Skillset: {result['skillset']['id']} "
            f"(manifest_status={result['skillset']['manifest_status']})"
        )
        man = result["skillset"]["manifest"]
        if man is not None:
            lines.append(f"  Skillset manifest: {man['display_name']}")
            lines.append(f"    Required:    {', '.join(man['required_skills']) or '—'}")
            lines.append(f"    Recommended: {', '.join(man['recommended_skills']) or '—'}")
            lines.append(f"    Optional:    {', '.join(man['optional_skills']) or '—'}")
            lines.append(f"    Related workflows: {', '.join(man['related_workflows']) or '—'}")
    sb = result["setup_bundle"]
    if result["honest_gap"]:
        lines.append(
            "Setup bundle: (use suggested skills above)"
            if goal["runnability"] == "unshipped"
            else "Setup bundle: (none for the blocked goal)"
        )
    else:
        lines.append("Setup bundle:")
        lines.append(f"  Required:    {', '.join(sb['required']) or '—'}")
        lines.append(f"  Recommended: {', '.join(sb['recommended']) or '—'}")
        lines.append(f"  Optional:    {', '.join(sb['optional']) or '—'}")
        lines.append(f"  Sources:     {', '.join(sb['sources']) or '—'}")
    lines.append("Operational roles:")
    for skill_id, role in result["operational_roles"].items():
        rationale = role.get("rationale")
        suffix = f" — {rationale}" if rationale else ""
        lines.append(f"  - {skill_id}: {role['type']}{suffix}")
    if result["no_api_path"] is None:
        lines.append("No-API path: n/a (no usable recommendation for the goal)")
    else:
        lines.append(
            f"No-API path: {'yes' if result['no_api_path'] else 'no'} (works without paid API keys)"
        )
    lines.append(f"No-API mode requested: {result['no_api']}")
    alternative = result["alternative_workflow"]
    if alternative is not None:
        label = (
            "Limited alternative"
            if alternative["relationship"] == "limited_alternative"
            else "Different-goal alternative"
        )
        lines.append(
            f"{label}: {alternative['workflow']['display_name']} "
            f"({alternative['workflow']['id']}) — {alternative['explanation']}"
        )
    if result["note"]:
        lines.append(f"Note: {result['note']}")
    lines.append("Why:")
    for r in result["rationale"]:
        lines.append(f"  - {r}")
    lines.append(f"Setup path: {result['setup_path_ref']}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Recommend a trading workflow / skillset / setup path from a natural-language goal."
        )
    )
    parser.add_argument("--query", required=True, help="Natural-language trading goal")
    parser.add_argument(
        "--no-api",
        action="store_true",
        help="Only recommend workflows that work without paid API keys",
    )
    parser.add_argument(
        "--time-budget",
        choices=["15m", "30m", "60m", "90m", "any"],
        default="any",
        help="Daily time budget (soft tie-break / secondary filter)",
    )
    parser.add_argument(
        "--experience",
        choices=["beginner", "intermediate", "advanced"],
        default=None,
        help="Experience level (soft tie-break)",
    )
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format")
    parser.add_argument(
        "--project-root",
        type=Path,
        default=Path.cwd(),
        help="Repository root for the SSoT (default: cwd). Falls back to the "
        "bundled snapshot when the SSoT is absent (Claude Web App).",
    )
    args = parser.parse_args(argv)

    if not args.query or not args.query.strip():
        print("ERROR: --query must not be empty", file=sys.stderr)
        return 1

    try:
        metadata, source = resolve_metadata(args.project_root)
    except MetadataError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    result = recommend(
        args.query,
        metadata,
        no_api=args.no_api,
        time_budget=args.time_budget,
        experience=args.experience,
    )
    # Source is environment info, NOT part of the recommendation — keep it off
    # stdout so SSoT vs snapshot output stays byte-identical (parity invariant).
    print(f"metadata source: {source}", file=sys.stderr)

    # Redirected Windows stdout can use a legacy code page that cannot encode
    # Japanese queries. Keep both CLI formats in UTF-8, including pipes.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    if args.format == "json":
        sys.stdout.write(dumps(result))
    else:
        sys.stdout.write(render_text(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
