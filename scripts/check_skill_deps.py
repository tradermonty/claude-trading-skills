#!/usr/bin/env python3
"""Enforce per-skill runtime dependency declarations (issue #330).

Every production skill with executable Python must ship a
``skills/<id>/requirements.txt`` that declares all third-party packages
its packaged ``scripts/`` import. CI installs the repository-wide dev
environment, which masks missing declarations via transitive packages;
this check compares the AST import inventory against the declaration so
a standalone ``.skill`` install fails closed instead of degrading
silently (cf. issue #311: missing ``yfinance`` produced an all-zero
regime report that ``exposure-coach`` consumed as valid input).

Requirement-line grammar (single canonical form)::

    <PEP 508 requirement without URL or environment marker (except the narrow #671 case below)>[  # optional: <reason>]

``# optional:`` marks a package the skill degrades without (fallback
path plus an absence test are then mandatory). Everything else is a
required dependency and must install in a clean room.

Fallback semantics (conservative by design): an import counts as a
fallback import when it sits in a ``try`` whose handler catches
ImportError — ``except Exception`` and bare ``except`` count too. A
handler counts as aborting (so the entry must stay required) when it
contains any ``raise`` or any ``.exit()`` call, even inside a nested
``def``; over-declaring as required is always fail-safe. Non-stdlib,
non-first-party imports absent from IMPORT_TO_DIST are errors, never
silent passes.

Subcommands:
  check   fail closed on missing manifests, undeclared imports, stale
          entries, and optional entries without a fallback + test.
  report  machine-readable JSON of the same inventory (warnings included).
  smoke   offline packaged-skill smoke: the committed ``.skill`` must
          contain byte-identical ``requirements.txt`` and compilable
          scripts. No pip, no venv, no network.
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from packaging.requirements import InvalidRequirement, Requirement

ROOT = Path(__file__).resolve().parents[1]
SKILLS_DIR = ROOT / "skills"
PACKAGES_DIR = ROOT / "skill-packages"

STDLIB_SENTINEL = "# stdlib-only"

# Vendored CPython 3.9 standard-library top-level module snapshot.
# Built from a newer interpreter's module list with post-3.9 additions
# (e.g. tomllib) removed. It is NOT a byte-exact 3.9 manifest: modules
# retired after 3.9 by PEP 594 (distutils, imp, cgi, imghdr, telnetlib,
# …) are absent, so a skill importing one of those would be misreported
# as an unmapped third-party import rather than stdlib. No current skill
# does; the conservative direction keeps the gate fail-closed.
# Deliberately NOT sys.stdlib_module_names: standalone package probes retain
# Python 3.9 compatibility, where that attribute does not exist.
STDLIB_39 = frozenset(
    """
