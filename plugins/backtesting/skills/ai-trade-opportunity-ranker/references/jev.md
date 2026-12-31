# Optional Jev judgment

The offline path never needs an API key. Only explicit Jev mode constructs
a client. It reads `TYPESAFE_API_KEY` from the environment, uses it as a bearer
credential and sends HTTPS POST requests to `api.typesafe.ai/v1/systemone`.
The client pins `jev-1.16.0`, uses the default routing region, refuses redirects
and reads at most 128 KiB plus one overflow byte per response. Use the
[TypeSafe API reference](https://api.typesafe.ai/docs) and
[wire schema](https://api.typesafe.ai/openapi.json) when checking compatibility.
A provider request may incur charges.

## What leaves the device

The ranker sends one state per eligible symbol with a pair of independent
questions per eligible strategy. Retries resend that request. The payload contains
the model name, question IDs, **the full text of the selected instructions**,
fixed answer descriptions and the following numeric fields. Unavailable values
are null.

- Completed closes in `path` (oldest first), `last`, `close_5m`, `volume_1m`,
  session `high`, `low`, `return_pct`, `range_pct` and estimated `vwap`.
- `pivot_distance_pct`, `relative_return_pct` and `rvol`.
- `spread_bps`, `signed_volume`, `unknown_volume` and `trades_per_min`.

Ticker strings, raw IDs, account details, complete bars, source ranks, plan
objects and exclusion codes stay local. The question names include a digest
prefix bound to the symbol, snapshot, state, rubric fingerprint, complete
question set, template and model. A provider can still infer market information
from numeric values or repeated requests. Review your feed permissions and
remove private details from instructions before enabling external inference.
See [TypeSafe processing regions](https://help.typesafe.ai/articles/6650083203).

## How to interpret a response

The provider echoes question names as answer keys. An unexpected key, wrong
model or invalid usage invalidates the envelope. A missing question pair
marks that strategy partial. A malformed pair cannot contribute a rank.
The decoder checks answer types, confidence bounds, score legend, probability
keys and ranges, approximate normalization, expected score and winning choice.
The ranking layer remains responsible for eligibility and expiry.

- **Fit** is the expected level on a five-level rubric multiplied by 25.
  The levels run from contradicted (0) to strong fit (4).
- **Confidence** is the provider's confidence in that rating, on a 0–1 scale.
  Neither measure estimates trading returns or win probability.
- **Timing** is a separate choice among `now`, `wait`, `reject` and
  `abstain`. The last clears fit and confidence. Review timing refers to
  examining a chart. It cannot authorize an order.

## Budgets and simulation

The dispatcher reserves an estimated input count for each attempted request.
The estimate divides compact, sorted-key UTF-8 JSON bytes by four and rounds up.
It includes JSON overhead and can differ from the provider's tokenizer in either
direction. Use returned usage for actual counts when available. A local token
budget limits estimates and cannot guarantee a billing ceiling. Check
[TypeSafe pricing](https://typesafe.ai/pricing) before live use.

Fictional responses interpolate adjacent score levels, assign the chosen timing
all the probability mass, and use the input estimate with zero simulated output
tokens. They test the contract and ranking behavior. Only an authorized live trial
can establish provider latency, billed usage or judgment quality.
