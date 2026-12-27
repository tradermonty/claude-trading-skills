# External workflow pilot (#302)

Status: proposed. No recruitment or results yet. After a release and privacy
review, announce on Discussions when available. Invite 10–20 external
participants. Record the release, setup instructions and cohort dates once.
Use the same fictional inputs and trade-memory-loop workflow throughout.
No real accounts, performance targets, order placement or passive telemetry.

## Invitation and consent

Can you set up the release, complete one fictional trade-memory-loop review
and check back after 30 days? Participation is voluntary. Keep all trades,
journals, prompts and screenshots local. The organizer receives only your
summary counts via a private channel and publishes pooled findings. Decline
or withdraw privately before aggregation. The organizer deletes contact
information and individual summaries after the review, within 45 days of setup.
Agree to these terms before sending any counts.

## Run and follow-up

1. Start a timer at first setup. Stop at first successful setup or abandonment.
   Use the documented recovery path or doctor after errors. Count failed
   steps and those subsequently recovered.
2. Run the workflow through its final review. Record the first stage where
   you stopped if incomplete. Count missing inputs as friction.
3. For 30 days keep local totals of eligible and recorded journal entries,
   required and completed pre-trade checks, risk-limit breaches and overrides,
   and rule changes attributable to reviews. Answer whether you used a workflow
   again during days 24–30. Report zeros for observed absence only.
4. Keep one row per consenting participant. Record the initial results through
   `recovered` after the first session and update that row at day 30. Keep
   contacts separate and remove withdrawals before aggregation.

## Private collection form

Copy this header into a private UTF-8 CSV outside the checkout. Use
whole numbers for observed metrics except drop_stage. No identifiers, notes, amounts or dates.

```csv
consent,setup_minutes,completed,drop_stage,errors,recovered,retained_day30,journal_due,journal_done,checks_due,checks_done,breaches,overrides,rule_changes
```

Use 1 for yes and 0 for no on consent, completed and retained_day30.
Round minutes to whole minutes. Use none for completion or setup, input,
run or review for abandonment. Never collect details from nonparticipants.
If someone does not respond at day 30, keep their initial results and leave
all eight fields from `retained_day30` through `rule_changes` empty. Preserve
the commas. A partial follow-up or a truncated row fails validation. For
example, this fictional participant completed setup and the workflow but did
not answer the follow-up.

```csv
1,15,1,none,2,1,,,,,,,,
```

Run locally with `python scripts/pilot_summary.py PRIVATE.csv`. The tool
cannot check uniqueness. It requires ten consenting workflow completions
regardless of follow-up. Completion and drop-off use all initial responses,
setup median uses completers, and recovery pools initial errors.

The report separates `day30_respondents` and `day30_nonresponses`. Retention
uses only day-30 respondents. With nine returning users, one respondent who
did not return and one nonresponse, retention is 9/10 (90%). Journal, checklist
and override rates pool the respondents’ counts. A zero denominator gives a
null rate. With no follow-up responses, all day-30 totals and rates are null.
Review small respondent groups before publishing any aggregate.

## Dashboard draft

Publish only after manual review. Combine or omit rare stages and totals
that could identify individuals, including counts derivable by subtraction.
Do not post the raw CSV or unreviewed JSON.

- Release, dates, invited, opted in, nonresponses, respondents, completions
- Median setup minutes, completion, recovery and day-30 retention rates
- Journal and checklist adherence, breaches, overrides and rule changes
- Limitations, missing observations and follow-up date

| Drop-off stage | Reproduction with fictional inputs | Onboarding issue | Fix and retest |
|---|---|---|---|
| Pending | Pending | Pending | Pending |

For each observed drop-off, reproduce it privately, file a sanitized issue
with expected and actual steps and link the fix from the dashboard.
