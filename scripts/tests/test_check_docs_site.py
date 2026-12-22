"""Regression tests for the GitHub Pages source/build/link gate (Issue #337)."""

from __future__ import annotations

import importlib.util
import json
import socket
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = ROOT / "scripts" / "check_docs_site.py"
SPEC = importlib.util.spec_from_file_location("check_docs_site", MODULE_PATH)
assert SPEC and SPEC.loader
docs_check = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = docs_check
SPEC.loader.exec_module(docs_check)

CONFIG = docs_check.SiteConfig(
    origin="https://tradermonty.github.io",
    baseurl="/claude-trading-skills",
)


def _write_page(path: Path, permalink: str, peer: str, *, title: str = "Page") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "---\n"
        f"title: {title!r}\n"
        f"permalink: {permalink!r}\n"
        f"lang_peer: {peer!r}\n"
        "summary: >-\n"
        "  a multiline value that must not confuse frontmatter parsing\n"
        "---\n"
        "# Page\n",
        encoding="utf-8",
    )


def _write_html(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"<!doctype html><html><body>{body}</body></html>", encoding="utf-8")


def _allowlist(path: Path, entries: list[dict[str, str]] | None = None) -> None:
    path.write_text(json.dumps({"schema_version": 1, "entries": entries or []}), encoding="utf-8")


def _public_resolver(*_args, **_kwargs):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]


def _response(status: int, *, location: str | None = None):
    headers = {} if location is None else {"Location": location}
    return docs_check.LinkResponse(status=status, headers=headers)


class FakeRequester:
    def __init__(self, responses: list[docs_check.LinkResponse]) -> None:
        self.responses = list(responses)
        self.calls: list[tuple[str, str, str, dict]] = []

    def __call__(self, method: str, url: str, pinned_ip: str, **kwargs):
        self.calls.append((method, url, pinned_ip, kwargs))
        if not self.responses:
            raise AssertionError("unexpected request")
        return self.responses.pop(0)


def test_source_accepts_quoted_multiline_frontmatter_and_reciprocal_peers(tmp_path):
    docs = tmp_path / "docs"
    _write_page(docs / "en" / "page.md", "/en/page/", "/ja/page/", title="A: title")
    _write_page(docs / "ja" / "page.md", "/ja/page/", "/en/page/", title="日本語")
    (docs / "vendor" / "gem").mkdir(parents=True)
    (docs / "vendor" / "gem" / "invalid.md").write_text(
        "---\npermalink: [invalid\n---\n", encoding="utf-8"
    )
    assert docs_check.validate_source(docs) == []


def test_source_rejects_duplicate_permalink_and_nonreciprocal_peer(tmp_path):
    docs = tmp_path / "docs"
    _write_page(docs / "en" / "a.md", "/en/a/", "/ja/a/")
    _write_page(docs / "en" / "duplicate.md", "/en/a/", "/ja/a/")
    _write_page(docs / "ja" / "a.md", "/ja/a/", "/en/other/")
    errors = docs_check.validate_source(docs)
    assert any("duplicate permalink" in error for error in errors)
    assert any("not reciprocal" in error for error in errors)


@pytest.mark.parametrize(
    "implicit_name",
    ["index.md", "index.markdown", "index.mkdown", "index.mkdn", "index.mkd", "index.html"],
)
def test_source_rejects_explicit_implicit_output_collision(tmp_path, implicit_name):
    docs = tmp_path / "docs"
    _write_page(docs / "explicit.md", "/foo/", "/ja/foo/")
    implicit = docs / "foo" / implicit_name
    implicit.parent.mkdir(parents=True)
    implicit.write_text("---\ntitle: implicit\n---\n", encoding="utf-8")
    errors = docs_check.validate_source(docs)
    assert any("conflicting Jekyll output 'foo/index.html'" in error for error in errors)


def test_source_rejects_duplicate_permalink_across_arbitrary_page_extensions(tmp_path):
    docs = tmp_path / "docs"
    for name in ("page.md", "page.mkd", "page.xhtml", "page.xml"):
        _write_page(docs / name, "/same/", "/ja/same/")
    errors = docs_check.validate_source(docs)
    assert sum("duplicate permalink '/same/'" in error for error in errors) == 3


