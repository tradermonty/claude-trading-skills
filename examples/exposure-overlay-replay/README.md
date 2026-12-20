# Reproduce the exposure overlay study

From the [repository](https://github.com/tradermonty/claude-trading-skills) root,
use an FMP subscription with historical index access and set `FMP_API_KEY`
in your environment. The first command makes 18 requests and writes only
hash-verified CSVs to the ignored `examples/exposure-overlay-replay/inputs/`
directory. Keep these files local. The second command runs offline.

```sh
python3 scripts/fetch_exposure_overlay_inputs.py
python3 scripts/exposure_overlay_replay.py --check
```

Vendor revisions may prevent exact reproduction. If verification fails,
use a locally retained copy matching the manifest hashes. CI uses synthetic
bars and checks the published tables separately.
