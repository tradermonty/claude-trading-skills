# Replication files and handoff

## Coordinator plan

Use the field names in [plan.json](../assets/demo/plan.json). Each list is explicit. All input names refer to regular files beside the relevant JSON document. Use plain ASCII filenames without directories or symlinks. Files are limited to 64 MiB each. The CLI reads data into memory.

| Field | Meaning |
|---|---|
| `spec` | Public to reviewers. Freeze run ID, strategy version, universe, source vintages, required upstream models, clock, net costs, seed, ordered session dates including anchor, currency, expected columns and nonnegative absolute tolerances. Document every dependency even if unavailable. |
| `reviewers`, `comparator` | Fixed implementer IDs and one comparison lead. Use lowercase letters, digits, hyphens or underscores, starting with a letter, up to 32 characters. |
| `reviewer_files` | One rules document and at least one input. UTF-8 CSV, Markdown, JSON and TXT only. |
| `author_files` | One reference trace and optional code or notes. The coordinator stores bytes without executing them. |
| `disclosure_reviewed` | Explicit human review of allowed inputs and the spec. Required even after checking filenames and known answer patterns. |

For every file specify `name`, `role`, lowercase SHA-256 digest of its exact bytes and `required_for`, the step to flag if unavailable. Calculate hashes with `sha256sum` or equivalent before transfer. Preserve line endings. A missing model input should identify which part of the study cannot be reproduced. If only frozen scores are supplied, record that retraining was excluded.

The command creates a fresh local workspace with two separate directories, a private plan record and receipts. The reviewer packet contains only the approved inputs, rules, generated spec, instructions and checksum inventory. Verify its digest independently before opening files. Keep the full workspace private. The CLI checks local integrity but cannot prevent someone with write access from replacing both data and checksums. Record digests and times independently. After any failure, retain the evidence and investigate before starting another run. Do not overwrite the first attempt.

## Trace and submissions

Use the exact CSV header `date,key,selection,signal,order,fill,weight,nav`. Give each session at least one record. Choose stable keys that identify the same decision across implementations, including a sequence if there are multiple events. Keep a row for a no-trade day.

- Use ISO dates and unique date/key pairs. Sorting uses date, then key, then header order.
- Selection, signal, order and fill are exact text. Define a canonical representation for side, quantity, price and timing in the rules. Use a dash for an absent event.
- Weight is a decimal fraction. NAV is positive net portfolio value in the stated currency with no external flows. Repeat the same portfolio NAV on all rows for that day. The absolute tolerances in the plan apply to weight and NAV.
- Missing keys are reported and never imputed. A reviewer missing an entire date gets no A1 export. An incomplete author calendar blocks comparison.

Each [submission](../assets/demo/ada.json) binds the reviewer ID to the packet hash, replay kind, prior access declaration, code reference, environment, interpretation, preliminary conclusions and output filename and hash. The environment should include exact dependency versions and rerun instructions. The code reference should pin the implementation in a separately controlled archive. The CLI does not fetch it. The coordinator's timestamp records receipt, not authorship.

Use `independent_implementation` for a separate implementation and `same_code_replay` for rerunning reference code. Prior access, role overlap and same-code reruns limit the blind claim. A declared independent run with prior exposure or overlapping roles is withheld from independent A1 export. A same-code rerun exports under its own kind. Corrections go into separate revision directories and cannot replace a first attempt.

## Handoff to the auditor

Compare into a fresh directory outside the workspace. The command returns 0 when it writes results, even if differences exist, and 2 on input or workflow failure. The report distinguishes match from difference and declared blindness from procedural limitations. Default mismatch cause is `unresolved`. After investigating, supply an optional JSON file via `--explanations` to a new comparison directory.

```json
{"ben":{"cause":"implementation_error","note":"The order logger wrote one share while the fill used two."}}
```

Other allowed causes are `rule_ambiguity`, `source_difference` and `unresolved`. Explanations are comparator annotations, never inferred from the numbers.

For each eligible reviewer, copy `nav.csv` and `replay.json` into a separate audit directory alongside a matching audit manifest. Append the two artifact entries and one series from `manifest-fragment.json` to the corresponding arrays. Keep the author's original net NAV as the strategy, using the exact same calendar, run, version, anchor, period, currency and cost basis. For a full audit also list the replay artifact ID in `full_audit_evidence.replay`. Additional full-audit requirements still apply. The demo already assembles a standard audit manifest per reviewer.

The auditor recomputes A1 differences from NAVs normalized to their own initial values, with relative thresholds of 1e-9 for same-code replays and 1e-4 for independent implementations. This is distinct from the absolute tolerances used for trace comparison. A passing A1 check cannot resolve mismatched trades, role overlap, future leakage or unfunded orders. Record these separately.
