# Composition rules

## Contents

1. Mechanisms and measurement
2. Typed compatibility
3. Good and weak combinations
4. Minimal design
5. Evidence and extensions

## 1. Mechanisms and measurement

An indicator definition is not empirical edge. A market property is not an
actionable forecast. A risk overlay can improve a tradeoff without creating a
directional signal. Test each module's incremental contribution.

Distinguish productive cashflows/risk compensation, market-relative redistribution,
liquidity provision, and derivative contract payoffs. Market-relative active gains
and shortfalls offset before costs under a common universe and capital weighting;
absolute losing counterparties are not required. Hedgers can lose on a derivative
yet benefit at the business/portfolio level. Price concessions can serve rational
needs for immediacy or constraints. A hypothetical participant is not causal proof.

State why the opportunity could persist and why competition or structural change
could destroy it. Separate risk compensation from skill after exposure controls.
Unpleasant risk does not necessarily earn compensation.

## 2. Typed compatibility

| Check | Required decision |
| --- | --- |
| ATR vs standard deviation | ATR is a price range; ATR/price remains a relative range, not return standard deviation. Do not insert it into inverse-vol sizing without an explicit validated model. |
| Standard deviation vs variance | Inverse volatility and inverse variance differ; state estimator and exponent. |
| Annualization | State sampling frequency, ddof/smoothing and observations per year. Estimation window is not annualization factor. Do not blindly infer 252 or 365. |
| Numeric scale | Distinguish 0.10, 10 percent and 10 volatility points. Convert explicitly. |
| RS vs RSI | Cross-sectional strength needs a historical ranking universe. RSI is a single-series oscillator. Price-relative ratios are another RS definition. |
| IV vs RV | Align underlying, horizon and time. VIX is option-implied SPX volatility, not QQQ realized volatility or an ETF price. |
| Return horizon | Normalize multi-day moves with matching-horizon risk. Square-root-of-time scaling is an assumption, not an identity. |
| Volume | Distinguish shares/contracts, dollar volume and turnover. Compare intraday volumes at equal elapsed session time; handle early closes and splits. |
| Price/dividends | Separate executable prices from adjusted/total-return signals; never count dividends twice. |
| Regimes | Use only online observable states. Full-sample smoothed HMM states or hindsight crisis labels cannot drive historical trades. |
| Relative strength | Relative winners can still fall. Cash exit needs a separate rule. |
| Compression | Low volatility does not imply an upward next move. Require a directional hypothesis/trigger. |
| Breadth | Freeze membership, eligibility and missing/delisted handling as known then; define denominator. |
| Calendar | Specify exchange, timezone, DST, holidays and early closes. |
| Exposure | Separate cash use, gross security weights and underlying exposure. Leveraged ETFs can exceed 100% underlying exposure without borrowing. |
| Portfolio risk | Include covariance, cash and financing. Independent inverse-vol weights alone do not target total portfolio volatility. |
| Stops | Planned stop risk is not maximum realized loss; include gaps, slippage and same-bar ambiguity. |
| Capacity | Printed volume is not executable liquidity at unchanged prices; model spreads, participation and partial fills. |
| Rebalancing | Model weight drift. Band/hysteresis rules are strategy components to test. |

Use valid for coherent explicit contracts, requires_resolution for dependencies,
and invalid for actual contradictions. Valid does not mean profitable.

## 3. Good and weak combinations

| Design | Interpretation |
| --- | --- |
| Long trend context + short reversal + capped size | Coherent horizons; test the interaction instead of assuming the context helps. |
| Earnings surprise + post-release execution | Coherent information hypothesis if historical consensus and release times exist. |
| Equity exposure + vol target + cash yield | Coherent allocation; assess both exposure reduction and timing with costs. |
| Value + financial resilience + patient exit | Coherent selection; quality can be overpriced and patience costly. |
| Compression + confirmed breakout | Coherent measurement/entry; compression alone is not bullish evidence. |
| RSI + MACD + MA as independent votes | Likely duplicate price information; require incremental evidence. |
| Dividend yield + distribution rate | May duplicate payout/price-decline exposure; evaluate sustainability and total return. |
| High VIX + automatically large reversal bet | Opportunity and risk can increase together; require separate size/tail controls. |
| ETF/gold allocation disguised as a VCP ticket | Semantically invalid even if a YAML parser accepts it. |

## 4. Minimal design

Preserve a simple baseline. Add one module at a time and remove each from the full
design to detect interactions. Default to three candidate narratives at most,
while recording every parameter/window/model choice as a trial.

Name each module's intended improvement: selection return, adverse excursion,
turnover, concentration, tail exposure or operational feasibility. Rank untested
ideas by mechanism clarity, data readiness and falsifiability with reasons, not
invented performance or a probability of success.

## 5. Evidence and extensions

- published_family_evidence: related literature, not proof of this exact rule.
- definition: formula or product documentation, no profitability evidence.
- research_hypothesis: plausible but unmeasured mechanism/implementation.
- design_principle: an engineering/evaluation recommendation.
- mixed_empirical_evidence: scope or methods differ across studies.

Keep literature, user observations, synthetic examples, backtests and live results
separate. Synthetic tickets are not independent evidence. Add a custom card when
needed with equivalent contracts and honest evidence labeling. Pin card IDs and
versions; a library update must not silently change old research specifications.