def test_source_rejects_same_language_and_self_language_peers(tmp_path):
    docs = tmp_path / "docs"
    _write_page(docs / "en" / "a.md", "/en/a/", "/en/b/")
    _write_page(docs / "en" / "b.md", "/en/b/", "/en/a/")
    errors = docs_check.validate_source(docs)
    assert sum("must connect one /en/ page and one /ja/ page" in error for error in errors) == 2


@pytest.mark.parametrize(
    "content, expected",
    [
        ("---\npermalink: [bad\n---\n", "invalid frontmatter YAML"),
        ("---\n- not\n- a mapping\n---\n", "frontmatter must be a mapping"),
        ("---\npermalink: /a/\npermalink: /b/\n---\n", "duplicate key"),
        ("---\npermalink: 123\n---\n", "permalink must be a string"),
        ("---\npermalink: /a/\n", "no closing delimiter"),
    ],
)
def test_source_rejects_malformed_or_typed_frontmatter(tmp_path, content, expected):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "bad.md").write_text(content, encoding="utf-8")
    assert any(expected in error for error in docs_check.validate_source(docs))


def test_internal_checks_pages_assets_srcset_css_and_anchors(tmp_path):
    site = tmp_path / "site"
    _write_html(
        site / "index.html",
        """
        <a href="/claude-trading-skills/en/page/#target">page</a>
        <a href="https://tradermonty.github.io/claude-trading-skills/en/page/#target">absolute</a>
        <link href="/claude-trading-skills/assets/site.css" rel="stylesheet">
        <img src="/claude-trading-skills/assets/image.png"
             srcset="/claude-trading-skills/assets/image.png 1x, /claude-trading-skills/assets/image@2x.png 2x">
        <script src="/claude-trading-skills/assets/app.js"></script>
        <source src="/claude-trading-skills/assets/movie.mp4">
        <video src="/claude-trading-skills/assets/movie.mp4"
               poster="/claude-trading-skills/assets/poster.png"></video>
        <audio src="/claude-trading-skills/assets/sound.mp3"></audio>
        <iframe src="/claude-trading-skills/en/page/"></iframe>
        <object data="/claude-trading-skills/assets/icon.svg"></object>
        """,
    )
    _write_html(site / "en" / "page" / "index.html", '<h2 id="target">Target</h2>')
    assets = site / "assets"
    assets.mkdir()
    for name in (
        "image.png",
        "image@2x.png",
        "app.js",
        "movie.mp4",
        "poster.png",
        "sound.mp3",
        "icon.svg",
        "background.png",
    ):
        (assets / name).write_bytes(b"x")
    (assets / "site.css").write_text(
        "body { background: url('./background.png'); }", encoding="utf-8"
    )
    assert docs_check.validate_internal(site, CONFIG) == []


def test_internal_reports_missing_target_anchor_asset_and_traversal(tmp_path):
    site = tmp_path / "site"
    _write_html(
        site / "index.html",
        """
        <a href="/claude-trading-skills/missing/">missing</a>
        <a href="/claude-trading-skills/page/#missing">anchor</a>
        <img src="/claude-trading-skills/assets/missing.png">
        <script src="/claude-trading-skills/%2e%2e/secret.js"></script>
        """,
    )
    _write_html(site / "page" / "index.html", '<h2 id="present">Present</h2>')
    errors = docs_check.validate_internal(site, CONFIG)
    assert len(errors) == 4
    assert any("anchor #missing" in error for error in errors)
    assert any("path traversal" in error for error in errors)


@pytest.mark.parametrize("tail", ["", "?download=1#heading"])
def test_internal_does_not_rewrite_missing_markdown_to_html(tmp_path, tail):
    site = tmp_path / "site"
    _write_html(site / "index.html", f'<a href="page.md{tail}">page</a>')
    _write_html(site / "page.html", '<h1 id="heading">Page</h1>')
    errors = docs_check.validate_internal(site, CONFIG)
    assert len(errors) == 1
    assert "target does not exist" in errors[0]
    # A real downloadable Markdown asset is still a valid target.
    (site / "page.md").write_text("# heading\n", encoding="utf-8")
    assert docs_check.validate_internal(site, CONFIG) == []


