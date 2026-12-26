---
layout: default
title: "Japan Trader Tax Guide"
grand_parent: English
parent: Skill Guides
nav_order: 39
lang_peer: /ja/skills/japan-trader-tax-guide/
permalink: /en/skills/japan-trader-tax-guide/
generated: true
---

# Japan Trader Tax Guide
{: .no_toc }

Educational workflow and reference guide for Japan-resident solo traders holding US stocks and ETFs. Covers New NISA vs tokutei-kouza (特定口座) account placement, 10% US dividend withholding and foreign tax credit (外国税額控除) interplay, and capital-gains / loss-carryforward basics for swing trades. Not tax or legal advice.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/japan-trader-tax-guide.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/japan-trader-tax-guide){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

Provide a structured, educational tax-planning workflow for Japan-resident solo
traders investing in or swing-trading US equities and ETFs. Focus on account
placement (New NISA vs 特定口座), the interaction between US 10% dividend
withholding and Japan's foreign tax credit (外国税額控除), and capital-gains
recordkeeping basics.

**Disclaimer:** This skill provides general educational and process guidance
only. It is **not** tax, legal, or financial advice, and does not replace a
licensed Japanese tax accountant (税理士) or National Tax Agency (国税庁)
guidance. Tax rules, treaty rates, and broker reporting procedures change;
verify all figures and filing requirements against current official guidance
before filing.

---

## 2. When to Use

Use this skill when a Japan-resident trader needs:
- Account placement comparison between New NISA (成長投資枠) and 特定口座
  (源泉徴収あり / 源泉徴収なし) for US dividend or growth stocks.
- A checklist for how 10% US dividend withholding interacts with Japan's
  20.315% tax and 外国税額控除 (foreign tax credit).
- Capital-gains, loss-offsetting (損益通算), and 3-year loss carryforward
  (繰越控除) workflow basics for US swing trades.
- Coordination with `kanchi-dividend-us-tax-accounting` when reviewing the US
  side of dividend classification alongside Japan-side reporting.

---

## 3. Prerequisites

- Educational Japan tax workflow guidance; no API key required
- Python 3.9+ recommended

---

## 4. Quick Start

### Step 1 — Gather Portfolio and Account Context

Collect the user's stated context (no brokerage credentials or account numbers):
- Residency status (Japan tax resident, filing status: 源泉徴収あり特定口座
  only vs 確定申告).
- Holding style: US dividend income, long-term growth, or active swing trading.
- Target accounts under consideration: New NISA (成長投資枠), 特定口座
  (源泉徴収あり / なし), or 一般口座.
- Approximate dividend yield vs expected capital-gain profile.

---

## 5. Workflow

### Step 1 — Gather Portfolio and Account Context

Collect the user's stated context (no brokerage credentials or account numbers):
- Residency status (Japan tax resident, filing status: 源泉徴収あり特定口座
  only vs 確定申告).
- Holding style: US dividend income, long-term growth, or active swing trading.
- Target accounts under consideration: New NISA (成長投資枠), 特定口座
  (源泉徴収あり / なし), or 一般口座.
- Approximate dividend yield vs expected capital-gain profile.

### Step 2 — Evaluate Account Placement (NISA vs 特定口座)

Read `references/nisa_vs_tokutei_and_ftc.md`. The examples assume ordinary
US portfolio dividends eligible for the treaty rate through a Japanese broker.
Verify the distribution type and distinguish withholding from final tax:
- **US dividend holdings in NISA:** Japan's 20.315% tax is exempt, but the 10%
  US withholding tax (with valid W-8BEN) still applies and **cannot** be
  recovered via 外国税額控除.
- **US dividend holdings in 特定口座:** Subject to 10% US withholding plus
  20.315% Japanese withholding on the net amount, with partial or full recovery of the 10%
  US tax possible via 外国税額控除 (up to the taxpayer's credit limit) when
  filing 確定申告.
- **Capital-gain-focused US growth/swing positions:** NISA exempts Japan's
  20.315% capital-gains tax, but NISA losses **cannot** be offset (損益通算)
  against 特定口座 gains or carried forward (繰越控除). Active swing trading
  with frequent turnover and stop-outs generally fits 特定口座 rather than
  consuming annual NISA allowance.

### Step 3 — Check Withholding and Foreign Tax Credit (外国税額控除)

Apply the checklist in `references/nisa_vs_tokutei_and_ftc.md`:
- Confirm W-8BEN status with the broker (10% treaty rate for US stocks/ETFs vs
  30% default statutory rate).
- Note that 外国税額控除 requires filing 確定申告 and is bounded by the
  foreign-source income ratio of total income tax (控除限度額).
- Flag interactions with ふるさと納税, 配当控除 (not applicable to foreign
  stocks), and 国民健康保険 / 扶養控除 when electing to file 確定申告.

### Step 4 — Review Swing-Trade Capital-Gains and Recordkeeping Basics

Read `references/swing_trade_capital_gains_jp.md` and summarize:
- Separate taxation rate (申告分離課税: 20.315% = 15.315% national + 5%
  resident tax).
- [SBI's specified-account annual report](https://faq.sbisec.co.jp/answer/5ed9ebde50df500012206ba6/)
  (特定口座年間取引報告書) groups trades by settlement date (受渡日).
  A December trade settling in January falls in the next year's report.
- Determine FX inputs separately. For foreign cash equities settled in
  foreign currency in a 特定口座, [SBI Securities](https://search.sbisec.co.jp/v2/popwin/attention/trading/stock_gai_24.html)
  uses its domestic execution date (国内約定日) TTS for purchases and TTB
  for sales. Check the broker's rules for other accounts and settlement methods.
- Example before fees — USD 1,000 × ¥150/USD (domestic execution TTB) =
  ¥150,000. Using ¥152/USD at settlement would give ¥152,000, overstating
  proceeds by ¥2,000. Reconcile trade confirmations with the annual report.
- **Broker handling:** A withholding broker can automatically net current-year
  losses against eligible dividends received in the same specified account
  (源泉徴収あり・配当金受入あり). Cross-broker offsets require filing.
- **On a return:** Under [NTA No. 1474](https://www.nta.go.jp/taxes/shiraberu/taxanswer/shotoku/1474.htm),
  only eligible listed-share dividends declared under separate taxation
  (申告分離課税) qualify for same-year offsets (損益通算) or deductions of losses
  carried forward for up to three years (繰越控除).
- **Example:** Assume ¥50,000 in eligible dividends, no gains, no automatic
  offset and a ¥30,000 eligible loss (current or carried forward). Under
  申告分離課税 the loss reduces dividend income to ¥20,000. Under comprehensive
  taxation (総合課税) the full ¥50,000 remains.
- File continuously from the loss year to carry losses forward.

### Step 5 — Cross-Link US-Side Dividend Accounting

When the user holds US dividend stocks, REITs, BDCs, or ADRs and needs US-side
distribution classification or holding-period checks, cross-reference
`kanchi-dividend-us-tax-accounting` to align US distribution assumptions with
Japan-side account placement.

### Step 6 — Generate the Tax-Planning Checklist Memo

Save a structured Markdown memo to `reports/japan_trader_tax_guide_<date>.md`
containing:
- Explicit educational / not-tax-advice disclaimer.
- Account placement trade-off table tailored to the user's holdings.
- 外国税額控除 and 確定申告 decision checklist.
- Open questions to confirm with a broker or licensed 税理士.

---

## 6. Resources

**References:**

- `skills/japan-trader-tax-guide/references/nisa_vs_tokutei_and_ftc.md`
- `skills/japan-trader-tax-guide/references/swing_trade_capital_gains_jp.md`
