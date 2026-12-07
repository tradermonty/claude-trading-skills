"""Recipe discovery must preserve notebook ordering, source links and untested status."""

import json
import subprocess
import sys
from pathlib import Path

import ideas
import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "ideas.py"


def cli(cwd, *args, expected=0):
    result = subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=cwd,
        capture_output=True,
        encoding="utf-8",
        timeout=15,
    )
    assert result.returncode == expected, result.stderr
    if expected:
        assert not result.stdout
        return result.stderr
    return result.stdout


def test_legacy_filters_and_status(tmp_path):
    assert cli(tmp_path, "check") == "OK カード116件（全案未検証）・出典140件\n"
    assert cli(tmp_path, "list", "--daily", "--chapter", "r", "--role", "選別") == (
        "1件（帳面の掲載順・全案未検証）\nID\t役割\t期間\tデータ\t名前\n"
        "R07\t選別\t1か月ごとに更新\t日足\t直近1年を除く長期出遅れ株\n"
    )
    result = cli(tmp_path, "list", "--etf-daily", "--keyword", "逆ボラ")
    assert [row.split()[0] for row in result.splitlines()[2:]] == ["V01", "V02", "V09", "V10"]
    assert "不明なID V99" in cli(tmp_path, "show", "v99", expected=1)
    assert "--chapter" in cli(tmp_path, "list", "--chapter", "h", expected=2)


def test_show_separates_translations_from_source_records(tmp_path):
    args = ["show", "t09", "B008", "T09"]
    original = json.loads(cli(tmp_path, *args))
    assert original["requested_ids"] == ["T09", "B008"]
    assert [c["id"] for c in original["cards"]] == ["T09"]
    assert [c["id"] for c in original["supporting_cards"]] == ["T03"]
    assert [s["id"] for s in original["sources"]] == ["B008", "B020", "B005", "B004"]
    assert original["links"] == [
        {"from": "T09", "field": "rule", "to": "T03"},
        {"from": "T09", "field": "comparator_and_rejection", "to": "T03"},
    ]
    translated = json.loads(cli(tmp_path, *args, "--lang", "en"))
    assert list(translated.pop("english_labels")) == ["T09", "T03"]
    assert translated == original


def test_english_labels_and_search(tmp_path):
    listing = cli(tmp_path, "list", "--lang", "en")
    assert listing.startswith("116 recipes (notebook order, all untested)\n")
    assert listing.isascii()
    results = cli(
        tmp_path, "list", "--lang", "en", "--role", "allocation", "--keyword", "Inverse VOLATILITY"
    )
    assert [row.split()[0] for row in results.splitlines()[2:]] == ["V01", "V09"]
    assert "V01\t" in cli(tmp_path, "list", "--lang", "en", "--keyword", "Ｂ１１７")


def test_missing_index_entry_is_rejected(tmp_path, monkeypatch):
    index = tmp_path / "index.md"
    index.write_text("| T01 | Name | 1 month |\n", encoding="utf-8")
    monkeypatch.setattr(ideas, "INDEX", index)
    cards, _ = ideas.load()
    with pytest.raises(ValueError, match="all recipe IDs"):
        ideas.english_labels(cards)