@pytest.mark.parametrize("kind", ["missing", "file", "empty", "css-only", "html-directory"])
def test_invalid_build_fails_before_external_side_effects(tmp_path, kind, capsys):
    site = tmp_path / "site"
    if kind == "file":
        site.write_text("not a directory", encoding="utf-8")
    elif kind != "missing":
        site.mkdir()
        if kind == "css-only":
            (site / "style.css").write_text("body {}", encoding="utf-8")
        elif kind == "html-directory":
            (site / "index.html").mkdir()
    cache, report = tmp_path / "cache.json", tmp_path / "report.json"
    for path in (cache, report):
        path.write_text("sentinel", encoding="utf-8")

    def unexpected_call(*args, **kwargs):
        pytest.fail("invalid site must not perform network operations")

    with pytest.raises(ValueError, match="built site"):
        docs_check.validate_internal(site, CONFIG)
    with pytest.raises(ValueError, match="built site"):
        docs_check.validate_external(
            site,
            CONFIG,
            allowlist_path=tmp_path / "missing-allowlist.json",
            cache_path=cache,
            report_path=report,
            cache_ttl_hours=24,
            retries=0,
            timeout=1,
            max_redirects=1,
            max_bytes=8,
            requester=unexpected_call,
            resolver=unexpected_call,
        )
    for command in ("internal", "external"):
        extra = ["--cache", str(cache), "--report", str(report)] if command == "external" else []
        assert (
            docs_check.main(
                [
                    command,
                    "--site-dir",
                    str(site),
                    "--config",
                    str(ROOT / "docs/_config.yml"),
                    *extra,
                ]
            )
            == 1
        )
        assert "built site" in capsys.readouterr().err
    assert cache.read_text(encoding="utf-8") == "sentinel"
    assert report.read_text(encoding="utf-8") == "sentinel"


def test_valid_site_without_external_links_passes_without_network(tmp_path):
    site = tmp_path / "site"
    _write_html(site / "nested" / "index.html", "<h1>Valid page</h1>")
    allowlist = tmp_path / "allowlist.json"
    _allowlist(allowlist)

    def unexpected_call(*args, **kwargs):
        pytest.fail("site without external links must not perform network operations")

    assert docs_check.validate_internal(site, CONFIG) == []
    assert (
        docs_check.validate_external(
            site,
            CONFIG,
            allowlist_path=allowlist,
            cache_path=tmp_path / "cache.json",
            report_path=tmp_path / "report.json",
            cache_ttl_hours=24,
            retries=0,
            timeout=1,
            max_redirects=1,
            max_bytes=8,
            requester=unexpected_call,
            resolver=unexpected_call,
        )
        == []
    )


def test_same_site_absolute_is_internal_and_excluded_from_external(tmp_path):
    site = tmp_path / "site"
    _write_html(
        site / "index.html",
        """
        <a href="https://tradermonty.github.io/claude-trading-skills/missing/">same</a>
        <a href="https://example.com/external#fragment">external</a>
        <a href="//cdn.example.com/asset">protocol relative</a>
        """,
    )
    errors = docs_check.validate_internal(site, CONFIG)
    assert len(errors) == 1
    assert "same" in errors[0]
    assert docs_check.collect_external_urls(site, CONFIG) == [
        "https://cdn.example.com/asset",
        "https://example.com/external",
    ]


def test_baseurl_rejects_root_relative_but_schedules_other_project_as_external(tmp_path):
    site = tmp_path / "site"
    _write_html(
        site / "index.html",
        """
        <a href="/en/page/">root-relative outside baseurl</a>
        <a href="https://tradermonty.github.io/en/page/">same-origin outside baseurl</a>
        """,
    )
    _write_html(site / "en" / "page" / "index.html", "<h1>Would otherwise pass</h1>")
    errors = docs_check.validate_internal(site, CONFIG)
    assert len(errors) == 1
    assert any("root-relative URL is outside configured baseurl" in error for error in errors)
    assert docs_check.collect_external_urls(site, CONFIG) == [
        "https://tradermonty.github.io/en/page/"
    ]


def test_validate_public_url_rejects_any_non_public_answer():
    def mixed_resolver(*_args, **_kwargs):
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443)),
        ]

    with pytest.raises(ValueError, match="non-public"):
        docs_check.validate_public_url("https://example.com", resolver=mixed_resolver)


def test_external_follows_only_safe_redirect_hops():
    requester = FakeRequester([_response(302, location="http://127.0.0.1/private")])

    def resolver(host, *_args, **_kwargs):
        address = "127.0.0.1" if host == "127.0.0.1" else "93.184.216.34"
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443))]

    result = docs_check.check_url(
        "https://example.com/start",
        requester=requester,
        resolver=resolver,
        timeout=1,
        retries=0,
        max_redirects=2,
        max_bytes=8,
        sleep=lambda _seconds: None,
    )
    assert result["outcome"] == "failed"
    assert "non-public" in result["error"]
    assert len(requester.calls) == 1


