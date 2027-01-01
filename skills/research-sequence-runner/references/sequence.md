# Research sequence protocol 1.0

## Installation and trust

Use the backtesting plugin, a repository checkout or these adjacent skill directories with their original names and contents.

- research-sequence-runner
- portfolio-complement-search
- strategy-portfolio-analyzer
- strategy-signal-library
- genetic-strategy-search
- strategy-robustness-tester
- strategy-research-journal
- trading-strategy-auditor

All adapters use the Python standard library. The runner resolves installed siblings only. Store work on a local filesystem with reliable locking and atomic rename. Keep directories private and retain independent backups of the plan and journal. Digests detect changed contents under a trusted local installation. They cannot authenticate a substituted directory or attest that an external custodian followed the protocol.

## Input

Run the [preparer](../assets/example/walkthrough.md) to produce a complete fictional `sequence.json`. This is a UTF-8 JSON object. All fields are required. Duplicate keys, extra top-level fields, non-finite numbers, executable configuration, user-defined stages and alternate graphs are unsupported. File hashes are SHA-256 in lowercase hexadecimal. Object digests use UTF-8 JSON with sorted keys, no ASCII escaping, no whitespace or trailing newline, omitting the digest field being computed.

| Fields | Version 1 constraints |
|---|---|
| `schema`, `schema_version` | `research_sequence`, string `1.0` |
| `execution_id`, `family_id`, `hypothesis_id`, `revision_id`, `holdout_id`, `run_id`, `comparator` | Distinct IDs, 1–40 lowercase letters, digits or hyphens starting with a letter or digit. Reserve a new final run ID. Match the existing [journal](journal.md). |
| `strategy_version`, `data_version` | Fixed implementation and dataset labels, 1–96 alphanumeric characters or periods, underscores and hyphens, starting with a letter or digit. Preserve individual rule IDs separately. |
| `route`, `scope`, `explore` | `pool` with `portfolio`, or `genetic` / `frozen` with `standalone`. See [routing](routes.md) for studies, relative paths and budget calculations. |
| `seed`, `budget` | Final seed 0–999999999999. Integer limits `candidates` 1–5,000 and `runs` 2–10,000. Nested studies pin their own seeds. Reserve one final bundle including its predeclared checks. |
| `periods`, `calendar` | Three ordered disjoint intervals `development`, `validation` and `final` with ISO `start` and `end` dates. Calendar `{"kind":"weekdays","holidays":[]}` with explicit excluded dates. The final start is the initial capital anchor. Both boundaries must be sessions. |
| `clock`, `decision_inputs` | `close_to_next_open` in New York time. List 1–64 unique input names such as `close_price` using lowercase letters, digits or underscores. |
| `costs`, `capital`, `currency` | Per-side `fee_bps` and `slippage_bps`, nonnegative and below 10,000 combined. Positive initial capital and uppercase three-letter currency. |
| `objective`, `checks` | Maximize net `total_return`. Declare `min_return`, nonnegative `min_improvement`, positive fractional `max_drawdown` below 1 and absolute `tolerance` from 0 through 0.000001. |
| `runner`, `final_data_sha256` | `external-v1` is a manual file exchange. Get only the fingerprint of the sealed dataset from its custodian. There is no final data path in the plan. |
| `final_checks` | Ordered list `["A1","A2","A4","A6","A7"]`. Append `"A10"` for portfolio claims. The actual auditor reports all ten checks. |
| `inputs` | Map 1–256 relative JSON/CSV names to exact byte hashes under `inputs/` beside the sequence. No symlinks or traversal. Keep each file below 64 MiB and the set within 128 MiB. Include every referenced development file and no sealed observations. |
| `quality` | Require `status: PASS`, matching `clock` and `data_version`, validation end as `cutoff`, positive integer `checked_rows` and `inputs_sha256` equal to the object digest of `inputs`. Supply a genuine prior quality assessment. The runner verifies this binding and the adapters' data checks. It cannot certify the provider. |

### Stage graph

`stages` is a fixed array. Each entry has `id`, `after`, `output` and string `version` equal to `1.0`. The first entry uses an empty dependency array. Every later entry depends on exactly its immediate predecessor. Each stage receipt contains this output schema, `schema_version`, the previous transition hash, artifact hashes, `data` and its own `receipt_sha256`.

