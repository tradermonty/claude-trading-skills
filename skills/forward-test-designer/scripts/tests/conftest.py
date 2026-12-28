import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


@pytest.fixture
def demo():
    """The fictional design with fewer simulated tests. Keyword paths change single fields."""
    base = json.loads((ROOT / "assets/design.json").read_text(encoding="utf-8"))
    base["simulations"] = 1000

    def build(**changes):
        design = copy.deepcopy(base)
        for path, value in changes.items():
            *parents, last = path.split("__")
            place = design
            for key in parents:
                place = place[key]
            place[last] = value
        return design

    return build


@pytest.fixture
def simple(demo):
    """One look, independent trades, nothing missing: the case worked out by hand."""

    def build(**changes):
        easy = dict(
            test__looks=[1],
            sampling__cluster_size=1,
            sampling__correlation=None,
            sampling__complete_rate=1,
            sampling__max_weeks=1000,
        )
        return demo(**{**easy, **changes})

    return build
