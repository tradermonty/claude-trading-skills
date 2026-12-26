import json
from zipfile import ZipFile

import pytest

from scripts import build_openai_edition as edition


def test_review_archive(tmp_path):
    first, second = tmp_path / "first.zip", tmp_path / "second.zip"
    edition.build(first)
    edition.build(second)
    assert first.read_bytes() == second.read_bytes()
    with pytest.raises(FileExistsError):
        edition.build(first)
    with ZipFile(first) as archive:
        manifest = json.loads(archive.read(".codex-plugin/plugin.json"))
        assert manifest["interface"]["capabilities"] == ["Read"]
        assert {p.split("/")[1] for p in archive.namelist() if p.endswith("/SKILL.md")} == {
            "earnings-calendar",
            "economic-calendar",
            "position-sizer",
            "market-breadth-analyzer",
            "uptrend-analyzer",
            "us-stock-analysis",
            "market-news-analyst",
        }
        for name in edition.CALENDARS:
            text = archive.read(f"skills/{name}/SKILL.md")
            assert b"FMP connector" in text and b"do not run scripts" in text
            assert not any(p.startswith(f"skills/{name}/scripts/") for p in archive.namelist())
        for name in archive.namelist():
            assert b"FMP_API_KEY" not in archive.read(name)
            if name.endswith(".py"):
                compile(archive.read(name), name, "exec")
        for skill in ("position-sizer", "market-breadth-analyzer", "uptrend-analyzer"):
            assert f"skills/{skill}/scripts/{skill.replace('-', '_')}.py" in archive.namelist()


@pytest.mark.parametrize(
    "source", ["skills/../LICENSE.md", "skills/a/.env.txt", "skills/a/hooks/run.py"]
)
def test_invalid_source(tmp_path, monkeypatch, source):
    config = tmp_path / "config"
    import shutil

    shutil.copytree(edition.CONFIG, config)
    monkeypatch.setattr(edition, "CONFIG", config)
    (config / "sources.txt").write_text(source)
    with pytest.raises(ValueError):
        edition.build(tmp_path / "invalid.zip")
