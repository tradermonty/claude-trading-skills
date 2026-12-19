# Discovery recall

Use this read-only check to locate where previously interesting symbols disappeared. It reads an archived direct discovery or full-snapshot screen, makes no API calls, and never changes ranking or underwriting decisions.

## Inputs

Run from the skill directory after installing `requirements.txt`. Pass the directory containing `run-summary.json` and `audit/`. A collection snapshot alone lacks the ranked provider pool.

```bash
python3 scripts/discovery_recall.py --gold-set gold.yaml --run-dir /path/to/recorded-run
```

Use a versioned YAML file. Record each symbol once, in uppercase. For historical checks, include the UTC date it was a live candidate and a reference to the dated record where you observed it. The tool checks for a source label. The operator must verify the underlying source.

```yaml
version: example-v1
kind: historical
symbols:
  - symbol: FIC1
    as_of: "2026-08-29"
    source: "Example dated research log, entry 14"
```

The bundled `assets/discovery-gold-v1.yaml` has `kind: synthetic`. Issue #345 names nine symbols but gives no candidate dates for them. Its fictional cutoffs and the compact recorded test fixture serve only to check the code. The fixture lives in the repository's `scripts/tests/fixtures/discovery-recall/` under this skill, outside the distributed archive. The test verifies the recorded row order and completes both audit templates with the artifact hashes in a temporary directory. Keep its results separate from historical observations.

## Reading the JSON

- The comparison uses the latest UTC date across the analysis, broad-screen audit generation and estimate evidence, including verified snapshot retrieval, normalization and screen start. Backdating the analysis alone cannot make a later screen eligible. A date after a symbol's cutoff gives `after_gold_as_of`, with no stage results for that name. All other gold names count in Recall@K, including those absent from the listing universe.
- `seeded` means present in the estimate frame. Bounded and bulk runs use enriched estimate membership and normalization status. A sharded run uses the entire universe's audited attempts, with `evaluable` as valid. Unattempted estimates have `valid_estimate: null`.
- Recall@30 and Recall@50 are fractions of eligible gold names in the first 30 or 50 rows of the ranked provider pool, before broad-screen decisions. A smaller pool uses all available rows. The alphabetical audit list is only a membership check.
- `lane_coverage` counts eligible gold names in each provider lane across the entire pool. A name in two lanes counts once in each. `deep_dive` means selected in the committed plan, independent of packet creation and later research completion.
- `false_exclusion_rate` is the fraction of eligible gold names with valid estimates absent from the provider pool. It measures misses relative to the supplied gold set. An unseeded name or unavailable estimate reduces recall but stays outside this rate. The metric alone cannot establish that an exclusion was a mistake.
- An empty denominator gives `null`. Exit 0 means at least one comparable date, 3 means none, 1 indicates invalid or incomplete evidence and 2 indicates CLI usage or a missing dependency. Review `run_status` and `ranking_scope` before comparing runs. A diagnostic run retains its limitations.

The harness cross-checks the producer's audit hashes, counts, timestamps, pool order, selections and snapshot identifiers. It cannot reconstruct missing source history or verify a coordinated rewrite of the entire run.