def test_external_redirect_limit_and_transient_retry():
    redirects = [_response(302, location="/again"), _response(302, location="/again")]
    limited = docs_check.check_url(
        "https://example.com/start",
        requester=FakeRequester(redirects),
        resolver=_public_resolver,
        timeout=1,
        retries=0,
        max_redirects=1,
        max_bytes=8,
        sleep=lambda _seconds: None,
    )
    assert limited["outcome"] == "failed"
    assert "redirect limit" in limited["error"]

    retry_requester = FakeRequester([_response(503), _response(204)])
    retried = docs_check.check_url(
        "https://example.com",
        requester=retry_requester,
        resolver=_public_resolver,
        timeout=1,
        retries=1,
        max_redirects=1,
        max_bytes=8,
        sleep=lambda _seconds: None,
    )
    assert retried == {
        "attempts": 2,
        "final_url": "https://example.com",
        "outcome": "passed",
        "status": 204,
    }


def test_head_falls_back_to_bounded_get():
    requester = FakeRequester([_response(405), _response(200)])
    result = docs_check.check_url(
        "https://example.com",
        requester=requester,
        resolver=_public_resolver,
        timeout=1,
        retries=0,
        max_redirects=1,
        max_bytes=4,
        sleep=lambda _seconds: None,
    )
    assert result["outcome"] == "passed"
    assert [call[0] for call in requester.calls] == ["HEAD", "GET"]
    assert requester.calls[1][3]["max_bytes"] == 4


def test_validated_address_is_pinned_into_transport_despite_rebinding():
    requester = FakeRequester([_response(200)])

    def validation_resolver(*_args, **_kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]

    result = docs_check.check_url(
        "https://rebind.example/path",
        requester=requester,
        resolver=validation_resolver,
        timeout=1,
        retries=0,
        max_redirects=1,
        max_bytes=8,
        sleep=lambda _seconds: None,
    )
    assert result["outcome"] == "passed"
    assert requester.calls[0][1:3] == (
        "https://rebind.example/path",
        "93.184.216.34",
    )


def test_pinned_https_socket_preserves_original_sni(monkeypatch):
    calls = {}
    raw_socket = object()
    wrapped_socket = object()

    def fake_create_connection(endpoint, timeout, source_address):
        calls["connect"] = (endpoint, timeout, source_address)
        return raw_socket

    class FakeContext:
        def wrap_socket(self, sock, *, server_hostname):
            calls["tls"] = (sock, server_hostname)
            return wrapped_socket

    connection = object.__new__(docs_check._PinnedHTTPSConnection)
    connection._pinned_ip = "93.184.216.34"
    connection.host = "rebind.example"
    connection.port = 443
    connection.timeout = 2
    connection.source_address = None
    connection._context = FakeContext()
    monkeypatch.setattr(docs_check.socket, "create_connection", fake_create_connection)
    connection.connect()

    assert calls["connect"] == (("93.184.216.34", 443), 2, None)
    assert calls["tls"] == (raw_socket, "rebind.example")
    assert connection.sock is wrapped_socket


def test_pinned_get_limits_response_read(monkeypatch):
    calls = {}

    class FakeBody:
        status = 200
        headers = {"Content-Type": "text/plain"}

        def read(self, size):
            calls["read"] = size
            return b"x" * size

    class FakeConnection:
        def __init__(self, host, pinned_ip, port, *, timeout):
            calls["init"] = (host, pinned_ip, port, timeout)

        def request(self, method, target, *, headers):
            calls["request"] = (method, target, headers)

        def getresponse(self):
            return FakeBody()

        def close(self):
            calls["closed"] = True

    monkeypatch.setattr(docs_check, "_PinnedHTTPConnection", FakeConnection)
    response = docs_check._request_pinned(
        "GET",
        "http://example.com/path?q=1#fragment",
        "93.184.216.34",
        timeout=3,
        max_bytes=4,
    )

    assert response.status == 200
    assert calls["init"] == ("example.com", "93.184.216.34", 80, 3)
    assert calls["request"][0:2] == ("GET", "/path?q=1")
    assert calls["request"][2]["Range"] == "bytes=0-3"
    assert calls["read"] == 4
    assert calls["closed"] is True


