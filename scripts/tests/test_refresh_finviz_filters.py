"""Offline checks for the Finviz menu snapshot refresh."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import refresh_finviz_filters as refresh  # noqa: E402


def save_page(path, kind, rows, *, premium=False):
    page = {
        "url": "/screener/" + kind,
        "screenerType": kind,
        "settings": {"hasUserPremium": premium},
        "filters": {
            "tabOrder": {"all": ["sh_curvol", "ah_close"]},
            "filters": rows,
        },
    }
    path.write_text("<script>" + json.dumps(page) + "</script>", encoding="utf-8")


def test_refresh_and_drift(tmp_path, monkeypatch):
    output = tmp_path / "catalog.json"
    stocks, etf = tmp_path / "stock.html", tmp_path / "etf.html"
    rows = [
        {
            "key": "sh_curvol",
            "options": [{"value": ""}, {"value": "modal", "isEliteOnly": True}],
            "optionGroups": [{"options": [{"value": "o500"}]}],
        },
        {"key": "ah_close", "isEliteOnly": True, "options": [{"value": "o20"}]},
    ]
    save_page(stocks, "stocks", rows)
    save_page(etf, "etf", rows)
    monkeypatch.setattr(refresh, "OUTPUT", output)
    monkeypatch.setattr(sys, "argv", ["refresh", str(stocks), str(etf)])
    refresh.main()
    before = output.read_bytes()
    catalog = json.loads(before)
    assert catalog["common"] == {"sh_curvol": "o500", "ah_close": "o20"}
    assert catalog["elite"] == ["ah_close"]
    monkeypatch.setattr(sys, "argv", [*sys.argv, "--check"])
    refresh.main()
    rows[0]["options"].append({"value": "o1000"})
    save_page(stocks, "stocks", rows)
    with pytest.raises(SystemExit, match="changed"):
        refresh.main()
    assert output.read_bytes() == before


@pytest.mark.parametrize("kind,premium", [("stocks", True), ("etf", False), ("stocks", False)])
def test_reject_wrong_account_route_or_incomplete_menu(tmp_path, kind, premium):
    path = tmp_path / "bad.html"
    save_page(path, kind, [], premium=premium)
    with pytest.raises(ValueError):
        refresh.read_page(path, "stocks")
