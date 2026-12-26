# New NISA vs 特定口座 and Foreign Tax Credit (外国税額控除)

*Educational reference only — not tax or legal advice. Verify current rates and
rules against National Tax Agency (国税庁) publications and your broker.*

## 1. Account Comparison for US Equities and ETFs

| Feature | New NISA (成長投資枠) | 特定口座 (源泉徴収あり) | 特定口座 (源泉徴収なし) |
|---|---|---|---|
| Japan capital-gains tax (20.315%) | Exempt | Withheld automatically | Self-filed via 確定申告 |
| Japan dividend tax (20.315%) | Exempt | Withheld automatically | Self-filed via 確定申告 |
| US dividend withholding (with W-8BEN) | 10% (not recoverable) | 10% (eligible for 外国税額控除) | 10% (eligible for 外国税額控除) |
| Loss offsetting (損益通算) | **Not allowed** | Automatic within account for gains and eligible dividends received (配当金受入あり). Cross-broker via 確定申告 | Via 確定申告 |
| 3-year loss carryforward (繰越控除) | **Not allowed** | Via 確定申告 | Via 確定申告 |
| Annual contribution limit | 2.4M JPY (成長投資枠) | Unlimited | Unlimited |

For both same-year offsets and three-year carryforward on a return, only
eligible listed-share dividends declared under 申告分離課税 qualify. Dividends
under 総合課税 are excluded. Carryforward requires continuous annual filing
from the loss year. See [NTA No. 1474](https://www.nta.go.jp/taxes/shiraberu/taxanswer/shotoku/1474.htm).

## 2. US Dividend Withholding and Double Taxation

- Under the US-Japan Income Tax Treaty, dividends paid by US corporations and
  US-domiciled ETFs to Japan tax residents are generally subject to **10% US
  withholding** when a valid **W-8BEN** is on file with the broker (30% without
  a valid treaty claim).
- **In 特定口座:** Japan taxes the remaining 90% at 20.315% (15.315% national
  income tax + 5% resident tax). Combined effective tax before foreign tax
  credit is `10% + 90% × 20.315% = 28.2835%`.
- **In New NISA:** Japan's 20.315% tax is exempt, leaving only the 10% US
  withholding. Because no Japanese tax is imposed on NISA dividends, there is
  no double taxation to relieve, so **外国税額控除 cannot be claimed** on NISA
  dividends.

## 3. Foreign Tax Credit (外国税額控除) Mechanics

- **Filing requirement:** Claiming 外国税額控除 requires filing an annual
  確定申告 (final tax return), even if using 特定口座 (源泉徴収あり).
- **Credit limit (控除限度額):** The national income tax credit is capped at:
  `Total Japanese income tax × (Foreign-source income / Total taxable income)`.
  Unused credit can spill into resident tax (up to 30% of the national limit)
  or be carried forward for up to 3 years.
- **Practical caveat:** Taxpayers with low total taxable income or large
  deductions may have a small credit limit and recover only part of the 10% US
  withholding.
- **Side effects of filing 確定申告:** Declaring dividends or capital gains from
  a 源泉徴収あり特定口座 can increase 合計所得金額, potentially affecting
  spouse/dependent deductions (配偶者控除・扶養控除) or 国民健康保険 premiums
  for self-employed traders.

## 4. Placement Heuristics

- **High-turnover swing trades:** Prefer 特定口座 so stop-out losses can offset
  winners (損益通算) and carry forward (繰越控除), and to avoid consuming
  annual NISA allowance on short holding periods.
- **Long-term US growth / low-dividend compounders:** Strong candidates for New
  NISA (成長投資枠), where the 20.315% capital-gains exemption dominates and
  the unrecoverable 10% dividend withholding is small.
- **US high-dividend stocks/ETFs:** Compare `10%` (NISA, no filing) against
  `~20.315%–28.2835%` (特定口座, depending on 外国税額控除 recovery and filing
  side effects). Even without 外国税額控除, NISA's 10% effective rate is lower
  than 特定口座's 20.315% minimum, though NISA sacrifices loss offsetting.