def test_allowlist_requires_complete_unexpired_entries(tmp_path):
    path = tmp_path / "allowlist.json"
    _allowlist(
        path,
        [
            {
                "url": "https://example.com",
                "reason": "temporary outage",
                "owner": "docs-maintainers",
                "issue": "https://github.com/tradermonty/claude-trading-skills/issues/337",
                "expires_on": "2026-01-01",
            }
        ],
    )
    allowed, errors = docs_check.load_allowlist(path, today=datetime(2026, 9, 23).date())
    assert allowed == {}
    assert any("expired" in error for error in errors)


def test_external_uses_fresh_success_cache_without_network(tmp_path):
    site = tmp_path / "site"
    _write_html(site / "index.html", '<a href="https://example.com/path">external</a>')
    allowlist = tmp_path / "allowlist.json"
    _allowlist(allowlist)
    cache = tmp_path / "cache.json"
    cache.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "entries": {
                    "https://example.com/path": {
                        "checked_at": "2026-09-23T11:00:00Z",
                        "final_url": "https://example.com/path",
                        "outcome": "passed",
                        "status": 200,
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    report = tmp_path / "report.json"
    requester = FakeRequester([])
    errors = docs_check.validate_external(
        site,
        CONFIG,
        allowlist_path=allowlist,
        cache_path=cache,
        report_path=report,
        cache_ttl_hours=24,
        retries=0,
        timeout=1,
        max_redirects=1,
        max_bytes=8,
        now=datetime(2026, 9, 23, 12, tzinfo=timezone.utc),
        requester=requester,
        resolver=_public_resolver,
        sleep=lambda _seconds: None,
    )
    assert errors == []
    assert requester.calls == []
    assert json.loads(report.read_text())["summary"]["cached"] == 1


def test_docs_workflow_is_pinned_and_covers_issue_contract():
    workflow_path = ROOT / ".github" / "workflows" / "docs-site.yml"
    workflow_text = workflow_path.read_text(encoding="utf-8")
    workflow = yaml.load(workflow_text, Loader=yaml.BaseLoader)

    assert "pull_request" in workflow["on"]
    assert "paths" not in workflow["on"]["pull_request"]
    assert "schedule" in workflow["on"]
    assert "workflow_dispatch" in workflow["on"]
    assert "--strict_front_matter" in workflow_text
    assert "working-directory: docs" in workflow_text
    assert "docs/Gemfile.lock" in workflow_text
    assert "check_docs_site.py source" in workflow_text
    assert "check_docs_site.py allowlist" in workflow_text
    assert "check_docs_site.py internal" in workflow_text
    assert "check_docs_site.py external" in workflow_text
    assert (
        "if: github.event_name == 'schedule' || github.event_name == 'workflow_dispatch'"
        in workflow_text
    )

    expected_actions = {
        "actions/checkout": "3d3c42e5aac5ba805825da76410c181273ba90b1",  # pragma: allowlist secret
        "actions/setup-python": "6d4fd22b20465ccc0f7354476588e8df7c9ca0e0",  # pragma: allowlist secret
        "astral-sh/setup-uv": "36300bab3f61b84e19f32b6bd26b7897f3c7e951",  # pragma: allowlist secret
        "ruby/setup-ruby": "d04e0ade5751d863a3a446549819cebffb0a6973",  # pragma: allowlist secret
        "actions/upload-artifact": "cf430e030ddbb5b0abf93d22962f4752f3646cd9",  # pragma: allowlist secret
        "actions/download-artifact": "9000827ccba6bdab643e8b6fd33ac0654aef8333",  # pragma: allowlist secret
        "actions/cache": "55cc8345863c7cc4c66a329aec7e433d2d1c52a9",  # pragma: allowlist secret
    }
    raw_uses = __import__("re").findall(r"uses:\s+([^\s#]+)", workflow_text)
    all_uses = []
    for raw_use in raw_uses:
        match = __import__("re").fullmatch(r"([^@\s]+)@([0-9a-f]{40})", raw_use)
        assert match is not None, f"action is not pinned to a full SHA: {raw_use}"
        all_uses.append(match.groups())
    observed: dict[str, set[str]] = {}
    for name, ref in all_uses:
        observed.setdefault(name, set()).add(ref)
    assert observed == {name: {sha} for name, sha in expected_actions.items()}

    config_text = (ROOT / "docs" / "_config.yml").read_text(encoding="utf-8")
    assert "just-the-docs/just-the-docs@2ed4c0af735e95af5c0dcf7a605b07d903005b4e" in config_text


def test_repository_external_allowlist_is_valid():
    path = ROOT / "config" / "docs-external-link-allowlist.json"
    assert docs_check.validate_allowlist(path, today=datetime(2026, 9, 23).date()) == []


FMP_DOCS = "https://site.financialmodelingprep.com/developer/docs"
SCOPED_NOW = datetime(2026, 11, 12, 12, tzinfo=timezone.utc)


def scoped_rule(**overrides):
    return {
        "url": FMP_DOCS,
        "statuses": [403],
        "reason": "Bot-blocked; health is unverifiable",
        "owner": "tradermonty",
        "issue": "https://github.com/tradermonty/claude-trading-skills/issues/660",
        "expires_on": "2026-12-31",
        **overrides,
    }


def scoped_run(
    tmp_path,
    responses,
    *,
    urls=None,
    entries=None,
    now=SCOPED_NOW,
    cached=False,
    resolver=_public_resolver,
):
    site = tmp_path / "site"
    _write_html(
        site / "index.html", "".join(f'<a href="{url}">docs</a>' for url in (urls or [FMP_DOCS]))
    )
    allowlist = tmp_path / "allowlist.json"
    _allowlist(allowlist, entries if entries is not None else [scoped_rule()])
    cache = tmp_path / "cache.json"
    if cached:
        cache.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "entries": {
                        FMP_DOCS: {
                            "outcome": "passed",
                            "status": 200,
                            "checked_at": now.isoformat(),
                            "final_url": FMP_DOCS,
                        }
                    },
                }
            )
        )
    requester = FakeRequester(responses)
    report = tmp_path / "report.json"
    errors = docs_check.validate_external(
        site,
        CONFIG,
        allowlist_path=allowlist,
        cache_path=cache,
        report_path=report,
        cache_ttl_hours=168,
        retries=0,
        timeout=1,
        max_redirects=3,
        max_bytes=8,
        now=now,
        requester=requester,
        resolver=resolver,
        sleep=lambda _: None,
    )
    return errors, json.loads(report.read_text()), json.loads(cache.read_text()), requester


