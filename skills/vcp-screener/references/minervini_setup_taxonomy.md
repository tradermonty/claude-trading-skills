# Minervini Setup Taxonomy (for the setup-candidate tier)

## VCP is a characteristic, not one pattern

Mark Minervini describes volatility contraction as a trait that appears inside many
constructive bases (cup with handle, double bottom, cup-completion cheat, power play,
inverse head and shoulders), not as a separate pattern. A screener that only accepts a
strict VCP therefore misses many bases he actually bought. In his published 2021 US
Investing Championship entries, only 4 of 21 were described as VCPs; 8 were cups with
handles and 4 were double bottoms.

The flat base (4-7 weeks, 10-15% correction) is the one named base described as having
no real volatility contraction.

## Definitions used

Thresholds come from secondary sources (book reviews and chapter notes of *Trade Like a
Stock Market Wizard* and *Think & Trade Like a Champion*) and Minervini's public posts.
Treat them as working values, not exact book rules.

| Setup | Prior advance | Base | Pivot / entry |
|---|---|---|---|
| VCP | Stage 2 uptrend (Trend Template) | Usually 2-4 contractions, each about half the previous; base 3-60 weeks; volume dries up in the final contraction | High of the final contraction, on expanding volume |
| Cup with handle | 25-100%+ | 3-45 weeks (most 7-25), correction 15-35% (up to ~50%); handle in the upper third | Handle high |
| Cheat / low cheat (3C) | As for the cup | A tight pause (5-10% range) in the middle third (cheat) or lower third (low cheat) of the cup | Pause high |
| Double bottom (W) | Uptrend | Second low ideally undercuts the first; needs a right-side pause or pivot | Middle peak or right-side pause |
| IPO / primary base | Recent listing | First base after the IPO, 3-5+ weeks, correction no more than 25-35% | Emerging to an all-time high, or a low cheat inside the base |

## How the setup-candidate tier applies them

`calculators/setup_candidate_calculator.py` (reads at most the newest 260 bars, the window the screener fetches):

- **VCP variant:** ATR(14) x 1.5 ZigZag swings over 250 bars; pullbacks shorter than 5
  bars merge into the contraction; later highs only need to stay at or below the first
  high (+1%); the unconfirmed final pullback counts; T1 >= 10%, the final contraction must
  be the shallowest and <= 0.70 x T1, pattern >= 15 bars; rejected if price undercut the
  last low or already closed above the pivot.
- **Cup with handle / cheat:** cup 15-250 bars, 12-50% deep, >= 25% advance into the left
  lip over the prior 120 bars, right-side high within 5% of the lip; a 3-30 bar pause
  (counting the pause high itself, so at least two bars after it) that has not broken out
  and stays above the cup low. Upper third = handle (<= 15% deep, low
  above the cup midpoint); lower or middle third = cheat / low cheat (<= 10% range).
- **Short base after a power move:** the base high is the highest high of the newest 21
  bars and was set 8-21 bars ago (about 2-4 weeks, today included); the advance into it
  from the lowest low of the 40 bars before the high bar is >= 20%; the drawdown from the
  base high is <= 20%; mean volume in the newer half
  of the base is no higher than in the older half; the close is above the 50-day MA. The
  pivot is the base high. Tried only when the VCP variant and the cup are not at a pivot.
  On 132 Minervini entries (2010-2026) it surfaced 21 that the other two types missed
  (TGTX 2026-11-24 among them) and appeared on the day before an entry about 2x as often as
  on a random uptrend day of the same stocks, about as strong as the other types. It
  adds roughly 30% more candidates.
- **Candidate:** any setup is found and the close is within -8% to +3% of its pivot.
- **Recent listings:** the screener evaluates stocks with 30-199 bars through a young-stock
  rule (close within 25% of the high since listing) instead of the 200-day Trend Template.
- A separate double-bottom pivot (the middle peak) was tested and not added: on the 2021
  entries it found nothing the cheat logic missed. Only the short base uses volume.

## Known gaps

On the 2021 entries the tier misses small or irregular bases that fall outside these
definitions: a cup shorter than 3 weeks (partly covered by the short base since VCP19d), a right side far above the left lip, a 2-bar
handle, a base right after a spike-and-crash, and a listing with no base yet. The tier
produces many more names than the strict VCP (roughly 45 a day on a broad US universe in
2016-2021), so it needs ranking before use.
