# Issue #496 security review inventory

## December 25, 2026 UTC

At the implementation commit `48b61663`, a fresh five-dimension review of
`vcp-screener` brings the recorded passes on the 28-skill target set from 20 to
21. Seven entries remain unverified: `canslim-screener`, `kanchi-dividend-sop`,
`news-reaction-failure-analyzer`, `pair-trade-screener`,
`parabolic-short-trade-planner`, `theme-detector` and `trader-memory-core`. The
previous `vcp-screener` pass was reset by #1256; this review covers the
replacement implementation, including the observations export.

| Skill | Boundary checked | Local tests passed |
|---|---|---:|
| vcp-screener | API key handling and redirects, malformed or stale provider data, candidate/SPY date alignment, and Markdown injection from provider text | 929 |

The check found and fixed defects in the reviewed paths:

- An API key with embedded whitespace or control characters was printed in
  request diagnostics (and non-latin-1 keys raised a traceback); such keys are
  now refused with a fixed message. A cross-host redirect resent the `apikey`
  header; the generated client now refuses redirects for this skill only
  (`refuse_redirects` in `scripts/fmp_client/registry.py`).
- Malformed quote and history rows raised tracebacks, were silently dropped, or
  were counted as evaluated. They now count as `invalid_data` (or `missing_data`
  for absent quotes), huge integers that overflow float conversion are invalid
  instead of crashing the setup tier, and extreme finite volumes that overflow
  the averages make the volume component unavailable.
- Candidate and SPY sessions more than 7 days apart were counted complete; they
  are now `stale_price_data` / `benchmark_unavailable`. Malformed universe rows
  and unsafe symbols are never requested and count as `invalid_data`.
- `--history` compared ticker and SPY bars by position even when their dates
  differed, and a missing SPY finished with a relative strength of zero. It now
  pairs bars by date and exits 1 without a report when either history is
  unusable or a ticker session has no SPY bar.
- Provider company names, sectors and odd `marketCap` values could inject
  Markdown/HTML or write invalid JSON; reports now neutralize the text and only
  write finite market caps. The recall evaluator uses the guarded client and
  requires a usable SPY history.
- The observation config read fields through `getattr`, which blocked the
  collector's timeout proof; the fields are now explicit.

The collector (`scripts/backfill_security_review.py --skill vcp-screener
--reviewer-confirmed vcp-screener --assessed-commit 48b6166362398e64b61f714f7674696c719db475 --output-dir
reports/`) reports `mechanical.clean: true` and `proposed_value: passed`;
`inputs_sha256` is `ab063b3bd2afdcc8ab76dbb1942c19c0a26e6c33269315cfb34f297f7a7615eb`. No live provider request was made: tests use fake
FMP responses plus loopback HTTP servers for the redirect case. Known limit: a
provider whose whole feed is stale cannot be detected by the candidate/SPY gap
check, and other skills keep following redirects.

## December 23, 2026 UTC

