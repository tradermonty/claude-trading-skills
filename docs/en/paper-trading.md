---
layout: default
title: Paper Trading
parent: English
nav_order: 11
lang_peer: /ja/paper-trading/
permalink: /en/paper-trading/
---

# Practice one decision without risking money

Could you follow your plan even if the trade lost money? Use
[Trader Memory Core]({{ '/en/skills/trader-memory-core/' | relative_url }})
to keep a journal for a fictional ticker, **ZZPAP**. This exercise sends no orders,
uses no broker account or API key and gives no trading recommendation.

Complete the environment setup in [Offline Quick Start]({{ '/en/offline-quickstart/' | relative_url }})
and activate the virtual environment. From the repository root, run the three blocks in order
in the same Bash or Zsh session. They work offline after setup. Stop if any command fails.

## 1. Plan before looking at the result

On March 2 the rule is to simulate one share at 100 the next day only if ZZPAP
closes above 99. A failed breakout has a planned exit at 98. What would you do
if it closed at exactly 99?

The first block creates a fresh temporary directory and registers an idea.
The helper keeps every command in this practice journal, separate from your usual records.

```bash
paper_dir=$(mktemp -d "${TMPDIR:-/tmp}/paper-trading.XXXXXXXX")
paper_memory() {
  local action="$1"
  shift
  UV_NO_SYNC=1 UV_OFFLINE=1 CLAUDE_TRADING_SKILLS_REPO="$PWD" \
    python skills/trader-memory-core/scripts/trader_memory_cli.py \
    "$action" --state-dir "${paper_dir:?}/theses" "$@"
}
cat > "${paper_dir:?}/plan.json" <<'JSON'
{
  "ticker": "ZZPAP",
  "as_of": "2026-03-02",
  "thesis_type": "pivot_breakout",
  "thesis_statement": "Paper only. Simulate one share at 100 if the close exceeds 99. Exit at 98 if the breakout fails.",
  "stop_price": 98
}
JSON
receipt=$(paper_memory ingest --source manual --input "$paper_dir/plan.json")
paper_id=${receipt##* }
printf '%s\n' "$paper_dir" "$receipt"
```

Check for the directory and `Registered 1 thesis(es)`. The generated ID is saved
in `paper_id`. The idea is still at `IDEA`. A close of exactly 99 would mean
a pass. In that case leave it at `IDEA` and skip the simulated fills.

## 2. Record the fictional events

In this example ZZPAP closed at 100 on March 2. Assume a simulated entry at
100 on March 3 and a stop fill at 98 on March 4. Here `--actual-price` records
the assumed fill in the practice journal. The exercise ignores fees and slippage.

```bash
paper_memory store transition "$paper_id" ENTRY_READY \
  --reason "Paper close above 99" --event-date 2026-03-02
paper_memory store open-position "$paper_id" \
  --actual-price 100 --shares 1 --actual-date 2026-03-03 --event-date 2026-03-03
paper_memory store close "$paper_id" --exit-reason stop_hit \
  --actual-price 98 --actual-date 2026-03-04 --event-date 2026-03-04
```

The journal should now show `CLOSED`. Work out the result for one share and
decide whether you followed the rule before reading on.

## 3. Review the process

Did the close qualify? Did you keep the planned exit? Write one lesson in
`--text` or use the example, then read the report.

```bash
paper_memory store record-lessons "$paper_id" \
  --text "I kept the planned stop. Next time I will write the exit before recording the entry."
paper_memory review postmortem "$paper_id" --journal-dir "$paper_dir/journal"
cat "$paper_dir/journal/pm_$paper_id.md"
```

Look for `stop_hit`, a simulated loss of **2 dollars** and your note under
**Lessons Learned**. Both rules were followed. The dashes for MAE and MFE
mean no price history was supplied to measure the worst and best moves.

Repeat from step 1 for a fresh exercise. Temporary files may disappear.
To keep the lesson, save the report privately and keep it separate from
real performance records. Leave the journal YAML to the CLI.

## Next drill with a saved VCP screen

Try step 5 of the [Setup Fluency Trainer]({{ '/en/skills/stockbee-setup-fluency-trainer/' | relative_url }}).
Use a VCP screener report after the close and `capture` your enter, wait or pass decisions
that evening. After five later sessions, use `replay` to answer again without seeing
the result. Only then use `reveal` with local price and volume history. Compare rule
adherence and the subsequent price path separately. This drill needs its own inputs.