def test_scoped_403_is_visible_unverifiable_not_passed_or_cached(tmp_path, capsys):
    errors, report, cache, requester = scoped_run(tmp_path, [_response(403), _response(403)])
    assert errors == []
    result = report["results"][FMP_DOCS]
    assert result["outcome"] == "unverifiable"
    assert (result["status"], result["final_url"], result["attempts"]) == (403, FMP_DOCS, 1)
    assert result["exception"]["owner"] == "tradermonty"
    assert result["exception"]["expires_on"] == "2026-12-31"
    assert report["summary"]["unverifiable"] == 1
    assert report["summary"]["passed"] == 0
    assert report["summary"]["allowlisted"] == 0
    assert cache["entries"] == {}
    assert [call[0] for call in requester.calls] == ["HEAD", "GET"]
    assert "unverifiable" in capsys.readouterr().out


@pytest.mark.parametrize("status", [404, 410, 429, 500, 503])
def test_scoped_rule_never_hides_other_http_failures(tmp_path, status):
    errors, report, cache, _ = scoped_run(tmp_path, [_response(status)])
    assert any(f"HTTP {status}" in error for error in errors)
    assert report["results"][FMP_DOCS]["outcome"] == "failed"
    assert report["results"][FMP_DOCS]["status"] == status
    assert cache["entries"] == {}


def test_head_403_then_get_404_is_not_exempt(tmp_path):
    errors, report, _, _ = scoped_run(tmp_path, [_response(403), _response(404)])
    assert errors
    assert report["results"][FMP_DOCS]["status"] == 404


def test_head_403_then_get_200_is_real_recovery(tmp_path):
    errors, report, cache, _ = scoped_run(tmp_path, [_response(403), _response(200)])
    assert errors == []
    assert report["results"][FMP_DOCS]["outcome"] == "passed"
    assert cache["entries"][FMP_DOCS]["status"] == 200


