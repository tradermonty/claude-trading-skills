"""Single source of truth for the vendored ``fmp_client.py`` generator (Issue #115).

Each row declares which optional features a skill's emitted client includes. The
generator (``scripts/generate_fmp_client.py``) renders
``scripts/fmp_client/core_template.py.tmpl`` plus the listed extension blocks into
``skills/<skill>/scripts/fmp_client.py`` and copies
``scripts/fmp_client/compat_v3_to_stable.py.tmpl`` verbatim to
``skills/<skill>/scripts/_fmp_compat.py``.

The canonical core is the evolved vcp-screener client (``_last_error`` /
``_warn_fallback`` / ``shape_issue`` diagnostics). Family A's quote surface and
family B's API-budget surface are toggled by the ``has_quote`` / ``budget`` flags
so a single core serves both families.
"""

from __future__ import annotations

from dataclasses import dataclass

# Module-docstring "Features:" lines shared by every family-B client.
_FAMILY_B_FEATURES = (
    "- API call budget enforcement",
    "- Batch company profile support",
    "- Earnings calendar and historical price fetching",
)


@dataclass(frozen=True)
class SkillConfig:
    """Per-skill knobs that drive the generated ``fmp_client.py``."""

    skill: str  # skill directory name under skills/
    title: str  # module-docstring title line
    family: str  # "A" | "B" | "special"
    has_quote: bool  # family A: quote endpoint + get_quote/get_batch_quotes
    budget: bool  # family B: ApiCallBudgetExceeded + max_api_calls=200
    hist_days: int  # get_historical_prices default `days`
    hist_return_list: bool  # earnings: unwrap to list[dict] (else dict)
    has_compat: bool  # vendor _fmp_compat.py and import v3_to_stable
    feature_lines: tuple[str, ...]  # extra "- ..." module-docstring feature bullets
    class_constants: tuple[tuple[str, str], ...]  # (name, literal) class attributes
    extensions: tuple[str, ...]  # extension module names appended to the FMPClient body
    batch_days: int = 260  # get_batch_historical default `days` (family A only)
    standalone_template: str | None = None  # full-file template for PR2 special clients
    configurable_timeout: bool = False  # new targets may retain a per-instance timeout
    timeout_seconds: int = 30  # literal bound to ``self.timeout`` when configurable_timeout
    pair_history_validation: bool = False  # target-scoped guard before shared normalization
    refuse_redirects: bool = False  # a redirect would resend the apikey header to its target
    strict_history_rows: bool = False  # hand malformed EOD rows to the caller, never drop them
    query_auth: bool = False  # send FMP API key as ?apikey= instead of a header
    redaction_template: str = "redaction.py.tmpl"  # optional target-only diagnostic policy


_FAMILY_A_FEATURES = (
    "- Batch quote support",
    "- S&P 500 constituents fetching",
)