__future__ _abc _ast _asyncio _bisect _blake2 _bz2 _codecs _codecs_cn
_codecs_hk _codecs_iso2022 _codecs_jp _codecs_kr _codecs_tw _collections
_collections_abc _compat_pickle _contextvars _csv _ctypes _curses
_curses_panel _datetime _dbm _decimal _elementtree _frozen_importlib
_frozen_importlib_external _functools _gdbm _hashlib _heapq _hmac _imp _io
_json _locale _lsprof _lzma _markupbase _md5 _multibytecodec _multiprocessing
_opcode _operator _osx_support _overlapped _pickle _posixshmem _posixsubprocess
_py_abc _pydecimal _pyio _queue _random _sha1 _sha3 _signal _socket _sqlite3
_sre _ssl _stat _statistics _string _strptime _struct _symtable _sysconfig
_thread _threading_local _tkinter _tracemalloc _warnings _weakref _weakrefset
_winapi _zoneinfo abc argparse array ast asyncio atexit base64 bdb binascii
bisect builtins bz2 cProfile calendar cmath cmd code codecs codeop collections
colorsys compileall concurrent configparser contextlib contextvars copy copyreg
csv ctypes curses dataclasses datetime dbm decimal difflib dis doctest email
encodings ensurepip enum errno faulthandler fcntl filecmp fileinput fnmatch
fractions ftplib functools gc genericpath getopt getpass gettext glob graphlib
grp gzip hashlib heapq hmac html http idlelib imaplib importlib inspect io
ipaddress itertools json keyword linecache locale logging lzma mailbox marshal
math mimetypes mmap modulefinder msvcrt multiprocessing netrc nt ntpath
nturl2path numbers opcode operator optparse os pathlib pdb pickle pickletools
pkgutil platform plistlib poplib posix posixpath pprint profile pstats pty pwd
py_compile pyclbr pydoc pydoc_data pyexpat queue quopri random re readline
reprlib resource rlcompleter runpy sched secrets select selectors shelve shlex
shutil signal site smtplib socket socketserver sqlite3 sre_compile sre_constants
sre_parse ssl stat statistics string stringprep struct subprocess symtable sys sysconfig
syslog tabnanny tarfile tempfile termios textwrap threading time timeit tkinter
token tokenize trace traceback tracemalloc tty turtle turtledemo types typing
unicodedata unittest urllib uuid venv warnings wave weakref webbrowser winreg
winsound wsgiref xml xmlrpc zipapp zipfile zipimport zlib zoneinfo
""".split()
)

# Third-party top-level import name -> distribution package name.
IMPORT_TO_DIST = {
    "requests": "requests",
    "curl_cffi": "curl-cffi",
    "yfinance": "yfinance",
    "pandas": "pandas",
    "numpy": "numpy",
    "scipy": "scipy",
    "statsmodels": "statsmodels",
    "bs4": "beautifulsoup4",
    "lxml": "lxml",
    "finvizfinance": "finvizfinance",
    "PIL": "Pillow",
    "cv2": "opencv-python-headless",
    "pandas_market_calendars": "pandas-market-calendars",
    "manifoldbt": "manifoldbt",
    "yaml": "pyyaml",
    "jsonschema": "jsonschema",
    "packaging": "packaging",
}

# Extra required distributions keyed by skill for runtime uses invisible to
# the AST (e.g. a parser backend named only by a string literal).
EXTRA_DIST_REQUIRED: dict[str, dict[str, str]] = {
    # BeautifulSoup(html, "lxml") in finviz_stock_client.py.
    "canslim-screener": {"lxml": "lxml parser backend selected by string literal"},
}

# skills-index.yaml integrations id -> distribution package, used for the
# fail-closed bidirectional consistency lint (missing required dists are
# hard errors in the offline declaration check).
INTEGRATION_TO_DIST = {
    "yfinance": "yfinance",
}

# Dynamic-import call shapes that are reported as warnings. Entries are
# "<enclosing-function>:<call>(<literal-arg-or-?>)" so an allowlisted probe
# never silences an unrelated dynamic import elsewhere.
KNOWN_DYNAMIC: dict[str, str] = {
    "missing_required_packages:import_module(?)": (
        "startup required-package probe; statically covered by "
        "REQUIRED_PACKAGES in macro_regime_detector.py"
    ),
}


@dataclass
class RequirementEntry:
    dist: str
    spec: str
    optional: bool
    reason: str = ""


@dataclass
class SkillReport:
    skill_id: str
    ok: bool = True
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    required: list[str] = field(default_factory=list)
    optional: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class SmokeContract:
    """One declarative clean-room smoke invocation for a skill (issue #349).

    The nightly runner (scripts/smoke_contracts_runner.py) executes contracts
    inside the per-skill clean-room venv; this module only declares and
    validates them and MUST stay free of subprocess/network imports
    (cf. test_check_module_has_no_network_surface).
    """

    script: str  # repo-relative; "" marks a recorded skip
    args: tuple[str, ...] = ()
    expect_exit: int = 0
    expect_out: tuple[str, ...] = ()  # substrings required in captured output
    fixture: str = ""  # repo-relative file backing the expectation
    skip_reason: str = ""


# Wave 1 (issue #349): contracts dry-run on the 2026-10-03 worktree.
# ``--help`` contracts assert exit 0 plus a distinctive usage/option
# substring (the fixture expectation). Issue #507 added the rest and runs them
# from the committed ``.skill`` archives.
SMOKE_CONTRACTS: dict[str, list[SmokeContract]] = {
    "ai-judgment-backtester": [
        SmokeContract(
            "skills/ai-judgment-backtester/scripts/backtest_judgments.py",
            ("--help",),
            expect_out=("usage:", "--demo"),
        )
    ],
    "ai-trade-opportunity-ranker": [
        SmokeContract(
            "skills/ai-trade-opportunity-ranker/scripts/rank_opportunities.py",
            ("--help",),
            expect_out=("usage:", "--demo", "--jev"),
        )
    ],
    "blind-backtest-replication": [
        SmokeContract(
            "skills/blind-backtest-replication/scripts/replicate.py",
            ("--help",),
            expect_out=("usage:", "prepare"),
        )
    ],
    "breakout-trade-planner": [
        SmokeContract(
            "skills/breakout-trade-planner/scripts/plan_breakout_trades.py",
            ("--help",),
            expect_out=("usage:", "--account-size"),
        )
    ],
    "canslim-screener": [
        SmokeContract(
            "skills/canslim-screener/scripts/screen_canslim.py",
            ("--help",),
            expect_out=("usage:", "--api-key"),
        )
    ],
    "cot-contrarian-detector": [
        SmokeContract(
            "skills/cot-contrarian-detector/scripts/screen_cot_crowding.py",
            ("--help",),
            expect_out=("usage:", "--lookback-weeks"),
        )
    ],
    "economic-calendar-fetcher": [
        SmokeContract(
            "skills/economic-calendar-fetcher/scripts/get_economic_calendar.py",
            ("--help",),
            expect_out=("usage:", "--api-key"),
        )
    ],
    "crypto-regime-analyzer": [
        SmokeContract(
            "skills/crypto-regime-analyzer/scripts/crypto_regime_analyzer.py",
            ("--help",),
            expect_out=("usage:", "--input-json"),
        )
    ],
    "dividend-growth-pullback-screener": [
        SmokeContract(
            "skills/dividend-growth-pullback-screener/scripts/screen_dividend_growth_rsi.py",
            ("--help",),
            expect_out=("usage:", "--min-div-growth"),
        )
    ],
    "downtrend-duration-analyzer": [
        SmokeContract(
            "skills/downtrend-duration-analyzer/scripts/analyze_downtrends.py",
            ("--help",),
            expect_out=("usage:", "--lookback-years"),
        )
    ],
    "earnings-calendar": [
        SmokeContract(
            "skills/earnings-calendar/scripts/fetch_earnings_fmp.py",
            ("--help",),
            expect_out=("Usage:", "START_DATE"),
        )
    ],
    "earnings-trade-analyzer": [
        SmokeContract(
            "skills/earnings-trade-analyzer/scripts/analyze_earnings_trades.py",
            ("--help",),
            expect_out=("usage:", "--lookback-days"),
        )
    ],
    "edge-strategy-reviewer": [
        SmokeContract(
            "skills/edge-strategy-reviewer/scripts/review_strategy_drafts.py",
            ("--help",),
            expect_out=("usage:", "--drafts-dir"),
        )
    ],
    "failed-rally-screener": [
        SmokeContract(
            "skills/failed-rally-screener/scripts/screen_failed_rally.py",
            ("--help",),
            expect_out=("usage:", "--prices"),
        )
    ],
    "execution-feasibility-analyzer": [
        SmokeContract(
            "skills/execution-feasibility-analyzer/scripts/replay_execution.py",
            ("--help",),
            expect_out=("usage:", "--manifest"),
        )
    ],
    "forward-test-designer": [
        SmokeContract(
            "skills/forward-test-designer/scripts/forward_cli.py",
            ("--help",),
            expect_out=("usage:", "design", "review"),
        )
    ],
    "ftd-detector": [
        SmokeContract(
            "skills/ftd-detector/scripts/ftd_detector.py",
            ("--help",),
            expect_out=("usage:", "--api-key"),
        )
    ],
    "research-sequence-runner": [
        SmokeContract(
            "skills/research-sequence-runner/scripts/sequence.py",
            ("--help",),
            expect_out=("usage:", "plan", "run", "status", "resume"),
        )
    ],
    "genetic-strategy-search": [
        SmokeContract(
            "skills/genetic-strategy-search/scripts/search.py",
            ("--help",),
            expect_out=("usage:", "plan", "propose", "evaluate", "ingest", "run"),
        )
    ],
    "ibd-distribution-day-monitor": [
        SmokeContract(
            "skills/ibd-distribution-day-monitor/scripts/ibd_monitor.py",
            ("--help",),
            expect_out=("usage:", "--lookback-days"),
        )
    ],
    "institutional-flow-tracker": [
        SmokeContract(
            "skills/institutional-flow-tracker/scripts/track_institutional_flow.py",
            ("--help",),
            expect_out=("usage:", "--min-market-cap"),
        )
    ],
    "intraday-market-state-builder": [
        SmokeContract(
            "skills/intraday-market-state-builder/scripts/build_intraday_snapshot.py",
            ("--help",),
            expect_out=("usage:", "--as-of"),
        )
    ],
    "lookahead-bias-tester": [
        SmokeContract(
            "skills/lookahead-bias-tester/scripts/lookahead.py",
            ("--help",),
            expect_out=("usage:", "--manifest"),
        )
    ],
    "macro-regime-detector": [
        SmokeContract(
            "skills/macro-regime-detector/scripts/macro_regime_detector.py",
            ("--help",),
            expect_out=("usage:", "--api-key"),
        )
    ],
    "market-breadth-analyzer": [
        SmokeContract(
            "skills/market-breadth-analyzer/scripts/market_breadth_analyzer.py",
            ("--help",),
            expect_out=("usage:", "--summary-url"),
        )
    ],
    "cross-sectional-edge-miner": [
        SmokeContract(
            "skills/cross-sectional-edge-miner/scripts/mine_edges.py",
            ("--help",),
            expect_out=("usage:", "--check-hash", "--trials"),
        )
    ],
    "breakout-breadth-analyzer": [
        SmokeContract(
            "skills/breakout-breadth-analyzer/scripts/analyze_breakout_breadth.py",
            ("--help",),
            expect_out=("usage:", "--daily-bars"),
        )
    ],
    "market-top-detector": [
        SmokeContract(
            "skills/market-top-detector/scripts/market_top_detector.py",
            ("--help",),
            expect_out=("usage:", "--breadth-200dma"),
        )
    ],
    "pair-trade-screener": [
        SmokeContract(
            "skills/pair-trade-screener/scripts/analyze_spread.py",
            ("--help",),
            expect_out=("usage:", "--stock-a"),
        )
    ],
    "parabolic-short-trade-planner": [
        SmokeContract(
            "skills/parabolic-short-trade-planner/scripts/screen_parabolic.py",
            ("--help",),
            expect_out=("usage:", "--mode"),
        ),
        SmokeContract(
            "skills/parabolic-short-trade-planner/scripts/generate_pre_market_plan.py",
            ("--help",),
            expect_out=("usage:", "--candidates-json"),
        ),
    ],
    "pead-screener": [
        SmokeContract(
            "skills/pead-screener/scripts/screen_pead.py",
            ("--help",),
            expect_out=("usage:", "--watch-weeks"),
        )
    ],
    "portfolio-complement-search": [
        SmokeContract(
            "skills/portfolio-complement-search/scripts/search.py",
            ("--help",),
            expect_out=("usage:", "plan"),
        )
    ],
    "portfolio-ledger-reconciler": [
        SmokeContract(
            "skills/portfolio-ledger-reconciler/scripts/reconcile_ledger.py",
            ("--help",),
            expect_out=("usage:", "--manifest", "--output-dir"),
        )
    ],
    # check_alpaca_connection.py stays out: it starts a live broker probe at once.
    "portfolio-manager": [
        SmokeContract(
            "skills/portfolio-manager/scripts/review_csv.py",
            ("--help",),
            expect_out=("usage:", "--input-format"),
        )
    ],
    "rebound-episode-analyzer": [
        SmokeContract(
            "skills/rebound-episode-analyzer/scripts/rebound.py",
            ("--help",),
            expect_out=("usage:", "--input"),
        )
    ],
    "signal-postmortem": [
        SmokeContract(
            "skills/signal-postmortem/scripts/postmortem_recorder.py",
            ("--help",),
            expect_out=("usage:", "--signals-file"),
        )
    ],
    "start-date-risk-analyzer": [
        SmokeContract(
            "skills/start-date-risk-analyzer/scripts/start_date_risk.py",
            ("--help",),
            expect_out=("usage:", "--manifest", "--output-dir"),
        )
    ],
    "stockbee-20pct-study": [
        SmokeContract(
            "skills/stockbee-20pct-study/scripts/run_20pct_study.py",
            ("--help",),
            expect_out=("usage:", "scan"),
        )
    ],
    "stockbee-episodic-pivot-analyzer": [
        SmokeContract(
            "skills/stockbee-episodic-pivot-analyzer/scripts/analyze_ep.py",
            ("--help",),
            expect_out=("usage:", "--events-json"),
        )
    ],
    "stockbee-exhaustion-hammer-screener": [
        SmokeContract(
            "skills/stockbee-exhaustion-hammer-screener/scripts/screen_exhaustion_hammer.py",
            ("--help",),
            expect_out=("usage:", "--fmp-universe"),
        )
    ],
    "stockbee-momentum-burst-screener": [
        SmokeContract(
            "skills/stockbee-momentum-burst-screener/scripts/screen_momentum_burst.py",
            ("--help",),
            expect_out=("usage:", "--fmp-universe"),
        )
    ],
    "stockbee-setup-fluency-trainer": [
        SmokeContract(
            "skills/stockbee-setup-fluency-trainer/scripts/build_model_book.py",
            ("--help",),
            expect_out=("usage:", "ingest"),
        )
    ],
    "strategy-ablation-analyzer": [
        SmokeContract(
            "skills/strategy-ablation-analyzer/scripts/ablate.py",
            ("--help",),
            expect_out=("usage:", "--manifest"),
        )
    ],
    "strategy-portfolio-analyzer": [
        SmokeContract(
            "skills/strategy-portfolio-analyzer/scripts/portfolio_analyzer.py",
            ("--help",),
            expect_out=("usage:", "analyze"),
        )
    ],
    "strategy-research-journal": [
        SmokeContract(
            "skills/strategy-research-journal/scripts/journal.py",
            ("--help",),
            expect_out=("usage:", "snapshot"),
        )
    ],
    "strategy-robustness-tester": [
        SmokeContract(
            "skills/strategy-robustness-tester/scripts/robustness.py",
            ("--help",),
            expect_out=("usage:", "prepare", "evaluate"),
        )
    ],
    "strategy-signal-library": [
        SmokeContract(
            "skills/strategy-signal-library/scripts/signals.py",
            ("--help",),
            expect_out=("usage:", "list", "validate", "evaluate", "explain"),
        )
    ],
    "technical-analyst": [
        SmokeContract(
            "skills/technical-analyst/scripts/check_weekly_price_action.py",
            ("--help",),
            expect_out=("usage:", "--symbol"),
        )
    ],
    "theme-detector": [
        SmokeContract(
            "skills/theme-detector/scripts/theme_detector.py",
            ("--help",),
            expect_out=("usage:", "--finviz-mode"),
        )
    ],
    "trade-performance-coach": [
        SmokeContract(
            "skills/trade-performance-coach/scripts/review_trade_performance.py",
            ("--help",),
            expect_out=("usage:", "--input"),
        )
    ],
    "trade-signal-monitor": [
        SmokeContract(
            "skills/trade-signal-monitor/scripts/monitor_signals.py",
            ("--help",),
            expect_out=("usage:", "--demo"),
        )
    ],
    "trader-memory-core": [
        SmokeContract(
            "skills/trader-memory-core/scripts/trader_memory_cli.py",
            ("--help",),
            expect_out=("usage:", "ingest"),
        )
    ],
    "trading-skills-navigator": [
        SmokeContract(
            "skills/trading-skills-navigator/scripts/recommend.py",
            ("--help",),
            expect_out=("usage:", "--query"),
        )
    ],
    "trading-strategy-auditor": [
        SmokeContract(
            "skills/trading-strategy-auditor/scripts/audit.py",
            ("--help",),
            expect_out=("usage:", "--manifest"),
        )
    ],
    "uptrend-analyzer": [
        SmokeContract(
            "skills/uptrend-analyzer/scripts/uptrend_analyzer.py",
            ("--help",),
            expect_out=("usage:", "--output-dir"),
        )
    ],
    "us-undervalued-growth-screener": [
        SmokeContract(
            "skills/us-undervalued-growth-screener/scripts/manage_run_state.py",
            ("--help",),
            expect_out=("usage:", "Checkpoint"),
        )
    ],
    "value-dividend-screener": [
        SmokeContract(
            "skills/value-dividend-screener/scripts/screen_dividend_stocks.py",
            ("--help",),
            expect_out=("usage:", "--fmp-api-key"),
        )
    ],
    "vcp-screener": [
        SmokeContract(
            "skills/vcp-screener/scripts/screen_vcp.py",
            ("--help",),
            expect_out=("usage:", "--full-sp500"),
        )
    ],
    "vcp-intraday-entry": [
        SmokeContract(
            "skills/vcp-intraday-entry/scripts/check_vcp_intraday_entry.py",
            ("--help",),
            expect_out=("usage:", "--reference-policy"),
        )
    ],
    "weekly-performance-digest": [
        SmokeContract(
            "skills/weekly-performance-digest/scripts/generate_weekly_digest.py",
            ("--help",),
            expect_out=("usage:", "--state-dir"),
        )
    ],
    "breadth-chart-analyst": [
        SmokeContract(
            "skills/breadth-chart-analyst/scripts/detect_breadth_values.py",
            ("--help",),
            expect_out=("usage:", "image_path"),
        )
    ],
    "drawdown-circuit-breaker": [
        SmokeContract(
            "skills/drawdown-circuit-breaker/scripts/check_circuit_breaker.py",
            ("--help",),
            expect_out=("usage:", "--max-daily-loss-pct"),
        )
    ],
    "dual-axis-skill-reviewer": [
        SmokeContract(
            "skills/dual-axis-skill-reviewer/scripts/run_dual_axis_review.py",
            ("--help",),
            expect_out=("usage:", "--llm-review-json"),
        )
    ],
    "edge-candidate-agent": [
        SmokeContract(
            "skills/edge-candidate-agent/scripts/auto_detect_candidates.py",
            ("--help",),
            expect_out=("usage:", "--ohlcv"),
        )
    ],
    "edge-concept-synthesizer": [
        SmokeContract(
            "skills/edge-concept-synthesizer/scripts/synthesize_edge_concepts.py",
            ("--help",),
            expect_out=("usage:", "--tickets-dir"),
        )
    ],
    "edge-hint-extractor": [
        SmokeContract(
            "skills/edge-hint-extractor/scripts/build_hints.py",
            ("--help",),
            expect_out=("usage:", "--max-total-hints"),
        )
    ],
    "edge-pipeline-orchestrator": [
        SmokeContract(
            "skills/edge-pipeline-orchestrator/scripts/orchestrate_edge_pipeline.py",
            ("--help",),
            expect_out=("usage:", "--review-only"),
        )
    ],
    "edge-signal-aggregator": [
        SmokeContract(
            "skills/edge-signal-aggregator/scripts/aggregate_signals.py",
            ("--help",),
            expect_out=("usage:", "--min-conviction"),
        )
    ],
    "edge-strategy-designer": [
        SmokeContract(
            "skills/edge-strategy-designer/scripts/design_strategy_drafts.py",
            ("--help",),
            expect_out=("usage:", "--variants-per-concept"),
        )
    ],
    "kanchi-dividend-sop": [
        SmokeContract(
            "skills/kanchi-dividend-sop/scripts/build_entry_signals.py",
            ("--help",),
            expect_out=("usage:", "--alpha-pp"),
        )
    ],
    "manifoldbt-backtester": [
        SmokeContract(
            "skills/manifoldbt-backtester/scripts/run_backtest.py",
            ("--help",),
            expect_out=("usage:", "--spec"),
        )
    ],
    "market-environment-analysis": [
        SmokeContract(
            "skills/market-environment-analysis/scripts/market_utils.py",
            ("--help",),
            expect_out=("usage:", "--as-of"),
        )
    ],
    "news-reaction-failure-analyzer": [
        SmokeContract(
            "skills/news-reaction-failure-analyzer/scripts/analyze_news_reaction.py",
            ("--help",),
            expect_out=("usage:", "--z-threshold"),
        )
    ],
    "pre-trade-discipline-gate": [
        SmokeContract(
            "skills/pre-trade-discipline-gate/scripts/check_pre_trade_discipline.py",
            ("--help",),
            expect_out=("usage:", "--answers-file"),
        )
    ],
    "skill-idea-miner": [
        SmokeContract(
            "skills/skill-idea-miner/scripts/mine_session_logs.py",
            ("--help",),
            expect_out=("usage:", "--lookback-days"),
        )
    ],
    "strategy-pivot-designer": [
        SmokeContract(
            "skills/strategy-pivot-designer/scripts/detect_stagnation.py",
            ("--help",),
            expect_out=("usage:", "--plateau-k"),
        )
    ],
    "trade-hypothesis-ideator": [
        SmokeContract(
            "skills/trade-hypothesis-ideator/scripts/run_hypothesis_ideator.py",
            ("--help",),
            expect_out=("usage:", "--hypotheses"),
        )
    ],
    # black_scholes.py is a library with a fixed offline demo. It ignores arguments.
    "options-strategy-advisor": [
        SmokeContract(
            "skills/options-strategy-advisor/scripts/black_scholes.py",
            ("--help",),
            expect_out=("BLACK-SCHOLES OPTIONS PRICER",),
        )
    ],
}

# Third-party skills without a contract yet. Dry-run the CLI from its archive
# (docs/dev/packaged-deps-smoke.md), then add it to SMOKE_CONTRACTS instead.
PENDING_SMOKE_CONTRACTS: tuple[str, ...] = ()

# Argument fragments that suggest the contract would drive network I/O or
# mutate the environment; table validation rejects them outright.
_FORBIDDEN_ARG_FRAGMENTS = (
    "install",
    "curl",
    "wget",
    "http://",
    "https://",
)


def validate_smoke_contracts(root: Path = ROOT) -> list[str]:
    """Fail-closed table validation: shapes, paths, skip reasons, coverage.

    Execution is never performed here; returns a list of human-readable
    problems (empty list means the table is well-formed and wave-1 complete).
    """
    problems: list[str] = []
    for skill_id, contracts in SMOKE_CONTRACTS.items():
        skill_dir = root / "skills" / skill_id
        if not skill_dir.is_dir():
            problems.append(f"contract for unknown skill {skill_id!r}")
            continue
        for contract in contracts:
            if contract.skip_reason:
                if contract.script or contract.args:
                    problems.append(f"{skill_id}: skip entry must not carry script/args")
                continue
            if contract.script and not (root / contract.script).is_file():
                problems.append(f"{skill_id}: contract script missing: {contract.script}")
            if not contract.script.startswith(f"skills/{skill_id}/scripts/"):
                problems.append(
                    f"{skill_id}: contract script must live in the skill: {contract.script}"
                )
            if not contract.args:
                problems.append(f"{skill_id}: executed contract needs non-empty args")
                continue
            joined = " ".join(contract.args)
            for fragment in _FORBIDDEN_ARG_FRAGMENTS:
                if fragment in joined.lower():
                    problems.append(f"{skill_id}: forbidden arg fragment {fragment!r}")
    for skill_id in PENDING_SMOKE_CONTRACTS:
        if skill_id in SMOKE_CONTRACTS:
            problems.append(f"{skill_id} listed both as contract and pending")
    return problems


def pending_contract_gaps(root: Path = ROOT) -> list[str]:
    """Third-party-required executable skills missing from both sets."""
    gap: list[str] = []
    for manifest in sorted((root / "skills").glob("*/requirements.txt")):
        entries, errors = parse_requirements(manifest)
        if errors or not any(not entry.optional for entry in entries.values()):
            continue
        skill_id = manifest.parent.name
        if skill_id not in SMOKE_CONTRACTS and skill_id not in PENDING_SMOKE_CONTRACTS:
            gap.append(skill_id)
    return gap


def executable_skill_ids(root: Path = ROOT) -> list[str]:
    """Return executable skill ids from the canonical CI inventory."""
    sys.path.insert(0, str(root / "scripts"))
    try:
        from ci_test_matrix import executable_test_inventory

        return sorted(executable_test_inventory(root))
    finally:
        sys.path.remove(str(root / "scripts"))


# Sibling skills are distributed together in the same plugin. Only the named
# caller may use these modules, and the sibling still gets its own AST scan.
SIBLING_IMPORTS = {
    "genetic-strategy-search": {"strategy-signal-library": ("sig_evaluate",)},
    "portfolio-complement-search": {
        "strategy-portfolio-analyzer": (
            "portfolio_analyzer",
            "spa_check",
            "spa_io",
            "spa_manifest",
            "spa_redact",
            "spa_report",
            "spa_scenarios",
        ),
    },
}


def _installed_sibling_modules(skill_dir: Path) -> set[str]:
    names = set()
    for sibling, modules in SIBLING_IMPORTS.get(skill_dir.name, {}).items():
        directory = skill_dir.parent / sibling / "scripts"
        if directory.is_symlink() or directory.parent.is_symlink():
            continue
        for module in modules:
            source = directory / f"{module}.py"
            if source.is_file() and not source.is_symlink():
                names.add(module)
    return names


def _first_party_modules(scripts_dir: Path) -> set[str]:
    """All module names owned by the skill itself (any depth + subpackages)."""
    if not scripts_dir.is_dir():
        return set()
    names = {path.stem for path in scripts_dir.rglob("*.py")}
    names |= {path.name for path in scripts_dir.iterdir() if path.is_dir()}
    return names


class _ImportVisitor(ast.NodeVisitor):
    """Collect third-party imports, fallback modes, and dynamic imports.

    Tracks the enclosing function so dynamic-import warnings can name
    their context (e.g. a statically-covered probe stays allowlisted
    without silencing unrelated dynamic imports elsewhere).
    """

    def __init__(self, first_party: set[str]) -> None:
        self.first_party = first_party
        self.third_party: set[str] = set()
        self.modes: dict[str, list[bool]] = {}
        self.dynamic: set[str] = set()
        self._func_stack: list[str] = []
        self._tree: ast.AST | None = None

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._func_stack.append(node.name)
        self.generic_visit(node)
        self._func_stack.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self._record(alias.name.split(".")[0], node)
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.level or not node.module:
            self.generic_visit(node)
            return
        self._record(node.module.split(".")[0], node)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        func = node.func
        context = self._func_stack[-1] + ":" if self._func_stack else ""
        if isinstance(func, ast.Name) and func.id == "__import__":
            self.dynamic.add(f"{context}__import__({_call_first_arg(node) or '?'})")
        elif isinstance(func, ast.Attribute) and func.attr == "import_module":
            self.dynamic.add(f"{context}import_module({_call_first_arg(node) or '?'})")
        self.generic_visit(node)

    def _record(self, top: str, node: ast.AST) -> None:
        if top in STDLIB_39 or top in self.first_party:
            return
        if top not in IMPORT_TO_DIST:
            self.third_party.add(f"!{top}")
            return
        self.third_party.add(top)
        assert self._tree is not None
        self.modes.setdefault(top, []).append(_in_fallback_try(node, self._tree))


def scan_skill_imports(skill_dir: Path) -> tuple[set[str], set[str], dict[str, bool]]:
    """AST-scan packaged scripts (excluding tests/).

    Returns (imports, dynamic_imports, fallback_imports). ``imports``
    holds third-party top-level names, plus ``!<name>`` sentinels for
    non-stdlib, non-first-party names absent from IMPORT_TO_DIST — those
    are fail-closed (extend the map instead of passing silently).
    ``fallback_imports`` maps a top-level name to True when every observed
    import of it sits inside a ``try`` whose ``except`` swallows
    ImportError without raising/exiting (HAS_* flag or degraded path).
    ``ast`` visits nested scopes, so function-level lazy imports
    (e.g. ``fmp_client.py``'s ``import yfinance``) are detected.
    """
    scripts_dir = skill_dir / "scripts"
    first_party = _first_party_modules(scripts_dir) | _installed_sibling_modules(skill_dir)
    third_party: set[str] = set()
    dynamic: set[str] = set()
    modes: dict[str, list[bool]] = {}

    for path in sorted(scripts_dir.rglob("*.py")):
        if not path.is_file() or "tests" in path.relative_to(scripts_dir).parts:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (OSError, SyntaxError):
            continue
        visitor = _ImportVisitor(first_party)
        visitor._tree = tree
        visitor.visit(tree)
        third_party |= visitor.third_party
        dynamic |= visitor.dynamic
        for name, flags in visitor.modes.items():
            modes.setdefault(name, []).extend(flags)

    fallback = {name: (bool(flags) and all(flags)) for name, flags in modes.items()}
    return third_party, dynamic, fallback


def _in_fallback_try(node: ast.AST, tree: ast.AST) -> bool:
    """True when node is inside the guarded body of try/except-ImportError without raise/exit.

    Only the ``try`` body is protected: an import in an ``except`` handler (or
    ``orelse``/``finalbody``) runs outside the handler's own recovery, so if it
    fails the exception propagates — it is not a fallback and must not silence
    the optional-dependency check.
    """
    # Follow the import's path outwards. An outer handler cannot rescue
    # sys.exit() in an inner handler, or override a successful recovery.
    parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
    while node in parents:
        parent = parents[node]
        if isinstance(parent, ast.Try) and node in parent.body:
            for handler in parent.handlers:
                if _catches_import_error(handler):
                    return not _handler_aborts(handler)
        node = parent
    return False


def _catches_import_error(handler: ast.ExceptHandler) -> bool:
    if handler.type is None:
        return True
    if isinstance(handler.type, ast.Name):
        return handler.type.id in ("ImportError", "Exception")
    if isinstance(handler.type, ast.Tuple):
        return any(
            isinstance(item, ast.Name) and item.id in ("ImportError", "Exception")
            for item in handler.type.elts
        )
    return False


def _handler_aborts(handler: ast.ExceptHandler) -> bool:
    for child in ast.walk(handler):
        if isinstance(child, ast.Raise):
            return True
        if isinstance(child, ast.Call):
            func = child.func
            if isinstance(func, ast.Name) and func.id == "exit":
                return True
            if isinstance(func, ast.Attribute) and func.attr == "exit":
                return True
    return False


def _call_first_arg(node: ast.Call) -> str | None:
    if node.args and isinstance(node.args[0], ast.Constant):
        return str(node.args[0].value)
    return None


def parse_requirements(path: Path) -> tuple[dict[str, RequirementEntry], list[str]]:
    """Parse a skill requirements.txt; return (entries, errors)."""
    entries: dict[str, RequirementEntry] = {}
    errors: list[str] = []
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        req_part, _, comment = line.partition("#")
        req_part = req_part.strip()
        comment = comment.strip()
        if not req_part:
            continue
        optional = comment.lower().startswith("optional:")
        reason = comment[len("optional:") :].strip() if optional else ""
        if optional and not reason:
            errors.append(f"line {lineno}: '# optional:' needs a reason")
        try:
            parsed = Requirement(req_part)
        except InvalidRequirement:
            errors.append(f"line {lineno}: invalid requirement {req_part!r}")
            continue
        if parsed.url is not None:
            errors.append(f"line {lineno}: direct URL references are rejected")
            continue
        # #671: finvizfinance 1.5 drops Python3.9. Only this optional theme
        # fallback can be omitted there; Elite groups remain requests-only.
        theme_public_marker = (
            path.parent.name == "theme-detector"
            and optional
            and str(parsed) == 'finvizfinance>=1.5.0; python_version >= "3.10"'
        )
        if parsed.marker is not None and not theme_public_marker:
            errors.append(
                f"line {lineno}: environment markers are rejected; "
                "use '# optional: <reason>' instead"
            )
            continue
        key = parsed.name.lower()
        if key in entries:
            errors.append(f"line {lineno}: duplicate entry for {parsed.name}")
            continue
        entries[key] = RequirementEntry(
            dist=parsed.name, spec=req_part, optional=optional, reason=reason
        )
    return entries, errors


def load_integrations(root: Path = ROOT) -> dict[str, list[tuple[str, str]]]:
    """Map skill id -> [(integration id, requirement)] from skills-index.yaml."""
    import yaml

    payload = yaml.safe_load((root / "skills-index.yaml").read_text(encoding="utf-8"))
    result: dict[str, list[tuple[str, str]]] = {}
    for item in payload.get("skills", []):
        skill_id = item.get("id")
        if not isinstance(skill_id, str):
            continue
        pairs = []
        for integration in item.get("integrations", []) or []:
            iid = integration.get("id")
            req = integration.get("requirement")
            if isinstance(iid, str) and isinstance(req, str):
                pairs.append((iid, req))
        result[skill_id] = pairs
    return result


def check_skill(
    skill_id: str,
    root: Path = ROOT,
    integrations: dict[str, list[tuple[str, str]] | None] | None = None,
) -> SkillReport:
    """Check one skill; pure offline (filesystem + AST only)."""
    report = SkillReport(skill_id=skill_id)
    skill_dir = root / "skills" / skill_id
    manifest = skill_dir / "requirements.txt"

    if not manifest.is_file():
        report.ok = False
        report.errors.append("missing requirements.txt (fail closed per issue #330)")
        return report

    entries, parse_errors = parse_requirements(manifest)
    for error in parse_errors:
        report.ok = False
        report.errors.append(error)

    third_party, dynamic, fallback = scan_skill_imports(skill_dir)
    for token in sorted(third_party):
        if token.startswith("!"):
            report.ok = False
            report.errors.append(
                f"unmapped third-party import: {token[1:]} "
                "(extend IMPORT_TO_DIST in check_skill_deps.py)"
            )
    third_party = {top for top in third_party if not top.startswith("!")}
    imported_dists = {IMPORT_TO_DIST[top] for top in third_party}
    for extra, _reason in EXTRA_DIST_REQUIRED.get(skill_id, {}).items():
        imported_dists.add(extra)

    declared = {entry.dist.lower(): entry for entry in entries.values()}

    for dist in sorted(imported_dists):
        if dist.lower() not in declared:
            report.ok = False
            report.errors.append(f"undeclared third-party import: {dist}")
    for key, entry in entries.items():
        if key not in {dist.lower() for dist in imported_dists}:
            report.ok = False
            report.errors.append(f"stale entry with no matching import: {entry.dist}")
            continue
        tops = [top for top, dist in IMPORT_TO_DIST.items() if dist.lower() == key]
        if entry.optional:
            if not any(fallback.get(top, False) for top in tops):
                report.ok = False
                report.errors.append(
                    f"optional entry {entry.dist} has no ImportError fallback import"
                )
            elif not _mentioned_in_tests(skill_dir, entry.dist):
                report.ok = False
                report.errors.append(
                    f"optional entry {entry.dist} has no absence test referencing it"
                )
        report.required.append(entry.dist) if not entry.optional else report.optional.append(
            entry.dist
        )

    for item in dynamic:
        if item not in KNOWN_DYNAMIC:
            report.warnings.append(f"dynamic import is not machine-checkable: {item}")

    if integrations is None:
        integrations = load_integrations(root)
    for iid, req in integrations.get(skill_id, []) or []:
        dist = INTEGRATION_TO_DIST.get(iid)
        if dist and req == "required" and dist.lower() not in declared:
            report.ok = False
            report.errors.append(
                f"skills-index declares required integration {iid!r} "
                f"but requirements.txt lacks {dist}"
            )

    if not entries and STDLIB_SENTINEL not in manifest.read_text(encoding="utf-8"):
        report.ok = False
        report.errors.append(
            "empty manifest without '# stdlib-only' sentinel; "
            "declare dependencies or mark the skill stdlib-only"
        )
    if not third_party and not entries:
        text = manifest.read_text(encoding="utf-8")
        meaningful = [
            line.strip()
            for line in text.splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        if meaningful:
            report.ok = False
            report.errors.append("stdlib-only skill must not list requirements")
        elif STDLIB_SENTINEL not in text:
            report.ok = False
            report.errors.append("stdlib-only skill must contain the '# stdlib-only' sentinel")
    if third_party and not entries:
        report.ok = False
        report.errors.append("third-party imports with an empty manifest")
    return report


def _mentioned_in_tests(skill_dir: Path, dist: str) -> bool:
    """True when any test file under the skill mentions the distribution.

    This is a mention check, not a proof of coverage: it pairs with the
    required ImportError-fallback import to evidence a degraded path.
    Absence-behavior quality itself is the owning skill suite's job.
    """
    needle = dist.lower().replace("-", "").replace("_", "")
    for test_dir in (skill_dir / "scripts" / "tests", skill_dir / "tests"):
        if not test_dir.is_dir():
            continue
        for path in test_dir.rglob("test_*.py"):
            try:
                hay = path.read_text(encoding="utf-8").lower()
            except OSError:
                continue
            compact = hay.replace("-", "").replace("_", "")
            if needle in compact or dist.lower() in hay:
                return True
    return False


def run_check(root: Path = ROOT) -> int:
    """Global fail-closed check over every executable skill."""
    integrations = load_integrations(root)
    failed: list[str] = []
    warned: list[str] = []
    for skill_id in executable_skill_ids(root):
        report = check_skill(skill_id, root, integrations)
        for error in report.errors:
            print(f"FAIL {skill_id}: {error}")
        for warning in report.warnings:
            print(f"WARN {skill_id}: {warning}")
            warned.append(skill_id)
        if not report.ok:
            failed.append(skill_id)
        elif report.required or report.optional:
            deps = ", ".join(report.required + [f"{d} (optional)" for d in report.optional])
            print(f"OK {skill_id}: {deps}")
        else:
            print(f"OK {skill_id}: stdlib-only")
    if failed:
        print(f"{len(failed)} skill(s) violate the dependency policy: {', '.join(failed)}")
        return 1
    if warned:
        print(f"warnings in: {', '.join(sorted(set(warned)))}")
    print("all executable skills declare their runtime dependencies")
    return 0


def run_report(root: Path = ROOT) -> int:
    integrations = load_integrations(root)
    payload = {"skills": []}
    for skill_id in executable_skill_ids(root):
        report = check_skill(skill_id, root, integrations)
        payload["skills"].append(
            {
                "id": report.skill_id,
                "ok": report.ok,
                "errors": report.errors,
                "warnings": report.warnings,
                "required": report.required,
                "optional": report.optional,
            }
        )
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


def run_smoke(skill_id: str, root: Path = ROOT) -> int:
    """Offline packaged-skill smoke: manifest equality + compilable scripts."""
    sys.path.insert(0, str(root / "scripts"))
    try:
        from ci_test_matrix import ID_RE

        valid = bool(ID_RE.fullmatch(skill_id))
    finally:
        sys.path.remove(str(root / "scripts"))
    if not valid:
        print(f"FAIL: unsafe skill id: {skill_id!r}")
        return 1
    skill_dir = root / "skills" / skill_id
    archive = root / "skill-packages" / f"{skill_id}.skill"
    if not archive.is_file():
        print(f"FAIL {skill_id}: packaged archive is missing: {archive}")
        return 1
    source_manifest = skill_dir / "requirements.txt"
    if not source_manifest.is_file():
        print(f"FAIL {skill_id}: source requirements.txt is missing")
        return 1
    expected = source_manifest.read_bytes()
    with zipfile.ZipFile(archive) as bundle:
        names = bundle.namelist()
        manifest_name = f"{skill_id}/requirements.txt"
        if manifest_name not in names:
            print(f"FAIL {skill_id}: packaged .skill lacks requirements.txt")
            return 1
        if bundle.read(manifest_name) != expected:
            print(f"FAIL {skill_id}: packaged requirements.txt differs from source")
            return 1
        scripts = [n for n in names if n.endswith(".py") and "/tests/" not in n]
        if not scripts:
            print(f"FAIL {skill_id}: packaged .skill contains no scripts")
            return 1
        for name in scripts:
            try:
                compile(bundle.read(name).decode("utf-8"), name, "exec")
            except (SyntaxError, UnicodeDecodeError) as exc:
                print(f"FAIL {skill_id}: {name} does not compile: {exc}")
                return 1
    problems = [
        problem for problem in validate_smoke_contracts(root) if problem.startswith(f"{skill_id}:")
    ]
    if problems:
        for problem in problems:
            print(f"FAIL {skill_id}: smoke contract invalid: {problem}")
        return 1
    print(f"OK {skill_id}: packaged manifest matches source; {len(scripts)} scripts compile")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("check", help="fail closed on dependency violations")
    subparsers.add_parser("report", help="JSON inventory report (always exit 0)")
    smoke_parser = subparsers.add_parser("smoke", help="offline packaged-skill smoke")
    smoke_parser.add_argument("--skill", required=True)
    args = parser.parse_args(argv)
    if args.command == "check":
        return run_check()
    if args.command == "report":
        return run_report()
    return run_smoke(args.skill)


if __name__ == "__main__":
    raise SystemExit(main())