| ID | Output | Decision |
|---|---|---|
| register | research_registration | Check lineage, freshness, declarations and trial budget. |
| explore | research_candidates | Preserve proposals, decisions, admitted runs and exclusions. |
| validate | research_validation | Compare aligned dates and thresholds within each run. Stop if no survivor qualifies. |
| freeze | frozen_research_claim | Select one survivor, record the trial, close the revision and pin the claim. |
| evaluate | research_final_result | Require the exact claim digest, record access and issue one external request. |
| audit | trading_strategy_audit_report | Read the actual audit disposition, unresolved evidence and blockers. |

## One final request

After review, `resume --release` requires the exact `claim_sha256` shown by status. The journal records access before the runner writes `request.json` of type `research_final_request` 1.0. Deliver only that request, the corresponding locked implementation and the sealed data to the trusted offline evaluator. The evaluator must verify the claim, code, cutoffs, terms, data digest and check list, enforce one run per request and return its original result on recovery. Log every additional real access in the journal. A new work directory never restores freshness.

Return one object with these exact fields through `resume --result`.

- `schema` is `research_final_result` and `schema_version` is `1.0`. Copy `request_sha256` from the envelope. Copy `run_id`, `candidate_id`, `strategy_version`, `data_version`, `final_data_sha256` and `runner` from its claim.
- `status` is `completed` or `failed`. On failure supply empty lists for `net` and `comparator`, and empty objects for `metrics` and `evidence`. Failure consumes the final evaluation.
- On completion supply [dated net returns and evidence](audit.md). Both arrays contain decimal values after costs. A missing series is an empty array. Partial or shifted rows fail reconciliation. Optional values inside `metrics` are `total_return`, positive depth `max_drawdown` and `improvement`. The runner computes the journal statistics from dated rows. Missing evidence stays visible.
- Add `result_sha256` last using the object digest convention. Compare with the local example response for field names. Never use the example generator for real research.

The runner compounds dated returns at 34-digit decimal precision for the validation limits and the final improvement check. It applies the declared absolute tolerance before converting metrics to JSON numbers. At zero tolerance, omit the optional improvement if you cannot report it exactly.

The runner checks the submitted evidence against the frozen claim before recording the final score. If the bundle contains evidence from a different run or version, the original request stays open and the journal retains its single view. Recover the correct response to that request from the evaluator without rerunning the holdout.

## Resume and reconciliation

Start with `status --work-dir DIR` after any interruption. Keep the original sequence file, study data, journal and work directory in place. Local paths are stored in the private plan. A new nonce identifies each plan. The code fingerprint covers the Python version and the reviewed sibling scripts.

- `PLANNED` permits `run`. For existing work use `resume`. The directory lock admits one writer. Each transition appends a hash-linked row to `decisions.jsonl` and syncs it before atomically replacing `checkpoint.json`. A single complete event ahead of the checkpoint is recoverable. A torn log or changed inputs, code or artifacts stop the sequence.
- `IN_PROGRESS` means a verified receipt or pending acknowledgement can be recovered. Run `resume` without options. The same event IDs reconcile with the journal.
- `WAITING_FOR_INPUT` needs the original validation replies or final result as indicated by `next_action`. Never repeat the work merely to recreate a reply. `WAITING_FOR_RELEASE` requires explicit approval of the frozen digest.
- `RECONCILIATION_REQUIRED` means an interrupted dispatch lacks a durable result or a final view lacks a confirmed request. Reconcile with the custodian and the journal. No automatic retry or reset is provided. If evidence cannot be recovered, retain history and declare a new plan with fresh dates.
- `NO_SURVIVORS` stops before release. `FINAL_FAILED` is terminal. `AUDITED` means the report is available. Read `audit/audit.json` for the disposition. The current status and Markdown report are derived views. A status file left over from a crash can be stale.

Exit 0 indicates a recorded status, including a pause, failed final evaluation or HOLD. Invalid data returns 2. I/O interruption returns 1. The only permitted next action after a clean audit is human review. The runner never starts monitoring or trading.
