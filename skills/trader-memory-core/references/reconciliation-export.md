# Export remaining equity positions for reconciliation

Use this local snapshot with the portfolio manager's `reconcile_positions.py`.
No orders, network requests, index repairs or thesis edits are performed.

1. Freeze the broker and memory views for the same account and capture instant.
   Keep the complete thesis directory, including `_index.json` and the full
   `th_*.yaml` files. The export checks them together without creating a lock.
2. Verify the account for every ACTIVE and PARTIALLY_CLOSED thesis. Memory
   has no native account identifier. Save a private UTF-8 JSON object mapping
   each open ID to one non-sensitive alias. For example, a fictional account
   with two open theses could use this map.

```json
{
  "th_ficta_div_20261017_c0de": "paper_demo",
  "th_fictb_div_20261017_0123": "paper_demo"
}
```

3. Run from the repository root in an environment with PyYAML and jsonschema.
   Replace the example paths, alias and timezone-aware capture instant with
   verified values. Use an existing private output directory outside the store.

```bash
python3 skills/trader-memory-core/scripts/export_memory_positions.py \
  --state-dir state/theses --account-map reports/thesis-accounts.json \
  --account-scope paper_demo --as-of 2026-10-20T12:00:00Z \
  --confirm-complete --output reports/memory-normalized.json
```

The version 1 snapshot contains the account alias, UTC capture time, completeness
flag and sorted LONG equity rows with decimal-string `position.shares_remaining`.
A verified empty account needs a valid index and an empty map `{}`. Never delete
a record or change a timestamp to make the comparison pass.

The exporter starts with the original shares and subtracts each recorded sale
in order, rounding the balance to eight decimal places after each trim. It
requires the result to equal the saved balance exactly. A missing trim quantity
or a discrepancy stops the export. If the export fails, stop both allocation and
rebalance review. Do not reuse a previous snapshot.

Missing or extra assignments, mixed accounts, unsupported open instruments,
duplicate symbols, missing remaining quantities, inconsistent records and
changes detected during export block the snapshot. Resolve these manually.
The operator remains responsible for the truth of the account mapping, capture
time and completeness. Recapture both inputs if either view changes.

Success exits 0. Without `--output` the snapshot goes to stdout. File output
requires a new path on a filesystem supporting hardlinks. Existing files
are never replaced. Protect all inputs and results as private holdings data.
Input or write errors exit 1 and argument errors exit 2. Stop on any error.
