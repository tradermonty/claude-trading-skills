# Offline equity review handoff

Use a full repository checkout, Python 3.11+ and PyYAML. Keep the existing default workflow for non-equity work. This optional path consumes an explicit draft from a researcher or the designer. It does not infer a trading rule from a ranking or a release study.

## Prepare one JSON bundle

1. Preserve the original miner JSON as `discovery`. The study must have `status=RESEARCH_ONLY`, a PASS/WARN `panel_status`, its `check_hash` and the panel `input_hash` (or `panel_hash`). For independently specified rules, supply the same fields from the pinned checker run and keep the source study with the record. Validate source files with the research panel checker first. Hashes bind artifacts, they cannot verify data licensing, source authenticity or timestamps.
2. Put the strategy designer's draft object under `draft`. Give it a unique `id` per trial and a `research` object containing `family`, `parent` (null for a root), `seen_periods` (nonempty string list), `hypothesis`, `controls` (nonempty string list), `panel_hash`, `discovery_sha256`, `kind` (rule, event or ranking) and optionally `context` (selection, price_proxy or event). For a child, include the prior equity v1 `ledger` in the bundle, excluding the new trial. Persist the same canonical family name across the chain. Never represent a research-only study as an independent rule.
3. Compute discovery_sha256 over discovery, then draft_sha256 over the complete draft including research. For either object x, use `hashlib.sha256(json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()`. Keep numeric types stable. Put the reviewer evidence under `evidence` with draft_sha256, expected_events and observations containing date, security_id, gross_excess_bps, factor_adjusted_bps and cost_bps. Count missing measurements in the denominator. Never convert study returns into executed evidence.
4. Only after independently checking detector support in the target pipeline, supply `downstream` with `passed=true`, the same draft_sha256, `interface=edge-finder-candidate/v1`, the 40-character lowercase Git `revision` tested, `entry_family` and `dispatch`. Allowed pairs are pivot_breakout/vcp_detection, gap_up_continuation/gap_up_detection and panic_reversal/panic_reversal. This is an operator attestation checked locally. The command does not run or authenticate an external pipeline. Missing or mismatched support blocks export. Never invent proof to unblock a run.

## Execute and inspect

Run `python skills/edge-pipeline-orchestrator/scripts/equity_pipeline.py --bundle trial.json --output-dir reports/equity`. Run only one writer per directory. Inside the trial ID digest, numbered attempts retain the input bundle and result. Valid measured reviews also save review.json, ledger.json and a single follow-up in result.json. The ledger records empirical outcomes separately from export eligibility. Preserve the prior ledger when starting a child trial.

- Blocked attempts return 1. Fix missing evidence or proof and pass `--resume` with the identical draft. Keep the declared event count, prior observations and supplied ledger unchanged. Missing observations can be added. A changed draft or corrected population needs a new trial ID linked to the original trial. Duplicate attempts do not replace previous results.
- Rejections, duplicate trials and untouched research blueprints produce no candidates. Keep unmatched cases and losing ideas in the history. An exit code of zero alone never authorizes export.
- Eligible attempts contain a local candidates directory and research context in metadata. Compare generated defaults with the intended execution rules before backtesting. This is not live execution or an out-of-sample result.

The synthetic CLI fixtures in the repository's test_equity_pipeline.py demonstrate the input fields and the resume path.
