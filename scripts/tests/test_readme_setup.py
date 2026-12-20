"""Keep both README setup sections linked to matching guides and catalog headings."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SITE = "https://tradermonty.github.io/claude-trading-skills"


@pytest.mark.parametrize(
    "lang, filename, title, local, guide, matrix",
    [
        (
            "en",
            "README.md",
            "Which Setup Fits You",
            ("use-with-claude-web-app", "no-api-key-starter-path", "detailed-skill-catalog"),
            (
                "claude-web-app-tradermonty-research-plugin-try-it-in-the-browser",
                "claude-code-plugin-recommended",
            ),
            "api-requirements-matrix",
        ),
        (
            "ja",
            "README.ja.md",
            "環境ごとの始め方",
            ("claudeウェブアプリで使う場合", "api-キー不要の入口", "詳細スキル一覧"),
            (
                "claude-web-app-で試す-tradermonty-research-プラグイン",
                "claude-code-のプラグインとして入れるおすすめ",
            ),
            "api要件マトリクス",
        ),
    ],
    ids=["en", "ja"],
)
def test_readme_setup_links(lang, filename, title, local, guide, matrix):
    readme = (ROOT / filename).read_text(encoding="utf-8")
    chooser = readme.split(f"## {title}\n", 1)[1].split("\n## ", 1)[0]
    links = set(re.findall(r"\]\(([^)]+)\)", chooser))
    docs = f"docs/{lang}"
    for path, anchors in (
        ("", local),
        (f"{docs}/getting-started.md", guide),
        (f"{docs}/skill-catalog.md", (matrix,)),
    ):
        markdown = (ROOT / (path or filename)).read_text(encoding="utf-8")
        # Only plain-text headings are linked here.
        headings = re.findall(r"^#{2,3} (.+)$", markdown, re.MULTILINE)
        ids = {re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-") for h in headings}
        for anchor in anchors:
            assert f"{path}#{anchor}" in links
            assert anchor in ids, path or filename

    for path in ("directory/edition.json", f"{docs}/offline-quickstart.md"):
        assert path in links and (ROOT / path).is_file()
    for slug, source in (("skill-catalog", "skill-catalog.md"), ("skills", "skills/index.md")):
        permalink = f"/{lang}/{slug}/"
        assert SITE + permalink in links
        assert f"permalink: {permalink}" in (ROOT / docs / source).read_text(encoding="utf-8")