# Family B (budget) landed in PR1a; family A (quote) added in PR1b.
# PR2 adds the yfinance/fundamentals specials as generated standalone templates
# so the already-generated six clients remain byte-identical.
SKILLS: dict[str, SkillConfig] = {
    "pead-screener": SkillConfig(
        skill="pead-screener",
        title="FMP API Client for PEAD Screener",
        family="B",
        has_quote=False,
        budget=True,
        hist_days=90,
        hist_return_list=False,
        has_compat=True,
        feature_lines=_FAMILY_B_FEATURES,
        class_constants=(),
        extensions=("family_b_profiles", "market_cap_universe"),
    ),
    "earnings-trade-analyzer": SkillConfig(
        skill="earnings-trade-analyzer",
        title="FMP API Client for Earnings Trade Analyzer",
        family="B",
        has_quote=False,
        budget=True,
        hist_days=250,
        hist_return_list=True,
        has_compat=True,
        query_auth=True,
        feature_lines=_FAMILY_B_FEATURES,
        class_constants=(
            (
                "US_EXCHANGES",
                '["NYSE", "NASDAQ", "AMEX", "NYSEArca", "BATS", "NMS", "NGM", "NCM"]',
            ),
        ),
        extensions=("family_b_profiles",),
    ),
    "ibd-distribution-day-monitor": SkillConfig(
        skill="ibd-distribution-day-monitor",
        title="FMP API Client for IBD Distribution Day Monitor",
        family="B",
        has_quote=False,
        budget=True,
        hist_days=90,
        hist_return_list=False,
        has_compat=True,
        feature_lines=_FAMILY_B_FEATURES,
        class_constants=(),
        extensions=("family_b_profiles",),
    ),
    "vcp-screener": SkillConfig(
        skill="vcp-screener",
        title="FMP API Client for VCP Screener",
        family="A",
        has_quote=True,
        budget=False,
        hist_days=365,
        hist_return_list=False,
        has_compat=True,
        feature_lines=_FAMILY_A_FEATURES,
        class_constants=(),
        extensions=("sp500_constituents", "family_a_quote"),
        batch_days=260,
        refuse_redirects=True,
    ),
    "parabolic-short-trade-planner": SkillConfig(
        skill="parabolic-short-trade-planner",
        title="FMP API Client for Parabolic Short Trade Planner",
        family="A",
        has_quote=True,
        budget=False,
        hist_days=365,
        hist_return_list=False,
        has_compat=True,
        feature_lines=_FAMILY_A_FEATURES,
        class_constants=(),
        extensions=("sp500_constituents", "family_a_quote", "parabolic"),
        batch_days=260,
        refuse_redirects=True,
        strict_history_rows=True,
    ),
    "ftd-detector": SkillConfig(
        skill="ftd-detector",
        title="FMP API Client for FTD Detector",
        family="A",
        has_quote=True,
        budget=False,
        hist_days=365,
        hist_return_list=False,
        has_compat=False,
        feature_lines=("- Batch quote support",),
        class_constants=(),
        extensions=("family_a_quote", "ftd"),
        batch_days=50,
    ),
    "canslim-screener": SkillConfig(
        skill="canslim-screener",
        title="FMP API Client for CANSLIM Screener",
        family="special",
        has_quote=True,
        budget=False,
        hist_days=365,
        hist_return_list=False,
        has_compat=False,
        feature_lines=(),
        class_constants=(),
        extensions=(),
        standalone_template="canslim.py.tmpl",
    ),
    "macro-regime-detector": SkillConfig(
        skill="macro-regime-detector",
        title="FMP API Client for Macro Regime Detector",
        family="special",
        has_quote=False,
        budget=False,
        hist_days=600,
        hist_return_list=False,
        has_compat=False,
        feature_lines=(),
        class_constants=(),
        extensions=(),
        standalone_template="macro.py.tmpl",
    ),
    "market-top-detector": SkillConfig(
        skill="market-top-detector",
        title="FMP API Client for Market Top Detector",
        family="special",
        has_quote=True,
        budget=False,
        hist_days=365,
        hist_return_list=False,
        has_compat=False,
        feature_lines=(),
        class_constants=(),
        extensions=(),
        batch_days=50,
        standalone_template="market_top.py.tmpl",
    ),
    "us-undervalued-growth-screener": SkillConfig(
        skill="us-undervalued-growth-screener",
        title="FMP API Client for US Undervalued Growth Screener",
        family="special",
        has_quote=True,
        budget=False,
        hist_days=45,
        hist_return_list=False,
        has_compat=False,
        feature_lines=(),
        class_constants=(),
        extensions=(),
        standalone_template="garp.py.tmpl",
        query_auth=True,
    ),
    # ---- Issue #495 Batch A (calendars / simple GETs) ----
    "earnings-calendar": SkillConfig(
        skill="earnings-calendar",
        title="FMP API Client for Earnings Calendar",
        family="B",
        has_quote=False,
        budget=False,
        hist_days=90,
        hist_return_list=False,
        has_compat=True,
        query_auth=False,
        feature_lines=(
            "- Earnings calendar with report-time support (#352)",
            "- Per-symbol company profile fetching",
        ),
        class_constants=(),
        extensions=("family_b_profiles",),
    ),
    "economic-calendar-fetcher": SkillConfig(
        skill="economic-calendar-fetcher",
        title="FMP API Client for Economic Calendar Fetcher",
        family="B",
        has_quote=False,
        budget=False,
        hist_days=90,
        hist_return_list=False,
        has_compat=False,
        query_auth=False,
        feature_lines=("- Economic calendar fetch with strict 402/404 raise semantics",),
        class_constants=(),
        extensions=("economic_calendar",),
    ),
    "institutional-flow-tracker": SkillConfig(
        skill="institutional-flow-tracker",
        title="FMP API Client for Institutional Flow Tracker",
        family="B",
        has_quote=False,
        budget=False,
        hist_days=90,
        hist_return_list=False,
        has_compat=False,
        query_auth=False,
        feature_lines=(
            "- Company screener, 13F ownership summaries, and holder pages",
            "- Per-symbol company profile fetching",
        ),
        class_constants=(),
        extensions=("institutional_13f",),
    ),
    "cot-contrarian-detector": SkillConfig(
        skill="cot-contrarian-detector",
        title="FMP API Client for COT Contrarian Detector",
        family="B",
        has_quote=False,
        budget=False,
        hist_days=90,
        hist_return_list=False,
        has_compat=False,
        query_auth=False,
        feature_lines=(
            "- COT market list and report fetching with (data, error) contract",
            "- Value-based apikey redaction on error strings",
        ),
        class_constants=(),
        extensions=("cot_reports",),
    ),
    # ---- Issue #495 Batch B ----
    "value-dividend-screener": SkillConfig(
        skill="value-dividend-screener",
        title="FMP API Client for value-dividend-screener",
        family="B",
        has_quote=False,
        budget=False,
        hist_days=30,
        hist_return_list=True,
        has_compat=False,
        configurable_timeout=True,
        feature_lines=("- Stable-only dividend/value routing and response aliases",),
        class_constants=(("STABLE_URL", '"https://financialmodelingprep.com/stable"'),),
        extensions=("dividend_stable",),
    ),
    "dividend-growth-pullback-screener": SkillConfig(
        skill="dividend-growth-pullback-screener",
        title="FMP API Client for dividend-growth-pullback-screener",
        family="B",
        has_quote=False,
        budget=False,
        hist_days=30,
        hist_return_list=True,
        has_compat=False,
        configurable_timeout=True,
        feature_lines=("- Stable-only dividend/value routing and response aliases",),
        class_constants=(("STABLE_URL", '"https://financialmodelingprep.com/stable"'),),
        extensions=("dividend_stable",),
    ),
    "kanchi-dividend-sop": SkillConfig(
        skill="kanchi-dividend-sop",
        title="FMP API Client for kanchi-dividend-sop",
        family="B",
        has_quote=False,
        budget=False,
        hist_days=30,
        hist_return_list=True,
        has_compat=False,
        configurable_timeout=True,
        feature_lines=("- Stable-only dividend/value routing and response aliases",),
        class_constants=(("STABLE_URL", '"https://financialmodelingprep.com/stable"'),),
        extensions=("dividend_stable",),
    ),
}


