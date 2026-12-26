# Capital Gains, FX Conversion, and Loss Carryforward for Swing Traders (Japan)

*Educational reference only — not tax or legal advice. Confirm broker-specific
calculation methods and current National Tax Agency (国税庁) rules before filing.*

## 1. Separate Taxation (申告分離課税)

- Realized capital gains on listed US stocks and ETFs are taxed separately from
  salary/business income at **20.315%** (15% national income tax + 0.315%
  reconstruction surtax + 5% resident tax).
- [SBI's specified-account annual report](https://faq.sbisec.co.jp/answer/5ed9ebde50df500012206ba6/)
  (特定口座年間取引報告書) groups trades by settlement date (受渡日).
  A December trade settling in January falls in the next year's report.

## 2. JPY Conversion and FX Gains/Losses

- Determine FX inputs separately. For foreign cash equities settled in
  foreign currency in a 特定口座, [SBI Securities](https://search.sbisec.co.jp/v2/popwin/attention/trading/stock_gai_24.html)
  uses its domestic execution date (国内約定日) TTS for purchases and TTB
  for sales. Check the broker's rules for other accounts and settlement methods.
- Example before fees — USD 1,000 × ¥150/USD (domestic execution TTB) =
  ¥150,000. Using ¥152/USD at settlement would give ¥152,000, overstating
  proceeds by ¥2,000. Reconcile trade confirmations with the annual report.
- Because both entry and exit are converted to JPY, a USD-flat trade can still
  produce a JPY taxable gain or loss due to USD/JPY movement.
- In a **特定口座**, the Japanese broker tracks JPY-converted average cost
  (総平均法に準ずる方法) and prints the annual 年間取引報告書 automatically.
- Holding USD cash in a foreign-currency account and converting it back to JPY
  separately can generate **FX gain/loss (為替差損益)**, which is generally
  classified as miscellaneous income (雑所得, comprehensive taxation) rather
  than capital gains on securities.

## 3. Loss Offsetting (損益通算) and 3-Year Carryforward (繰越控除)

- Net eligible listed-share losses against listed-share gains in the same
  year. Unused losses may offset eligible gains in the next three years.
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
- **Filing continuity requirement:** To preserve 繰越控除, you must file
  確定申告 for the loss year **and every subsequent year** until the carryforward
  is exhausted, even in years with no trades.
- **NISA exclusion:** Losses realized inside NISA accounts are treated as zero
  for tax purposes and cannot be used for 損益通算 or 繰越控除.

## 4. Recordkeeping Checklist for Solo Swing Traders

- Collect the 特定口座年間取引報告書 for each specified account.
- For self-calculated trades, record execution and settlement dates, price,
  fees, and the applicable FX date, rate and source for each fill.
- Check the broker's domestic settlement calendar for late-December trades.

## 年分と円換算の基準日

[SBI証券の特定口座年間取引報告書](https://faq.sbisec.co.jp/answer/5ed9ebde50df500012206ba6/)では受渡日で年分を判定します。12月に約定し、翌年1月に受け渡す売却は翌年分です。

[SBI証券の特定口座で外国株式を現物・外貨決済で取引する場合](https://search.sbisec.co.jp/v2/popwin/attention/trading/stock_gai_24.html)、買付には国内約定日の同社適用TTS、売却には国内約定日の同社適用TTBを使います。例えば売却額が1,000米ドル、国内約定日のTTBが1ドル150円なら、手数料控除前の譲渡収入は15万円です。受渡日の152円で計算すると15万2,000円となり、2,000円過大です。取引報告書と年間取引報告書を照合し、他社や円貨決済では適用方法を個別に確認してください。

## 配当との損益通算と繰越控除

[国税庁 No.1474](https://www.nta.go.jp/taxes/shiraberu/taxanswer/shotoku/1474.htm)によると、確定申告で上場株式等の譲渡損失を上場株式等の配当所得から差し引けるのは、その配当について申告分離課税を選んだ場合です。当年の損益通算にも、翌年以後3年間の繰越控除にも同じ条件が適用されます。

譲渡益も口座内の自動通算もなく、対象の配当所得が5万円、当年または繰越分の対象損失が3万円とします。申告分離課税なら差引後は2万円です。総合課税なら損失を差し引けず、5万円のままです。

源泉徴収あり・配当金受入ありの特定口座では、同じ口座で受け入れた対象配当と当年の損失を証券会社が自動通算できます。証券会社をまたぐ通算には確定申告が必要です。繰越控除には損失発生年から取引のない年も含めて連続して申告が必要です。NISAの損失は通算・繰越とも対象外です。