@pytest.mark.parametrize("status", [403, 404])
def test_scoped_links_bypass_and_evict_previous_success_cache(tmp_path, status):
    responses = [_response(403), _response(403)] if status == 403 else [_response(status)]
    errors, report, cache, requester = scoped_run(tmp_path, responses, cached=True)
    assert bool(errors) == (status != 403)
    assert requester.calls
    assert report["summary"]["cached"] == 0
    assert FMP_DOCS not in cache["entries"]


@pytest.mark.parametrize(
    "url",
    [
        FMP_DOCS + "/other",
        FMP_DOCS + "?x=1",
        FMP_DOCS.replace("https:", "http:"),
        "https://other.example/developer/docs",
    ],
)
def test_exact_url_scope_does_not_spread(tmp_path, url):
    errors, report, _, _ = scoped_run(tmp_path, [_response(403), _response(403)], urls=[url])
    assert errors
    assert report["results"][url]["outcome"] == "failed"


def test_scoped_exception_does_not_cover_redirected_403(tmp_path):
    errors, report, _, _ = scoped_run(
        tmp_path,
        [_response(302, location="https://other.example/docs"), _response(403), _response(403)],
    )
    assert errors
    assert report["results"][FMP_DOCS]["final_url"] == "https://other.example/docs"
    assert report["results"][FMP_DOCS]["outcome"] == "failed"


def test_scoped_rule_does_not_bypass_unsafe_redirect(tmp_path):
    def resolver(host, *_args, **_kwargs):
        address = "127.0.0.1" if host == "127.0.0.1" else "93.184.216.34"
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443))]

    errors, report, _, requester = scoped_run(
        tmp_path, [_response(302, location="http://127.0.0.1/private")], resolver=resolver
    )
    assert errors
    assert report["results"][FMP_DOCS]["outcome"] == "failed"
    assert len(requester.calls) == 1


def test_network_error_text_cannot_impersonate_status(tmp_path, monkeypatch):
    def failure(*args, **kwargs):
        raise OSError("HTTP 403")

    monkeypatch.setattr(FakeRequester, "__call__", failure)
    errors, report, _, _ = scoped_run(tmp_path, [])
    assert errors
    assert report["results"][FMP_DOCS]["outcome"] == "failed"
    assert "status" not in report["results"][FMP_DOCS]


@pytest.mark.parametrize("statuses", [None, 403, [], [True], [403, 403], ["403"], [200], [600]])
def test_invalid_status_policy_is_rejected(tmp_path, statuses):
    path = tmp_path / "allowlist.json"
    _allowlist(path, [scoped_rule(statuses=statuses)])
    rules, errors = docs_check.load_allowlist(path, today=SCOPED_NOW.date())
    assert errors
    assert not rules


def test_unknown_policy_field_is_not_silently_unconditional(tmp_path):
    entry = scoped_rule()
    entry["status"] = entry.pop("statuses")
    path = tmp_path / "allowlist.json"
    _allowlist(path, [entry])
    rules, errors = docs_check.load_allowlist(path, today=SCOPED_NOW.date())
    assert errors and not rules


def test_expiry_is_canonical_and_boundary_enforced(tmp_path):
    path = tmp_path / "allowlist.json"
    _allowlist(path, [scoped_rule(expires_on="20261231")])
    assert docs_check.validate_allowlist(path, today=SCOPED_NOW.date())
    _allowlist(path, [scoped_rule()])
    assert docs_check.validate_allowlist(path, today=datetime(2026, 12, 31).date()) == []
    assert docs_check.validate_allowlist(path, today=datetime(2027, 1, 1).date())
    errors, report, _, _ = scoped_run(
        tmp_path, [_response(403), _response(403)], now=datetime(2027, 1, 1, tzinfo=timezone.utc)
    )
    assert any("expired" in error for error in errors)
    assert report["results"][FMP_DOCS]["outcome"] == "failed"


def test_two_simulated_runs_probe_again_and_preserve_unverifiable(tmp_path):
    for _ in range(2):
        errors, report, cache, requester = scoped_run(tmp_path, [_response(403), _response(403)])
        assert errors == []
        assert report["summary"]["unverifiable"] == 1
        assert not cache["entries"]
        assert len(requester.calls) == 2


def test_legacy_unconditional_entry_remains_offline(tmp_path):
    entry = scoped_rule()
    del entry["statuses"]
    errors, report, _, requester = scoped_run(tmp_path, [], entries=[entry])
    assert errors == []
    assert report["results"][FMP_DOCS]["outcome"] == "allowlisted"
    assert requester.calls == []