def _stockbee(skill: str, hist_days: int) -> SkillConfig:
    """Issue #495 Batch C: budgeted family-B core + stable-only stockbee primitives."""
    return SkillConfig(
        skill=skill,
        title=f"FMP API Client for {skill}",
        family="B",
        has_quote=False,
        budget=True,
        hist_days=hist_days,
        hist_return_list=True,
        has_compat=False,
        feature_lines=("- Stable-only screener/EOD/quote primitives for stockbee adapters",),
        class_constants=(("STABLE_URL", '"https://financialmodelingprep.com/stable"'),),
        extensions=("stockbee_stable",),
    )


# ---- Issue #495 Batch C (stockbee family) ----
for _cfg in (
    _stockbee("stockbee-20pct-study", 320),
    _stockbee("stockbee-episodic-pivot-analyzer", 90),
    _stockbee("stockbee-exhaustion-hammer-screener", 120),
    _stockbee("stockbee-momentum-burst-screener", 80),
    _stockbee("stockbee-setup-fluency-trainer", 80),
):
    SKILLS[_cfg.skill] = _cfg
del _cfg


# ---- Issue #495 Batch D: pair-trade public adapters ----
SKILLS["pair-trade-screener"] = SkillConfig(
    skill="pair-trade-screener",
    title="FMP API Client for Pair Trade Screener",
    family="B",
    has_quote=False,
    budget=False,
    hist_days=730,
    hist_return_list=False,
    has_compat=False,
    pair_history_validation=True,
    feature_lines=("- Pair screener and unbounded historical transport adapters",),
    class_constants=(),
    extensions=("pair_trade",),
)

