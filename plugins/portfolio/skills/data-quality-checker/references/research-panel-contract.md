# Research Panel Contract (`research_panel` 1.0)

Versioned offline input and report contract for point-in-time equity research
panels (issue #1026). A clean current stock list cannot establish historical
membership, so the checker compares observations against an independently
declared, dated roster and blocks incomplete inputs with `INSUFFICIENT_DATA`.
It never reports "no edge". Downstream consumers (cross-sectional and event
edge miners) are expected to gate on this report, so its shape is versioned and
kept stable.

Related contracts: [data provenance](../../../docs/dev/data-provenance-contract.md)
and [evaluation coverage](../../../docs/dev/evaluation-coverage-contract.md).

## Structural checks vs provider verification

Everything this checker does is **structural**: shapes, declared values,
internal consistency between files. It cannot know whether the files are true.
The report therefore carries `provider_verification.performed = false` and a
`not_checked` list naming what structure cannot prove:

- the roster matches the real index or universe membership history
- prices and volumes match the provider's or exchange's records
- corporate-action adjustments are correct and consistently applied
- delisting returns and terminal outcomes are accurate
- symbols and security IDs map to the intended companies
- the retrieved data is the dataset version and retrieval time claimed
- `available_at` timestamps reflect when data was truly knowable
- point-in-time industry labels follow the claimed classification scheme

Free-text declarations such as `source` are echoed, not verified.

## Input: manifest

One JSON file. Every file path is relative to the manifest, must not be
absolute, and must not contain `..`. A missing declaration, or a declared value
outside its enum, is an error and is never defaulted. Unknown extra keys are
ignored. Two roles may not point at files with identical content.

```json
{
  "contract": "research_panel",
  "schema_version": "1.0",
  "source": {
    "provider": "synthetic-fixture",
    "dataset": "research-panel-example",
    "retrieved_at": "2026-04-03T12:00:00Z",
    "notes": "optional free text"
  },
  "as_of_clock": {
    "timezone": "America/New_York",
    "observation_time": "close",
    "decision_rule": "next_session_open",
    "decision_time": "09:30",
    "availability_column": "available_at"
  },
  "universe": {
    "name": "Synthetic Example Universe",
    "membership_file": "membership.csv",
    "security_master_file": "security_master.csv",
    "allowed_security_types": ["common_stock", "adr", "reit"],
    "membership_kind": "point_in_time"
  },
  "observations_file": "observations.csv",
  "calendar_file": "calendar.csv",
  "corporate_actions": {
    "price_adjustment": "split_and_dividend_adjusted",
    "total_return": true,
    "delisting_returns": "included"
  },
  "period": {"start": "2026-01-05", "end": "2026-03-31"}
}
```

| Field | Rule |
|---|---|
| `contract`, `schema_version` | Must be `research_panel` and `1.0`. |
| `source.provider`, `source.dataset` | Non-empty strings. |
| `source.retrieved_at` | ISO-8601 timestamp with `Z` or an offset. |
| `as_of_clock.timezone` | IANA zone name. |
| `as_of_clock.observation_time` | Non-empty string, for example `close`. |
| `as_of_clock.decision_rule` | `next_session_open`: data dated D is usable at the open of the next declared session. `same_day_close`: usable at `decision_time` on D. |
| `as_of_clock.availability_column` | Observation column holding the knowledge timestamp, or `null`. When null, late data cannot be checked and the report carries the blocking finding `look_ahead_unchecked`, unless `as_of_clock.availability` is `assumed_from_decision_rule`. |
| `as_of_clock.availability` | Optional attestation, only `assumed_from_decision_rule`. It means the user asserts that data dated D is knowable by the decision time implied by `decision_rule`, without a per-row timestamp. With no availability column it turns `look_ahead_unchecked` into a warning and adds the gate flag `look_ahead_unchecked`. Any other value is a manifest error. Ignored when a column is declared. |
| `as_of_clock.decision_time` | `HH:MM` in the declared timezone. Required when `availability_column` is set. |
| `universe.membership_kind` | Optional: `point_in_time` (default) or `fixed_basket`. `fixed_basket` declares that the roster is fixed on purpose. It adds the warning `survivorship_unchecked` and the gate flag of the same name, and turns a static roster into a warning. |
| `universe.allowed_security_types` | Non-empty subset of `common_stock`, `adr`, `etf`, `preferred`, `reit`, `other`. |
| `corporate_actions.price_adjustment` | `raw`, `split_adjusted` or `split_and_dividend_adjusted`. |
| `corporate_actions.total_return` | Boolean. |
| `corporate_actions.delisting_returns` | `included`, `excluded` or `not_applicable`. |
| `period` | `start` and `end` dates, `start <= end`, inside the calendar. The calendar must extend at least one session past `period.end` when `decision_rule` is `next_session_open`, otherwise the last session cannot be checked. `period.end` must not be after `source.retrieved_at`. |

### CSV files

Headers are whitespace-stripped, blank header names are ignored, and duplicate
names are rejected. A row with more or fewer fields than the header is dropped
and reported as `csv_row_malformed`. Extra columns are ignored. Dates are `YYYY-MM-DD`.

| File | Columns |
|---|---|
| `membership_file` | `security_id,start_date,end_date,industry`. Intervals are inclusive; blank `end_date` means still a member. Industry is point-in-time per interval. A security may have several non-overlapping intervals. |
| `security_master_file` | `security_id,symbol,security_type,listing_date,delisting_date,delisting_reason,terminal_outcome`. One row per `security_id`. `delisting_date` and `terminal_outcome` are blank for securities that never left. |
| `observations_file` | `date,security_id,open,high,low,close,volume` plus the availability column when declared. |
| `calendar_file` | `date`. Declared trading sessions. The checker does not try to detect a calendar derived from the observations; supplying an independent exchange calendar is the user's responsibility and is listed under `provider_verification.not_checked`. |

`security_id` is the key everywhere. Symbols are labels and may change or
repeat over time; the same symbol on two `security_id`s is reported as `info`.

### Terminal outcomes

`terminal_outcome` is resolved when it is a finite number in `[-1, 10]`
(a delisting return) or one of `acquired_cash`, `acquired_stock`,
`merged`, `bankrupt`, `liquidated`, `went_private`, `moved_to_otc`,
`continues_trading`, `other_resolved`. Blank, `unknown`, `pending` and any
other value are unresolved. Use `continues_trading` for a security that left
the universe but kept trading. When `delisting_returns` is `included`, a
delisting inside the period needs a numeric return, not a code. `continues_trading`
contradicts an in-period `delisting_date`, and a `continues_trading` exit needs
at least one observation after the membership end. A membership exit inside
the period without an in-period delisting must be `continues_trading`; any other
code or a number is `exit_outcome_invalid`, because the security then has no
forward returns. `delisting_date` is the last trading day. A roster interval may
end up to one session after it (index effective-date convention); a later end,
or an open end, is `member_after_delisting`.

## Checks and findings

Each finding has `code`, `severity` (`blocking`, `warning`, `info`), `message`,
`count` and `examples` (first `--max-examples`, deterministic order). Rows are
scoped to declared sessions inside `period`.

| Code | Severity | Meaning |
|---|---|---|
| `manifest_invalid` | blocking | A declaration is missing or invalid; examples list each problem. |
| `file_missing`, `file_path_invalid`, `csv_unreadable`, `csv_missing_columns`, `csv_duplicate_header` | blocking | A referenced file cannot be used. Dependent checks are listed in `checks_skipped`. |
| `csv_row_malformed`, `csv_parse_error` | blocking | Row with the wrong number of fields (dropped), or a CSV the parser rejects such as an oversized field. |
| `file_role_alias` | blocking | Two roles point at files with identical content. |
| `invalid_date`, `blank_security_id` | blocking | Unparsable date or blank key; the row is dropped. |
| `period_outside_calendar` | blocking | Period not covered by the calendar. |
| `master_duplicate_security_id` | blocking | One `security_id` twice in the master. |
| `roster_security_not_in_master` | blocking | Roster ID absent from the master. |
| `security_type_unknown`, `security_type_not_allowed` | blocking | Type outside the enum or outside `allowed_security_types`. |
| `master_date_inversion` | blocking | `listing_date` after `delisting_date`. |
| `roster_interval_overlap`, `roster_interval_inverted`, `roster_industry_missing` | blocking | Roster interval problems. |
| `duplicate_keys_conflicting` | blocking | `(date, security_id)` repeated with different values. |
| `duplicate_keys_identical` | warning | Repeated with identical values. |
| `coverage_below_threshold` | blocking | A session below `--min-coverage`. |
| `member_never_observed` | blocking | A roster member with no observation on any of its member sessions. |
| `security_coverage_below_threshold` | blocking | A member observed on fewer than `--min-security-coverage` of its own member sessions and missing more than `--max-missing-sessions-per-security` of them. Short trading halts pass; the trade-off is that a security with a few genuinely missing bars is not blocked. |
| `member_after_delisting` | blocking | A roster interval ends more than one session after the security's `delisting_date`, or stays open. |
| `exit_outcome_invalid` | blocking | Membership ended in the period without a delisting and `terminal_outcome` is not `continues_trading`. |
| `look_ahead_unchecked` | blocking or warning | No availability column. Blocking unless attested with `as_of_clock.availability`; then a warning and a gate flag. |
| `survivorship_unchecked` | warning | `membership_kind` is `fixed_basket`; also a gate flag. |
| `pre_inclusion_observations` | warning | Observation before the security's first roster interval. |
| `post_exit_observations` | info | Observation after a `continues_trading` exit, inside the listing window. |
| `empty_roster_session` | blocking | A session with no roster members. |
| `observation_security_unmapped` | blocking | Observed ID absent from the master. |
| `missing_observations` | warning | Roster member without an observation on a session. |
| `unexpected_observations` | warning | Observation for a non-member that day that is neither pre-inclusion nor a post-exit row of a `continues_trading` security. |
| `observation_outside_calendar` | warning | Observation on a non-session date (ignored). |
| `observation_outside_listing_window` | warning | Observation before `listing_date` or after `delisting_date`. |
| `late_data` | blocking | `available_at` after the decision time implied for the date. Naive timestamps are read in the declared timezone. |
| `late_check_not_evaluable` | blocking | Rows with no later declared session, so the decision time cannot be derived. Extend the calendar. |
| `availability_invalid` | blocking | `available_at` blank, date-only or unparsable. |
| `availability_before_observation` | blocking | `available_at` is earlier than the observation's own date. |
| `retrieved_before_data` | blocking | `available_at`, or `period.end`, is after `source.retrieved_at`. |
| `invalid_prices_members` | blocking | Non-finite or non-numeric values, prices at or below zero, `high < low`, open or close outside `[low, high]`, negative volume, on a roster member. `details.by_reason` counts reasons. |
| `invalid_prices_non_members` | warning | Same, on a non-member. |
| `unresolved_terminal_outcome` | blocking | Delisting date in the period, or membership ending inside the period, without a resolved `terminal_outcome`. Only members whose roster overlaps the period are checked. |
| `terminal_outcome_contradiction` | blocking | `continues_trading` with a `delisting_date` inside the period. |
| `exit_without_post_exit_prices` | blocking | `continues_trading` exit with no observation after the membership end. |
| `observations_stop_without_delisting` | blocking | The last observation is more than `--stop-tolerance-sessions` sessions before the last member session, or before the delisting date when one is recorded. |
| `roster_static_no_turnover` | blocking | Over a period of at least `--min-turnover-period-days`, fewer exits and in-period delistings (the same security counts once; entries never count) than `max(1, ceil(members * period_years * --min-annual-turnover))`. Intervals of one security that touch on consecutive sessions are merged first, whatever the industry. A warning when `membership_kind` is `fixed_basket`. `--min-annual-turnover 0` disables the check and instead adds the warning and gate flag `survivorship_unchecked`. |
| `observations_stop_before_delisting` | blocking | A security with a `delisting_date` on or before `period.end` is missing bars up to that date. No tolerance applies; its last bar must be on `delisting_date`. |
| `tail_gap_within_tolerance` | warning | Bars of a security with no in-period delisting stop 1 to `--stop-tolerance-sessions` sessions before the period end. |
| `tail_gap_cluster` | blocking | More than `--max-tail-gap-securities` (default 2) securities share such a tail gap. |
| `no_delistings_over_long_period` | warning | No in-period delistings over a period of at least `--min-delisting-period-days`. |
| `delisting_returns_excluded` | warning | Delisting returns declared excluded. |
| `total_return_without_dividend_adjustment` | warning | `total_return` true without dividend-adjusted prices. |
| `symbol_shared_across_security_ids`, `industry_changes`, `observations_outside_period` | info | Informational. |

Status: `INSUFFICIENT_DATA` when any finding is blocking, `WARN` when only
warnings exist, otherwise `PASS`. Exit codes: 0 for PASS or WARN, 1 for
INSUFFICIENT_DATA, 2 for usage or input errors such as an unreadable manifest.
`run_check()` raises `PanelInputError` for unusable input and returns the report
otherwise; only the CLI maps errors to exit codes.

`availability_before_observation` is date-level: it catches an `available_at`
on a day before the observation's own date, not one earlier on the same day
than the bar could exist.

## Output report

`reports/research_panel_check_<universe>_<period_end>_<check_hash12>.json` and `.md`,
where `check_hash12` is the first 12 hex characters of `check_hash`.
Schema `research_panel_check`, version `1.0`.

```json
{
  "schema": "research_panel_check",
  "schema_version": "1.0",
  "generated_by": {"tool": "check_research_panel.py", "contract": "research_panel", "contract_version": "1.0"},
  "status": "INSUFFICIENT_DATA",
  "blocking_reasons": ["late_data: ... (count=3)"],
  "inputs": {
    "manifest": {"path": "<manifest file name as given>", "sha256": "..."},
    "files": {"observations_file": {"path": "observations.csv", "sha256": "...", "rows": 635}},
    "input_hash": "sha256 over the sorted file hashes, manifest included"
  },
  "checker_version": "1.2.0",
  "gate_flags": ["look_ahead_unchecked"],
  "check_hash": "sha256, see below",
  "declarations": {"...": "echo of the manifest"},
  "structural_checks": {
    "findings": [{"code": "late_data", "severity": "blocking", "message": "...", "count": 3, "examples": []}],
    "coverage_by_date": [{"date": "2026-01-05", "expected": 11, "observed": 11, "missing": 0, "unexpected": 0, "ratio": 1.0}],
    "checks_skipped": [],
    "summary": {"sessions_in_period": 60, "observation_rows_in_scope": 635, "late_check_not_evaluable_rows": 0}
  },
  "provider_verification": {"performed": false, "note": "...", "not_checked": ["..."]},
  "thresholds": {"min_coverage": 0.98, "max_examples": 20, "min_delisting_period_days": 730, "min_security_coverage": 0.95, "min_turnover_period_days": 365, "min_annual_turnover": 0.01, "max_missing_sessions_per_security": 2, "stop_tolerance_sessions": 2, "max_tail_gap_securities": 2}
}
```

In `coverage_by_date`, `observed` is the number of expected members that have an
observation, so `observed = expected - missing`; `unexpected` counts observed
non-members; `ratio = observed / expected`. The report has no wall-clock
timestamp, so identical inputs and thresholds give byte-identical output.
`--generated-at` echoes a caller-supplied value under `generated_by`.

Consumers should require `schema == "research_panel_check"`, a supported
`schema_version`, `status` in {`PASS`, `WARN`}, and the `check_hash` they expect. `input_hash`
covers the data only; `check_hash` also covers every threshold, so a relaxed
threshold changes it.

`gate_flags` is a sorted list naming each check that a self-declaration skipped
or downgraded: `look_ahead_unchecked` (availability attested, not measured) and
`survivorship_unchecked` (fixed basket). Discovery consumers (#1027 to #1030)
must reject a `PASS` or `WARN` report with any gate flag unless the user
explicitly opts in.

`check_hash` is the lowercase hex sha256 of the UTF-8 canonical JSON (keys
sorted, separators `,` and `:`, no spaces) of an object with exactly these
fields: `checker_version`, `gate_flags`, `input_hash`, `report_schema`,
`report_schema_version`, `thresholds`. Every threshold value is serialized as a
string, the Python `str()` of the parsed value: floats as the shortest
round-trip decimal with `.0` for whole numbers (`"0.98"`, `"1.0"`, `"0.0"`),
integers as plain digits (`"730"`). Strings keep the hash reproducible outside
Python, where `1.0` and `1` are not distinguished. `checker_version` is a constant in the
script and is bumped whenever check logic changes, so an old report never
matches a newer checker.

Consumer rule for observations: form the cross-section from roster membership
on the decision date. Rows after a `continues_trading` exit may be used only for
forward returns of positions formed while the security was a member. Rows
before inclusion or after a delisting must not be used.
New fields may be added to a version; existing fields and finding codes are not
renamed or repurposed within `1.0`.

## Synthetic example

`assets/research_panel_example/clean/` is a fictional 12-security, 60-session
panel that passes. It contains one delisting with a numeric terminal outcome,
one symbol label change, one symbol reused by a later security, and one
industry change. `assets/research_panel_example/broken/` is the same panel with
injected defects that exercise the roster, master, duplicate, coverage, late
data, price and terminal-outcome checks. Manifest-level and file-level failures
are covered by unit tests rather than the example, because they stop the
dependent checks.
