"""Local synthetic observations. The CLI ships with no runtime dependencies."""

import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


@pytest.fixture
def sample(tmp_path):
    def build(capital=1000, fee=5):
        dates = [
            "2019-01-31",
            "2019-02-28",
            "2019-03-31",
            "2019-04-30",
            "2019-05-31",
            "2019-06-30",
            "2019-07-31",
            "2019-08-31",
            "2019-09-30",
            "2019-10-31",
            "2019-11-30",
            "2019-12-31",
            "2020-01-31",
            "2020-02-29",
            "2020-03-31",
        ]
        csv = tmp_path / "flat.csv"
        csv.write_bytes(("date,nav\n" + "".join(f"{d},1000\n" for d in dates)).encode())
        spec = {
            "path": csv.name,
            "sha256": hashlib.sha256(csv.read_bytes()).hexdigest(),
            "anchor": dates[0],
            "value_column": "nav",
            "flow_adjusted": True,
        }
        manifest = {
            "schema": "start_date_risk/1.0",
            "as_of": dates[-1],
            "capital": capital,
            "currency": "USD",
            "calendar": dates,
            "starts": [dates[0], dates[1], dates[-2]],
            "horizons_months": [3, 6, 12],
            "fixed_fee": {"amount": fee, "dates": dates, "included": False},
            "scenarios": [{"id": "flat", "mode": "existing_history", "series": spec}],
        }
        path = tmp_path / "manifest.json"
        path.write_text(json.dumps(manifest))
        return path, manifest

    return build
