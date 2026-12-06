# vcp-intraday-entry example

`confirmed.json` is a **synthetic** snapshot built for testing. It contains no vendor market data and is not a market signal.

```bash
python3 skills/vcp-intraday-entry/scripts/check_vcp_intraday_entry.py --input examples/vcp-intraday-entry/confirmed.json
```

Expected result: `status` is `CONFIRMED`, `rvol` is `1.5` and `order_submitted` is `false`. The file is deliberately kept outside the packaged skill.
