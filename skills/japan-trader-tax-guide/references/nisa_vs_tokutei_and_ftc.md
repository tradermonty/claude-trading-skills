# New NISA vs 特定口座 and Foreign Tax Credit (外国税額控除)

*Educational reference only — not tax or legal advice. Verify current rates and
rules against National Tax Agency (国税庁) publications and your broker.*

## 1. Account Comparison for US Equities and ETFs

Assume an individual eligible for treaty relief, ordinary US-source portfolio
dividends and a Japanese intermediary. Confirm distribution type and actual
deductions on the payment statement. The account election for gains does
not switch off [dividend withholding](https://www.nta.go.jp/taxes/shiraberu/taxanswer/shotoku/1330.htm).
The figures illustrate withholding at payment. Final liability depends on
filing choices, offsets and credits.

| Feature | New NISA (成長投資枠) | 特定口座 (源泉徴収あり) | 特定口座 (源泉徴収なし) |
|---|---|---|---|
| Japan capital-gains tax (20.315%) | Exempt | Withheld automatically | Self-filed via 確定申告 |
| Japan dividend withholding on eligible distributions through a Japanese broker | Exempt for qualifying NISA receipts | Generally withheld | Generally withheld even when gains are not subject to broker withholding |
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
- **In 特定口座:** Japan generally withholds on the remaining 90% at 20.315% (15.315% national
  income tax + 5% resident tax). Combined withholding before rounding is `10% + 90% × 20.315% = 28.2835%`.
- **In New NISA:** Japan's 20.315% tax is exempt, leaving only the 10% US
  withholding. Because no Japanese tax is imposed on NISA dividends, there is
  no double taxation to relieve, so **外国税額控除 cannot be claimed** on NISA
  dividends.

## 3. Foreign Tax Credit (外国税額控除) Mechanics

- **Filing requirement:** Claiming 外国税額控除 requires filing an annual
  確定申告 (final tax return), even if using 特定口座 (源泉徴収あり).
- **Credit limit (控除限度額):** Use the definitions in
  [NTA No. 1240](https://www.nta.go.jp/taxes/shiraberu/taxanswer/shotoku/1240.htm).
  The national income tax limit uses the year's income tax multiplied by
  adjusted foreign income (調整国外所得金額) divided by total income (所得総額).
  Check the separate reconstruction and resident tax limits. Three-year
  carryovers of eligible excess tax or unused limits require supporting filings.
- **Practical caveat:** Taxpayers with low total taxable income or large
  deductions may have a small credit limit and recover only part of the 10% US
  withholding.
- **Side effects of filing 確定申告:** Declaring dividends or capital gains from
  a 源泉徴収あり特定口座 can increase 合計所得金額, potentially affecting
  spouse/dependent deductions (配偶者控除・扶養控除) or 国民健康保険 premiums
  for self-employed traders.

## 4. Account comparison checklist

- Compare turnover and the value of loss offsets with the annual NISA limit.
- Check NISA eligibility and how each distribution is classified.
- Compare the broker's actual deductions with a filing scenario using the
  applicable election, foreign tax credit limit and losses. There is no
  universal minimum effective rate implied by the withholding example.