At the implementation commit `0679c81b` (base `a7472424`), a fresh five-dimension
review of `trader-memory-core` brings the recorded passes from 21 to 22. On the
28-skill target set, 6 entries remain unverified: `canslim-screener` (#1257 reset),
`kanchi-dividend-sop`, `news-reaction-failure-analyzer`, `pair-trade-screener`,
`theme-detector` and `vcp-screener` (#1256 reset). The December 21 snapshot below
is historical and predates the #1256/#1257 resets and this review.

| Skill | Boundary checked | Local tests passed |
|---|---|---:|
| trader-memory-core | Path traversal and symlink boundaries for thesis IDs, index files, state locks and journal outputs; credentials use env/CLI with redacted diagnostics and a 30-second timeout | 918 |

The check found and fixed local path-boundary defects:

- `_load_thesis` / `_save_thesis` built `state_dir / f"{thesis_id}.yaml"` from
  unvalidated CLI/index IDs, so `get(state_dir, "../secret")` could read a YAML
  file outside the state directory. A shared `_safe_thesis_path` now rejects
  separators, `.`/`..`, NULs, unresolved paths outside the state root and
  symlinked thesis files.
- `_load_index` rejects a symlinked `_index.json`; `rebuild_index` and the
  fingerprint fallback skip symlinked `th_*.yaml` files. Fingerprint lookup
  validates index/YAML thesis IDs before returning them.
- The `.lock` file is opened without following symbolic links (rejecting
  symlink and dangling-symlink lock targets without touching the target).
- Postmortem and monthly report outputs reject symlinked output files before
  writing; postmortem path validation happens before the outcome update. The
  operator-selected parent directory remains the local trust boundary.
- Regression coverage is in `skills/trader-memory-core/scripts/tests/test_security_paths.py`.

The collector (`scripts/backfill_security_review.py --skill trader-memory-core
--reviewer-confirmed trader-memory-core --assessed-commit
3a6886898d8c87c8117e79fc9ae8f6972bd48c1d`) reports `mechanical.clean: true` and
`proposed_value: passed`; `inputs_sha256` is
`edf20140a42f7d93e2dca445a4a322d1700793a6938708573a96ea4facf654d6`. The
advisory `key_leak_signal` on `fmp_price_adapter.py` was reviewed: it names the
environment variable in a fixed error message and never prints its value. No
live provider, account or personal data was used. After the review at `0679c81b`,
only the postmortem ordering test changed (`3a688689`); no shipped file did.

## December 21, 2026 UTC

At `de0ccc38`, the collector identified 28 production skills with a provider
integration or credential reader. Four fresh checklist reviews bring the number
of recorded passes from 19 to 23. The baseline lists the exact runtime files,
commands and results. The offline tests exercise synthetic inputs and client
responses. No live provider or account was used.

| Skill | Boundary checked | Local tests passed |
|---|---|---:|
| ibd-distribution-day-monitor | Configuration and environment precedence, report redaction and invalid history | 377 |
| options-strategy-advisor | Adjacent client, session cleanup, rejected quotes and warned yield fallback | 122 |
| pead-screener | Mode B file errors, history coverage and fixed report filenames | 311 |
| value-dividend-screener | FINVIZ request logging, empty pre-screen and missing dividend history | 433 |

Five entries remain unverified. The collector cannot establish timeout coverage
for the Kanchi Dividend SOP wrapper, the News Reaction Failure Analyzer import,
the Pair Trade Screener adapter or Theme Detector's SDK calls. These are proof
gaps. Trader Memory Core has a clean mechanical result but its local file
selection and state boundaries still need a complete path review.

The 19 existing declarations received a [drift baseline](production-verification.md#security-review-drift)
only. In particular the current collector also reports incomplete timeout proof
for seven previously accepted entries (COT Contrarian Detector, FTD Detector,
Macro Regime Detector, Market Top Detector, Portfolio Manager, Signal Postmortem
and Technical Analyst). These historical entries need separate
reassessment. The original inventory below describes the earlier checkout.

## Issue #496 step 2 — `security_review` verification backfill (assessed 2026-11-15)

Assessed commit: `7b236db9fb3eceaa8a24ec1d419724c9c8a2eeb4` (origin/main after the
review-driven rebase; the first pass was run at `13079ab4`). The evidence is pinned per skill in
the verification baseline overrides in
`docs/dev/production-verification-baseline.yaml`: the mechanical scan and
reconciliation are reproduced by `scripts/backfill_security_review.py`, and each
skill-override `evidence` carries the assessment date, the process used, and the
assessed commit. The evidence is an automated heuristic scan; no named human
reviewer is recorded, and a reviewer should be added only after that person has
reviewed the skill.

## Scope

This is the second slice of issue #496. Step 1 (#588) backfilled the
`unit_tests` axis. This step covers the `security_review` axis for production
skills that read an API key, following the lightweight checklist in
[`docs/dev/security-review-checklist.md`](security-review-checklist.md).

The issue acceptance criterion for this axis reads "`security_review` is `passed`
for at least all production skills that read API keys". This PR records the
first pass against that criterion. Acceptance criteria not covered here —
`instruction_contract` for every canonical-workflow skill, and the
"stale-evidence reset rule enforced by `validate_skills_index.py`" — remain open
for follow-ups and are called out below.

## Method

- Enumeration: `scripts/backfill_security_review.py` scans
  `skills/<id>/scripts/**/*.py` (excluding `tests`, the same rule as #588) for
  `FMP_API_KEY|FINVIZ_API_KEY|ALPACA_API_KEY|ALPACA_SECRET_KEY|--api-key|X-API-Key`
  and reconciles that set against the SSoT `integrations[]` declarations
  (`id` in `fmp` / `finviz` / `alpaca`). Integration `note` text (for example
  "Alpaca order templates" on `breakout-trade-planner`) is deliberately **not**
  treated as a key declaration.
- Check: per-skill mechanical checks — hard-coded credential literal, shell
  invocation, a key-bearing request combined with an unredacted exception
  print/log (`requests` exception text embeds the full URL including the
  query string), explicit network timeout, dependency manifest — plus the
  repo-wide `scripts/check_skill_deps.py check` (exit 0).
- Fail-closed gate: `--reviewer-confirmed <id>` starts empty; a skill is only
  proposed `passed` when it is mechanically clean **and** explicitly
  reviewer-confirmed. The raw report (`reports/security_review_evidence.json`)
  records every per-skill finding so the pass can be independently re-checked.
  `reports/` is gitignored, so the report is not a committed artifact — the
  recorded evidence pins the reviewed source directories, the reviewer/date/
  commit, and the regenerable command
  `python3 scripts/backfill_security_review.py --reviewer-confirmed <ids> ... --output-dir reports/`,
  mirroring the #588 precedent of citing reproducible evidence rather than
  committing report files.

## Enumeration result (28 target skills)

| Group | Count | Skills |
|---|---|---|
| Key readers via the generated FMP client | 17 | canslim-screener, cot-contrarian-detector, dividend-growth-pullback-screener, earnings-calendar, earnings-trade-analyzer, economic-calendar-fetcher, ftd-detector, ibd-distribution-day-monitor, institutional-flow-tracker, kanchi-dividend-sop, macro-regime-detector, market-top-detector, pair-trade-screener, parabolic-short-trade-planner, pead-screener, value-dividend-screener, vcp-screener |
| Direct HTTP with explicit timeout | 8 | downtrend-duration-analyzer, news-reaction-failure-analyzer, options-strategy-advisor, portfolio-manager, signal-postmortem, technical-analyst, theme-detector, trader-memory-core |
| No HTTP data fetch in scripts | 3 | edge-candidate-agent, finviz-screener, kanchi-dividend-review-monitor |

Reconciliation against `integrations[]`:

- `declared_but_no_script_ref` (integration declares a key source but scripts do
  not reference the credential): `edge-candidate-agent`,
  `kanchi-dividend-review-monitor`, `options-strategy-advisor`. These are all
  `optional`/`recommended` enrichments where the credential is consumed through a
  caller path rather than a literal in the skill's scripts; each is still
  reviewed.
- `script_ref_but_not_declared` (scripts reference a credential the
  `integrations[]` do not declare): only the two scanner-only meta skills,
  `dual-axis-skill-reviewer` and `skill-integration-tester`, which contain the
  credential pattern because they audit other skills. They are excluded from the
  reviewed set by an explicit allowlist and are **not** key readers.

### Excluded from the reviewed set (with reason)

- `dual-axis-skill-reviewer`, `skill-integration-tester` — meta skills that scan
  other skills for credential patterns; their own scripts do not read a key.
- `breakout-trade-planner` — `integrations[]` is `local_calculation` ("Alpaca
  order templates"); its scripts contain no key reference, so it does not read an
  API key.

## Outcome

22 of the 28 target skills are recorded `security_review: passed` (index value +
baseline override with per-skill rationale and evidence). Six skills are recorded
`not_verified` because they send a key in the request and print or log the
`requests` exception, whose text contains the request URL with the key:

| Skill | Leak path |
|---|---|
| downtrend-duration-analyzer | `analyze_downtrends.py`: `apikey` in params, `{e}` to stderr |
| value-dividend-screener | `screen_dividend_stocks.py`: FINVIZ `auth` in params, `{e}` to stderr |
| dividend-growth-pullback-screener | `screen_dividend_growth_rsi.py`: FINVIZ `auth` in params, `{e}` to stderr |
| parabolic-short-trade-planner | `check_live_apis.py`: `apikey` in params, `{e}` to stdout |
| canslim-screener | `check_institutional_endpoint.py`: `apikey` in params, `{e}` to stderr |
| theme-detector | `representative_stock_selector.py` (`auth=` in URL, `logger.exception`) and `finviz_performance_client.py` |

These skills need redaction (the `_redact` pattern in technical-analyst) in a
follow-up before the axis can pass; their code is unchanged here. The collector
now flags this pattern (`exception_key_leak_findings`) and counts it against
`clean`. The scan is a file-level heuristic, not a data-flow proof, and it does
not check logging of the key value in general.

Policy for the three skills with no key read in their scripts
(`edge-candidate-agent`, `kanchi-dividend-review-monitor`) or a caller-provided
key only (`options-strategy-advisor`): they are recorded `passed` because their
`integrations[]` declare a key source and the scripts make no key-bearing
requests; the rationale says so explicitly. The global `audit.baseline_commit`
is intentionally left untouched (the #588 precedent pins per-axis evidence at
per-override `assessed_commit` values instead).

## Not covered by this PR (tracked under #496)

1. `instruction_contract` for every canonical-workflow skill — follow-up.
2. The "stale-evidence reset rule enforced by `validate_skills_index.py`" — this
   rule currently exists only as prose in
   [`docs/dev/production-verification.md`](production-verification.md)
   ("Keeping evidence current"); no mechanical staleness reset exists in the
   validator. This PR does **not** claim to satisfy that criterion and leaves it
   open.
3. `unit_tests` re-backfill of the skills left `not_verified` in step 1 (#588,
   47 skills) — follow-up.

## Collector prerequisite follow-up (#783)

The collector is advisory. A mechanically clean result plus explicit confirmation
only proposes `passed`; it does not perform the five-dimension human security
review, certify historical verification metadata, or modify the index/baseline.

Executable Python skills must have `requirements.txt`. Prompt-only skills need
no manifest. The timeout prerequisite is evaluated per recognized network call,
not by the presence of a `timeout=` string anywhere in the skill. The report
includes `network_applicability`, `network_calls` (path, line, call and bounded
argument evidence), and `network_timeout_findings`. Missing, None, boolean,
nonpositive, infinite and dynamic/unproven timeout arguments prevent a clean
proposal even with `--reviewer-confirmed`. Each connect/read tuple component must
be a finite positive literal. `timeout_present` remains a legacy diagnostic,
not evidence that every request is bounded.

Direct requests/httpx/aiohttp/urllib calls, imported aliases, and constructor-bound
sessions (including `self.session = requests.Session()`) are inspected. Dynamic
dispatch, escaped clients/callables (including return values and collections),
ambiguous imports, rebinding, delegated SDK operations, parse/read errors and otherwise
unresolved network imports produce explicit gaps for human review. `urllib.parse`
URL manipulation alone is local and needs no timeout. This deliberately limited
static analysis may request review of valid wrapper/default timeout paths; it
is not whole-program data-flow analysis or proof of an overall wall-clock bound.
It does not validate the contents of dependency manifests; use the dependency
checker separately. Existing verification metadata is not rewritten by this scan.

Both `--skill` and `--reviewer-confirmed` must name eligible reconciled production
API consumers. Unknown/ineligible IDs (including mixed valid/invalid selections)
return exit 2 with eligible IDs on stderr before any output directory/report is
created or overwritten. An eligible confirmation outside the selected subset
has no effect on unselected skills.
