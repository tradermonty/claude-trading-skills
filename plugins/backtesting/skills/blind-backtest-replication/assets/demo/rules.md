# DEMO daily rule

Use USD 1,000 of cash, zero holdings and no external cash flows. Observe
close_price at 16:00 America/New_York. The first time the close exceeds
USD 99 while flat, select DEMO and submit a buy for two shares at the
next session open. Hold through the last mark. Charge no fees or slippage.

Use key DEMO and selection DEMO on each date. Record signal enter then
hold, order BUY-2 on the decision date and fill BUY-2@PRICE on the fill date
where PRICE is the opening price. Append the observed opening price
to BUY-2@. Use a dash for no order or fill. Report decimal portfolio weight
to eight places and portfolio NAV after marking shares at the closing price.
