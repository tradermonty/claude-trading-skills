"""Print an invented daily snapshot with only the funding batch missing."""

import json

if __name__ == "__main__":
    series = {"BTC": [45000 + day for day in range(365)]}
    for symbol in ("ETH", "SOL", "LTC", "DOGE", "XRP"):
        series[symbol] = [100 + day for day in range(200)]
    snapshot = {
        "as_of": "2026-07-01T00:00:00Z",
        "series": series,
        "dominance_series": [50.0] * 31,
        "funding": {},
    }
    print(json.dumps(snapshot))
