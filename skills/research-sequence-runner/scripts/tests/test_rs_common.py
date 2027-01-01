"""Shared local file checks."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rs_common import parse, read, sibling, write


@pytest.mark.parametrize("bad", ['{"x":1,"x":2}', "[NaN]", "[1e500]", "1e-9999"])
def test_strict_data(bad):
    with pytest.raises(ValueError):
        parse(bad)


def test_local_io(tmp_path):
    path = tmp_path / "sub" / "test.json"
    write(path, {"a": 1.2})
    assert read(path) == {"a": 1.2}
    with pytest.raises(ValueError):
        read(tmp_path)
    with pytest.raises(ValueError):
        sibling("outside", "other")
