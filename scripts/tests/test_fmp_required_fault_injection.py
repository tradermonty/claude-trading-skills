"""Cross-skill FMP fault-injection and redaction tests (issue #507, AC2)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
PROBE = Path(__file__).resolve().with_name("fmp_fault_probe.py")
INDEX = ROOT / "skills-index.yaml"
FAKE_KEY = "FAKEKEYFMP507"
MODES = ("429", "timeout", "empty")

MANIFEST = {
    "canslim-screener": {
        "script": "screen_canslim.py",
        "args": ["--universe", "AAPL", "--top", "1", "--output-dir", "{reports}"],
        "expected": {"429": 1, "timeout": 1, "empty": 1},
    },
    "cot-contrarian-detector": {
        "script": "screen_cot_crowding.py",
        "args": [
            "--symbols",
            "ES",
            "--lookback-weeks",
            "104",
            "--output-dir",
            "{reports}",
        ],
        "expected": {"429": 1, "timeout": 1, "empty": 1},
    },
    "dividend-growth-pullback-screener": {
        "script": "screen_dividend_growth_rsi.py",
        "args": [],
        "expected": {"429": 1, "timeout": 1, "empty": 1},
    },
    "downtrend-duration-analyzer": {
        "script": "analyze_downtrends.py",
        "args": ["--max-stocks", "1", "--output-dir", "{reports}"],
        "expected": {"429": 1, "timeout": 1, "empty": 1},
    },
    "earnings-calendar": {
        "script": "fetch_earnings_fmp.py",
        "args": ["2026-01-05", "2026-01-09"],
        "expected": {"429": 1, "timeout": 1, "empty": 0},
    },
    "earnings-trade-analyzer": {
        "script": "analyze_earnings_trades.py",
        "args": ["--as-of", "2026-01-05", "--output-dir", "{reports}"],
        "expected": {"429": 1, "timeout": 1, "empty": 1},
    },
    "economic-calendar-fetcher": {
        "script": "get_economic_calendar.py",
        "args": [
            "--from",
            "2026-01-05",
            "--to",
            "2026-01-09",
            "--output",
            "{tmp}/calendar.json",
        ],
        "expected": {"429": 1, "timeout": 1, "empty": 1},
    },
    "ftd-detector": {
        "script": "ftd_detector.py",
        "args": ["--output-dir", "{reports}"],
        "expected": {"429": 1, "timeout": 1, "empty": 1},
    },
    "ibd-distribution-day-monitor": {
        "script": "ibd_monitor.py",
        "args": ["--symbols", "QQQ", "--as-of", "2026-01-05", "--output-dir", "{reports}"],
        "expected": {"429": 1, "timeout": 1, "empty": 1},
    },
    "institutional-flow-tracker": {
        "script": "track_institutional_flow.py",
        "args": ["--output-dir", "{reports}"],
        "expected": {"429": 1, "timeout": 1, "empty": 1},
    },
    "market-top-detector": {
        "script": "market_top_detector.py",
        "args": ["--output-dir", "{reports}"],
        "expected": {"429": 1, "timeout": 1, "empty": 1},
    },
    "news-reaction-failure-analyzer": {
        "script": "analyze_news_reaction.py",
        "args": [
            "--symbol",
            "NQ",
            "--price-symbol",
            "NQUSD",
            "--direction",
            "CROWDED_SHORT",
            "--events-json",
            "{tmp}/events.json",
            "--as-of",
            "2026-07-10",
            "--output-dir",
            "{reports}",
        ],
        "expected": {"429": 0, "timeout": 0, "empty": 0},
    },
    "pair-trade-screener": {
        "script": "find_pairs.py",
        "args": ["--symbols", "AAPL,MSFT", "--output", "{tmp}/pairs.json"],
        "expected": {"429": 1, "timeout": 1, "empty": 1},
    },
    "parabolic-short-trade-planner": {
        "script": "screen_parabolic.py",
        "args": [
            "--universe",
            "finviz-csv",
            "--universe-csv",
            "{tmp}/universe.csv",
            "--output-dir",
            "{reports}",
        ],
        "expected": {"429": 1, "timeout": 1, "empty": 1},
    },
    "pead-screener": {
        "script": "screen_pead.py",
        "args": ["--output-dir", "{reports}"],
        "expected": {"429": 1, "timeout": 1, "empty": 0},
    },
    "value-dividend-screener": {
        "script": "screen_dividend_stocks.py",
        "args": ["--output", "{tmp}/dividend.json"],
        "expected": {"429": 1, "timeout": 1, "empty": 1},
    },
    "vcp-screener": {
        "script": "screen_vcp.py",
        "args": ["--universe-us", "--output-dir", "{reports}"],
        "expected": {"429": 1, "timeout": 1, "empty": 1},
    },
    "stockbee-20pct-study": {
        "script": "run_20pct_study.py",
        "args": [
            "scan",
            "--fmp-universe",
            "--max-symbols",
            "2",
            "--output-dir",
            "{reports}",
        ],
        "expected": {"429": 1, "timeout": 1, "empty": 1},
    },
    "stockbee-exhaustion-hammer-screener": {
        "script": "screen_exhaustion_hammer.py",
        "args": ["--fmp-universe", "--output-dir", "{reports}"],
        "expected": {"429": 1, "timeout": 1, "empty": 1},
    },
    "stockbee-momentum-burst-screener": {
        "script": "screen_momentum_burst.py",
        "args": ["--fmp-universe", "--output-dir", "{reports}"],
        "expected": {"429": 1, "timeout": 1, "empty": 1},
    },
}


def _fmp_required_skills() -> set[str]:
    index = yaml.safe_load(INDEX.read_text(encoding="utf-8"))
    return {
        skill["id"]
        for skill in index["skills"]
        if any(
            item.get("id") == "fmp" and item.get("requirement") == "required"
            for item in skill.get("integrations", [])
        )
    }


def _prepare_workspace(skill: str, tmp: Path) -> Path:
    reports = tmp / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    (tmp / "events.json").write_text(
        json.dumps(
            {
                "events": [
                    {
                        "event_id": f"e{day}",
                        "event": "headline",
                        "event_time": f"2026-07-0{day}T10:00:00-04:00",
                        "source_url": "https://example.com/a",
                        "source_tier": "wire",
                        "expected_impact": "BEARISH",
                    }
                    for day in (1, 2, 6, 7)
                ]
            }
        ),
        encoding="utf-8",
    )
    (tmp / "universe.csv").write_text("AAPL,Apple\n", encoding="utf-8")
    script_dir = ROOT / "skills" / skill / "scripts"
    if skill == "dividend-growth-pullback-screener":
        copied = tmp / "skills" / skill
        shutil.copytree(
            ROOT / "skills" / skill,
            copied,
            ignore=shutil.ignore_patterns("tests", "__pycache__", "*.pyc"),
        )
        script_dir = copied / "scripts"
    return script_dir / MANIFEST[skill]["script"]


def _assert_no_secret(secret: str, stdout: str, stderr: str, root: Path) -> None:
    assert secret not in stdout, "API key leaked to stdout"
    assert secret not in stderr, "API key leaked to stderr"
    needle = secret.encode("utf-8")
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        assert needle not in path.read_bytes(), f"API key leaked to report file {path}"


def _probe_env(home: Path) -> dict[str, str]:
    home.mkdir(exist_ok=True)
    env = {
        key: value
        for key, value in os.environ.items()
        if key.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "LANG"}
    }
    env.update(
        {
            "HOME": str(home),
            "USERPROFILE": str(home),
            "APPDATA": str(home),
            "LOCALAPPDATA": str(home),
            "TEMP": str(home),
            "TMP": str(home),
            "TMPDIR": str(home),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUTF8": "1",
            "PYTHONIOENCODING": "utf-8",
        }
    )
    return env


def _run_probe(
    skill: str,
    mode: str,
    tmp: Path,
    *,
    extra_env: dict[str, str] | None = None,
):
    target = _prepare_workspace(skill, tmp)
    args = [
        token.format(
            tmp=str(tmp),
            reports=str(tmp / "reports"),
        )
        for token in MANIFEST[skill]["args"]
    ]
    args_file = tmp / "args.json"
    log_file = tmp / "requests.json"
    args_file.write_text(json.dumps(args), encoding="utf-8")
    env = _probe_env(tmp / "home")
    env["FMP_API_KEY"] = FAKE_KEY
    if extra_env:
        env.update(extra_env)
    result = subprocess.run(
        [sys.executable, str(PROBE), str(target), mode, str(args_file), str(log_file)],
        cwd=tmp,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    assert log_file.exists(), result.stderr
    log = json.loads(log_file.read_text(encoding="utf-8"))
    return result, log


def test_manifest_covers_every_fmp_required_skill() -> None:
    assert set(MANIFEST) == _fmp_required_skills()
    for skill, entry in MANIFEST.items():
        assert set(entry["expected"]) == set(MODES), skill
        assert (ROOT / "skills" / skill / "scripts" / entry["script"]).is_file(), skill


@pytest.mark.parametrize("skill", sorted(MANIFEST))
@pytest.mark.parametrize("mode", MODES)
def test_fmp_required_skill_fault_injection(skill: str, mode: str, tmp_path: Path) -> None:
    result, log = _run_probe(skill, mode, tmp_path)
    assert result.returncode == MANIFEST[skill]["expected"][mode], result.stderr
    _assert_no_secret(FAKE_KEY, result.stdout, result.stderr, tmp_path)
    assert log["code"] == result.returncode
    assert log["unhandled"] is None
    assert "UNHANDLED" not in result.stderr
    assert log["network_attempts"] == []
    urls = [entry["url"] for entry in log["requests"]]
    assert urls, f"{skill} did not issue any intercepted request"
    hosts = {urlsplit(url).hostname for url in urls}
    assert hosts == {"financialmodelingprep.com"}, (skill, hosts)
    lowered = result.stderr.lower()
    assert "modulenotfounderror" not in lowered
    assert "usage:" not in lowered


@pytest.mark.parametrize(
    "body,needle",
    [
        ('print(os.environ["FMP_API_KEY"])', "stdout"),
        ('print(os.environ["FMP_API_KEY"], file=sys.stderr)', "stderr"),
        (
            'from pathlib import Path; Path("leak.txt").write_text(os.environ["FMP_API_KEY"])',
            "report file",
        ),
    ],
)
def test_secret_scanner_detects_leaky_fixture(tmp_path: Path, body: str, needle: str) -> None:
    leaky = tmp_path / "leaky.py"
    leaky.write_text(
        "import os\nimport sys\n" + body + "\n",
        encoding="utf-8",
    )
    args_file = tmp_path / "args.json"
    log_file = tmp_path / "requests.json"
    args_file.write_text("[]", encoding="utf-8")
    env = _probe_env(tmp_path / "home")
    env["FMP_API_KEY"] = "SECRET123"  # pragma: allowlist secret
    result = subprocess.run(
        [sys.executable, str(PROBE), str(leaky), "empty", str(args_file), str(log_file)],
        cwd=tmp_path,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    with pytest.raises(AssertionError, match=needle):
        _assert_no_secret(
            "SECRET123", result.stdout, result.stderr, tmp_path
        )  # pragma: allowlist secret
