# Lookahead test contract

## Frozen plan

Use the bundled `assets/example.json` as the schema example. Files are UTF-8 JSON. Use finite JSON numbers, unique field names and one ordered decision per declared session. All IDs and decision labels use up to 120 ASCII letters, digits, dots, underscores, colons and hyphens, starting with a letter or digit. The CLI accepts no command or module names.

| Field | Meaning |
|---|---|
| `run_id`, `strategy_version` | Must agree with the audit claim. |
| `runner`, `runner_version` | Identify the fixed implementation that produced the baseline and all reruns. Only the bundled `demo` runs from the CLI without responses. |
| `seed`, `execution_lag_sessions`, `training_window_sessions` | Nonnegative integers below 10¹². Training length zero means expanding history or no fitted model. |
| `decision_times` | Complete ordered calendar. Use ISO timestamps such as `2025-01-08T16:00:00-05:00`, with seconds and either Z or a numeric UTC offset. Use the exchange's local offset on each date. |
| `cutoffs` | Distinct increasing timestamps on listed session dates using that session's offset, starting no earlier than the first decision. A cutoff before the close excludes that close. Include later observations to perturb. |
| `tolerance` | Nonnegative `weight_abs` and `nav_rel`, in decimal units. Values above 1e-6 trigger an auditor warning. Exact comparisons apply to selections, decisions and orders. |
| `decision_inputs` | Map each input name to `kind`, `availability` and `rows`. Include declared but unavailable sources with empty rows. |
| `baseline` | Frozen response to the unchanged full request, required for comparison. Keep this separate from the independently generated repeat. |

Each input has kind `price` (positive), `membership` (boolean), `feature` or `training` (numeric). Each row contains `key`, `event_at`, `available_at` and `value`. Use separate publication timestamps for revisions to the same key and event. Rule `effective_and_published` uses the later timestamp. Rule `published` permits an earlier announced event only when the field is observable on announcement. Timestamps equal to the cutoff are available. Dates alone cannot establish actual availability.

## Reruns

For each cutoff, the tester changes one input at a time. It deletes unavailable rows in one run. In a separate run it replaces their numeric values with deterministic seeded perturbations or reverses membership flags. Historical values, other inputs and the declared calendar stay unchanged. No modifiable row means incomplete coverage. This design may miss errors that require simultaneous changes to multiple inputs.

`--prepare` produces `requests.json`, a map keyed by `repeat` or comparison ID. Every job contains `data`, `end_at` and `input_sha256`. The digest covers the first two fields serialized as sorted-key JSON with standard Python separators, UTF-8, unescaped Unicode and a trailing newline. The full request excludes the baseline, tolerances and cutoffs. The report includes a separate digest of the entire plan. Hashes bind the supplied files and settings. They cannot prove the runner actually used them.

Run the unchanged request once to freeze `baseline` before running the independent repeat. Preserve the frozen plan, original input versions and trusted implementation alongside the results. Send responses in a JSON object keyed by the same request IDs. Each value contains the request's `input_sha256`, the actual integer `seed` and ordered `records`. Never copy the original output as the repeat.

| Record field | Definition |
|---|---|
| `at` | Exact timestamp from the plan, one record per decision through `end_at`, including idle sessions. |
| `selection` | Ordered list of distinct selected IDs. A changed rank counts. |
| `decision` | Action or state ID. |
| `weights` | ID to decimal portfolio weight. An omitted position carries zero weight. |
| `orders` | Stable order ID to signed requested quantity. Keep intents at decision time, including orders still pending at the cutoff. Use distinct IDs if terms differ. |
| `nav` | Positive account value at the decision, before any synthetic end-of-run liquidation. Include only fills already observable at the decision. |

Do not supply a future fill's realized quantity as the earlier order intent. Exclude terminal liquidation rows and forced sale costs from these snapshots. If a clean pre-liquidation snapshot cannot be reconstructed, omit that response and report the gap. Never silently drop a decision from both sides.

## Trusted Python adapter

Operators can import `lookahead` from this skill's `scripts` folder in their own reviewed local program. No file in the plan can choose or import a callable. Each invocation gets a fresh copy of the inputs. Restore all strategy and model state, randomness and caches before each invocation. Recompute the entire tested pipeline, including fitted features, under each input change. A precomputed feature alone cannot verify the training pipeline.

```python
import lookahead

plan = lookahead.read("assets/example.json")
jobs = lookahead.prepare(plan)
answers = {key: lookahead.respond(job, lookahead.demo) for key, job in jobs.items()}
report, evidence = lookahead.run(plan, responses=answers)
assert report["status"] == "PASS"
```

Replace the demonstration function with a trusted `adapter(data, end_at)` returning the records above. Pass it directly via `lookahead.run(plan, adapter=adapter)` to stream jobs, or use `respond` to compute responses separately. Use `end_at` to limit emitted snapshots. The trading logic must not force an exit or change its decisions because the recording ends. Preserve the strategy's original logic, including possible defects, during the test.

For an as-of refit, `lookahead.history(data, name, at)` returns the latest available vintage per event and key. For training inputs it also applies the rolling window of declared decision sessions ending at `at`. Include all required training sessions in the calendar. Refit the transformation or estimator on those rows for each decision when the strategy calls for a refit. Record the label's actual availability time, including any horizon needed to observe the target. Raise `ValueError` when a required history cannot be built. A callback runs as ordinary trusted Python and requires independent review.

## Auditor handoff

Use the same run ID, strategy version, execution lag, full decision input names and session calendar in the auditor. Copy each evidence file beside the audit manifest, without rewriting its bytes, and append the entries of `artifacts.json` to the manifest's `artifacts` array. The auditor verifies the hashes and scope. Include the full report for human review and retain the raw reruns separately.

The complete comparison includes every decision through the cutoff. A2 version 1.0 accepts only session dates strictly before the cutoff minus the execution lag. For example, on a five-session calendar with a Wednesday cutoff and one-session lag, only Monday is eligible. The tester recomputes the counts on this shorter window. A change in selection, decision or order counts once per decision time. Weight changes use the largest absolute per-key difference. NAV changes use the absolute difference divided by baseline NAV.

A2 evidence is omitted for empty eligible windows and changes that occur only outside those windows. Positive exports for an input are withheld if any of its tests are incomplete or a failure cannot be represented. The full report remains authoritative for these limitations. Other comparisons can still produce evidence for their own inputs. A2's timestamp trace stays `NOT_TESTED` because declared availability was used without independent verification.