# ---- Issue #495 Batch D: signal-postmortem exact-range evidence ----
SKILLS["signal-postmortem"] = SkillConfig(
    skill="signal-postmortem",
    title="FMP API Client for Signal Postmortem",
    family="B",
    has_quote=False,
    budget=False,
    hist_days=30,
    hist_return_list=False,
    has_compat=False,
    query_auth=True,
    feature_lines=("- Exact-range raw historical evidence for postmortems",),
    class_constants=(),
    extensions=("postmortem_history",),
)

# ---- Issue #495 Batch D: technical-analyst weekly confirmation ----
SKILLS["technical-analyst"] = SkillConfig(
    skill="technical-analyst",
    title="FMP API Client for Technical Analyst",
    family="B",
    has_quote=False,
    budget=False,
    hist_days=365,
    hist_return_list=True,
    has_compat=False,
    query_auth=True,
    feature_lines=("- Stable-only explicit-range OHLC transport for weekly confirmation",),
    class_constants=(),
    extensions=("technical_eod",),
)

# ---- Issue #495 Batch D: downtrend exact-range screener/history adapters ----
SKILLS["downtrend-duration-analyzer"] = SkillConfig(
    skill="downtrend-duration-analyzer",
    title="FMP API Client for Downtrend Duration Analyzer",
    family="B",
    has_quote=False,
    budget=False,
    hist_days=365,
    hist_return_list=True,
    has_compat=False,
    query_auth=True,
    feature_lines=("- Stable-only screener and explicit-range OHLCV transport",),
    class_constants=(),
    extensions=("downtrend",),
)

# ---- Issue #495 Batch D: trader-memory-core daily close evidence ----
SKILLS["trader-memory-core"] = SkillConfig(
    skill="trader-memory-core",
    title="FMP API Client for Trader Memory Core",
    family="B",
    has_quote=False,
    budget=False,
    hist_days=365,
    hist_return_list=True,
    has_compat=False,
    query_auth=True,
    feature_lines=("- Exact-range raw price evidence for optional MAE/MFE",),
    class_constants=(),
    extensions=("memory_history",),
)


# Issue #495 Batch D: retain raw light-EOD evidence and static diagnostics.
SKILLS["news-reaction-failure-analyzer"] = SkillConfig(
    skill="news-reaction-failure-analyzer",
    title="FMP API Client for News Reaction Failure Analyzer",
    family="B",
    has_quote=False,
    budget=False,
    hist_days=140,
    hist_return_list=True,
    has_compat=False,
    query_auth=True,
    feature_lines=("- Exact-range stable light-EOD evidence with static diagnostics",),
    class_constants=(),
    extensions=("news_light_history",),
    redaction_template="static_redaction.py.tmpl",
)

# ---- Issue #495 Batch D: options pricing market-data helpers ----
SKILLS["options-strategy-advisor"] = SkillConfig(
    skill="options-strategy-advisor",
    title="FMP API Client for Options Strategy Advisor",
    family="B",
    has_quote=False,
    budget=False,
    hist_days=90,
    hist_return_list=True,
    has_compat=False,
    query_auth=True,
    feature_lines=("- Stable quote/profile and raw EOD evidence for pricing helpers",),
    class_constants=(),
    extensions=("options_market",),
)


# Final original #495 target: theme detector's quote, history and holdings.
SKILLS["theme-detector"] = SkillConfig(
    skill="theme-detector",
    title="FMP API Client for Theme Detector",
    family="B",
    has_quote=False,
    budget=False,
    hist_days=260,
    hist_return_list=True,
    has_compat=False,
    query_auth=True,
    configurable_timeout=True,
    timeout_seconds=15,
    feature_lines=("- Stable quote/full-EOD/holdings for the theme detector",),
    class_constants=(),
    extensions=("theme_market",),
    redaction_template="static_redaction.py.tmpl",
)
