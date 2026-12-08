# Snapshot and Output Contract

## Contents

- [Top-level snapshot](#top-level-snapshot)
- [Security records](#security-records)
- [As-traded dividends and splits](#as-traded-dividends-and-splits)
- [Validation](#validation)
- [Output](#output)

## Top-level Snapshot

Use UTF-8 JSON with no duplicate object keys, non-finite numbers, or comments. `profile` is required; the engine does not silently choose a universe.

```json
{
  "schema_version": "g1-snapshot/v1",
  "as_of": "2026-06-30",
  "collected_at": "2026-07-01T00:00:00Z",
  "profile": "custom",
  "universe": {
    "name": "Fictional demonstration universe",
    "effective_date": "2026-06-30",
    "source": "synthetic-example",
    "complete": true,
    "members": ["SYN1"]
  },
  "securities": []
}
```

The abbreviated `securities` array above must be populated before execution. Use the bundled `assets/example_snapshot.json` for a complete runnable example.

| Field | Contract |
|---|---|
| `schema_version` | Exactly `g1-snapshot/v1` |
| `as_of` | Decision date, exactly `YYYY-MM-DD` |
| `collected_at` | ISO timestamp with timezone, on or after the decision date |
| `profile` | `g1_dow` or `custom`; no default |
| `universe.name` / `source` | Nonempty descriptions; cite the dated membership evidence |
| `universe.effective_date` | Must equal `as_of` |
| `universe.complete` | Must be boolean `true` |
| `universe.members` | Nonempty unique uppercase tickers; exactly 30 for `g1_dow` |
| `securities` | Exactly one record per member, including explicit unavailable records |

Ticker syntax is an uppercase initial letter followed by up to 15 uppercase letters, digits, periods, or hyphens. `BIL` is reserved for the residual allocation and cannot be a universe member.

## Security Records

For usable evidence, supply:

```json
{
  "symbol": "SYN1",
  "company_name": "Synthetic Growing Dividend Company",
  "identity_verified": true,
  "price": {
    "date": "2026-06-30",
    "close": 100.0,
    "basis": "decision_date",
    "currency": "USD",
    "source": "synthetic-example"
  },
  "dividends": {
    "basis": "decision_date",
    "basis_date": "2026-06-30",
    "currency": "USD",
    "source": "synthetic-example",
    "complete": true,
    "coverage_start": "2021-01-01",
    "coverage_end": "2026-06-30",
    "events": [
      {
        "ex_date": "2021-11-15",
        "amount": 0.2,
        "label": "Ordinary",
        "frequency": "Quarterly",
        "available_date": "2021-10-20"
      }
    ]
  }
}
```

This excerpt illustrates field names; one event cannot satisfy four completed years. Include the complete event history required by the decision window.

### Price

Require a positive finite JSON number, never a boolean or numeric string. `date` must equal `as_of`; `basis` must be `decision_date`; `currency` must be `USD`. Do not supply dividend-adjusted total-return prices.

### Dividend history

`complete` is an explicit evidence assertion, not a fact the engine can discover from an API array. Verify pagination, coverage, security identity, and source corrections before setting it true.

`coverage_start` must be at or before January 1 of the earliest completed window year, and `coverage_end` must reach `as_of`. Include an earlier regular payment to establish the first full year. A snapshot may contain future event tails; those are ignored.

For `basis: decision_date`, require `basis_date == as_of`. Every included amount must already use that date's share units. For raw event-date amounts, use the split representation below.

Each event requires `ex_date` and a positive finite numeric `amount`. Optional fields:

- `label` and `frequency`: source labels, used only to identify explicit specials.
- `available_date`: publication/availability evidence as `YYYY-MM-DD`; omit when unknown.
- `source`: overrides the history-level source for that event.
- `currency`: defaults to the contract's USD basis when absent; an explicit non-USD currency is rejected.

The history-level `currency` is also optional and, if supplied, must be USD. Omission means the caller has supplied USD evidence; the engine does not perform FX conversion.

### Unavailable records

Keep unavailable members in the input:

```json
{
  "symbol": "SYN1",
  "company_name": "Synthetic Company",
  "data_status": "unavailable",
  "data_reason": "Complete dividend history could not be established."
}
```

Such a record remains visible as a rejected candidate with a `data:` reason. For ordinary usable records, omit `data_status` or set it to `available`. Missing or false `identity_verified`, absent price/history, or incomplete dividend coverage also produces data rejection.

## As-traded Dividends and Splits

For `dividends.basis: as_traded`, omit `basis_date` and add this security-level object:

```json
{
  "splits": {
    "complete": true,
    "source": "synthetic-example verified corporate actions",
    "coverage_start": "2021-01-01",
    "coverage_end": "2026-06-30",
    "events": [
      {
        "effective_date": "2024-06-10",
        "numerator": 4,
        "denominator": 1,
        "event_type": "share_split",
        "verified": true,
        "source": "synthetic-example issuer notice"
      }
    ]
  }
}
```

Use `events: []` when a verified complete ledger establishes that no true split occurred. Ledger coverage must start at or before the dividend-history coverage start and continue through `as_of`.

Require positive finite numerator/denominator values, exact `event_type: share_split`, and boolean `verified: true`. A split-level source may inherit the ledger source. If a split supplies `available_date`, a historical effective split unavailable by `as_of` is an input error.

Ignore future effective splits. Reject conflicting ratios on one date, unverified historical actions, and spin-off factors. Divide each raw DPS by the product of split ratios strictly after its ex-date and on or before the decision date.

## Validation

`InputError(ValueError)` stops the screen for structural errors, invalid numbers/dates, mixed or ambiguous share/currency units, conflicting duplicates, incomplete universe membership, or an insufficient verified split ledger. No success artifacts are written for invalid input.

Data gaps in a known member produce an audit row and conditional allocation instead of removing the member silently. Economic failures are ordinary screening results, not program errors.

The CLI rejects duplicate JSON keys at all nesting levels. The Python function accepts a parsed `dict` through `screen_snapshot(payload)` and does not modify it. It returns the same result for the same input; no wall-clock run timestamp is injected.

## Output

The report schema is `g1-screen/v1`. Principal fields:

| Field | Contents |
|---|---|
| `rule_version` | Fixed version of the G1 calculation contract |
| `as_of`, `profile`, `universe` | Decision context and supplied membership provenance |
| `input_sha256` | SHA-256 of UTF-8 canonical JSON: sorted keys, compact separators, unescaped Unicode, no non-finite values |
| `summary` | Universe/eligible/selected/data-incomplete counts, residual BIL weight, `indicative_only: true` |
| `candidates` | One row per member, sorted by ticker |
| `selected` | First ten eligible rows in ranking order |
| `allocations` | Selected stock weights and BIL when residual is positive |
| `warnings` | Specific provenance, interpretation, and data-gap limitations |
| `provenance` | Collection time, availability policy, and explicit false full-vintage-PIT certification |
| `rules` | Thresholds, exclusions, tolerance, ranking, and allocation formula |

Candidate rows contain status, eligibility, selected flag, rank, target weight, four annual DPS totals, three annual growth rates, three-year CAGR, previous-year dividend yield, latest regular ex-date/age, pre-window evidence, reason codes, data/economic failure flags, and filtering counters.

Additional audit fields include decision close, price and dividend sources, input dividend basis, normalized basis date, split events used, missing-availability count, and any unavailable-data note. Rates and weights use decimal fractions: `0.05` means 5%.

The CSV contains one row per candidate. Nested annual totals, reason lists, and split lists are encoded as JSON strings within cells. The Markdown is a readable summary; JSON retains the fuller audit.
