"""Offline coverage, locale parity and drift checks for the FMP access tables."""

import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import generate_fmp_access as guide


def test_repository_tables_and_catalog_links_are_current():
    assert guide.generate(ROOT, check=True)


@pytest.fixture
def sample(tmp_path):
    # Exercise the production rows against a smaller index without a provider client.
    requirements, data = guide.load_data(ROOT)
    ids = (
        "ftd-detector",
        "ibd-distribution-day-monitor",
        "economic-calendar-fetcher",
        "cot-contrarian-detector",
    )
    index = [
        {
            "id": sid,
            "display_name": sid,
            "integrations": [{"id": "fmp", "requirement": requirements[sid]}],
        }
        for sid in ids
    ]
    index.append({"id": "other", "display_name": "Other"})
    (tmp_path / "skills-index.yaml").write_text(yaml.safe_dump({"skills": index}))
    (tmp_path / "config").mkdir()
    (tmp_path / "config/fmp-access.yaml").write_text(yaml.safe_dump({s: data[s] for s in ids}))
    for spec in guide.LOCALES:
        catalog = tmp_path / spec.path
        catalog.parent.mkdir(parents=True)
        catalog.write_text(
            spec.api_heading
            + "\n"
            + f"[link]({{{{ '/{spec.locale}/fmp-access/' | relative_url }}}})"
        )
        catalog.with_name("fmp-access.md").write_text(f"intro\n{guide.START}\n{guide.END}\n")
    return tmp_path


def test_mode_evidence_and_idempotence(sample):
    assert guide.generate(sample, check=False)
    for spec in guide.LOCALES:
        page = (sample / spec.path).with_name("fmp-access.md").read_text()
        assert page.startswith("intro\n")
        rows = [r for r in page.splitlines() if r.startswith("| [")]
        assert len(rows) == 5
        snapshot = next(r for r in rows if "--input-dir" in r)
        assert guide.ACCESS[spec.locale]["local"] in snapshot and snapshot.endswith("— |")
        pair = next(r for r in rows if "[ibd-distribution" in r)
        assert all(word in pair for word in ("SPY", "QQQ", "402", "403"))
        assert "402" in next(r for r in rows if "[economic-calendar" in r)
        unknown = "Unverified" if spec.locale == "en" else "未確認"
        assert unknown in next(r for r in rows if "[cot-contrarian" in r)
    assert guide.generate(sample, check=True)
    page = sample / "docs/ja/fmp-access.md"
    stale = page.read_text().replace("SPY", "SPX")
    page.write_text(stale)
    assert not guide.generate(sample, check=True)
    assert page.read_text() == stale


def test_missing_and_unexpected_ids(sample):
    config = sample / "config/fmp-access.yaml"
    config.write_text(config.read_text().replace("ftd-detector:", "other:"))
    with pytest.raises(ValueError, match="FMP skill IDs differ"):
        guide.load_data(sample)


def test_duplicate_yaml_keys(sample):
    config = sample / "config/fmp-access.yaml"
    config.write_text(config.read_text() + "ftd-detector: []\n")
    with pytest.raises(yaml.YAMLError, match="duplicate key"):
        guide.load_data(sample)


@pytest.mark.parametrize(
    "change",
    [
        {"access": "free"},
        {"ja": ""},
        {"en": "a | b"},
        {"ja": "--different"},
        {"evidence": {"en": "missing translation"}},
    ],
)
def test_invalid_rows(change):
    row = {"mode": "live", "access": "key", "en": "live", "ja": "取得"}
    with pytest.raises(ValueError):
        guide.validate_modes("sample", [{**row, **change}])
    with pytest.raises(ValueError, match="duplicate"):
        guide.validate_modes("sample", [row, row])