CLAUDE_AI_URLS = (
    "https://claude.ai",
    "https://claude.ai/customize/plugins/id/"
    "e1541e8f-0710-4566-945e-448eb1ae5f72%40anthropic-plugin-directory",
)


@pytest.mark.parametrize("url", CLAUDE_AI_URLS)
def test_committed_claude_ai_exception_excuses_only_403(tmp_path, url):
    entries = json.loads((ROOT / "config/docs-external-link-allowlist.json").read_text())["entries"]
    entry = {e["url"]: e for e in entries}[url]
    errors, report, _, requester = scoped_run(
        tmp_path, [_response(403), _response(403)], urls=[url], entries=[entry]
    )
    assert [call[0] for call in requester.calls] == ["HEAD", "GET"]
    assert errors == []
    assert report["results"][url]["outcome"] == "unverifiable"
    assert report["summary"]["unverifiable"] == 1
    assert report["summary"]["allowlisted"] == 0
    errors, report, _, requester = scoped_run(
        tmp_path / "404", [_response(403), _response(404)], urls=[url], entries=[entry]
    )
    assert [call[0] for call in requester.calls] == ["HEAD", "GET"]
    assert any("HTTP 404" in error for error in errors)
    assert report["results"][url]["outcome"] == "failed"


def test_committed_fmp_exception_is_exact_scoped_and_expiring(tmp_path):
    entries = json.loads((ROOT / "config/docs-external-link-allowlist.json").read_text())["entries"]
    by_url = {entry["url"]: entry for entry in entries}
    # Pin the committed set so a new exception needs a deliberate test change.
    fmp_urls = {
        FMP_DOCS,
        FMP_DOCS + "/stable/historical-price-eod-full",
        "https://site.financialmodelingprep.com/faqs?code=chart",
    }
    claude_urls = set(CLAUDE_AI_URLS)
    assert set(by_url) == fmp_urls | claude_urls | {"https://uptrend-dashboard.streamlit.app"}
    for url in fmp_urls | claude_urls:
        entry = by_url[url]
        assert entry["statuses"] == [403]
        assert entry["owner"] == "tradermonty"
        assert entry["expires_on"] == "2027-06-30"
    fmp = by_url[FMP_DOCS]
    errors, report, _, _ = scoped_run(tmp_path, [_response(403), _response(403)], entries=[fmp])
    assert errors == []
    assert report["summary"]["unverifiable"] == 1


@pytest.mark.parametrize("statuses,exit_code", [([403, 403], 0), ([403, 404], 1), ([403, 200], 0)])
def test_scoped_cli_exit_and_report(tmp_path, monkeypatch, statuses, exit_code):
    scoped_run(tmp_path, [_response(200)])
    original = docs_check.validate_external

    def offline(*args, **kwargs):
        kwargs.update(
            now=SCOPED_NOW,
            requester=FakeRequester([_response(s) for s in statuses]),
            resolver=_public_resolver,
            sleep=lambda _: None,
        )
        return original(*args, **kwargs)

    monkeypatch.setattr(docs_check, "validate_external", offline)
    result = docs_check.main(
        [
            "external",
            "--site-dir",
            str(tmp_path / "site"),
            "--config",
            str(ROOT / "docs/_config.yml"),
            "--allowlist",
            str(tmp_path / "allowlist.json"),
            "--cache",
            str(tmp_path / "cache.json"),
            "--report",
            str(tmp_path / "report.json"),
            "--retries",
            "0",
        ]
    )
    assert result == exit_code


@pytest.mark.parametrize("language", ["en", "ja"])
def test_skill_pages_close_code_fences(language):
    pages = sorted((ROOT / "docs" / language / "skills").glob("*.md"))
    assert pages
    for page in pages:
        opening = None
        for number, line in enumerate(page.read_text(encoding="utf-8").splitlines(), 1):
            text = line.lstrip(" ")
            if len(line) - len(text) > 3:
                continue
            if opening is None:
                if text.startswith(("```", "~~~")):
                    fence = text[: len(text) - len(text.lstrip(text[0]))]
                    opening = number
            elif text.startswith(fence) and not text.rstrip().strip(fence[0]):
                opening = None
        assert opening is None, f"{page}:{opening}: unclosed code fence"
