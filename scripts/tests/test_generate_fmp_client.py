"""Tests for the fmp_client generator (Issue #115)."""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from scripts.provider_contracts import _APIKEY_RE

GENERATED_SKILLS = {
    "news-reaction-failure-analyzer",
    "options-strategy-advisor",
    "theme-detector",
    "trader-memory-core",
    "downtrend-duration-analyzer",
    "signal-postmortem",
    "technical-analyst",
    "pair-trade-screener",
    "value-dividend-screener",
    "dividend-growth-pullback-screener",
    "kanchi-dividend-sop",
    "pead-screener",
    "earnings-trade-analyzer",
    "ibd-distribution-day-monitor",
    "vcp-screener",
    "parabolic-short-trade-planner",
    "ftd-detector",
    "canslim-screener",
    "macro-regime-detector",
    "market-top-detector",
    "us-undervalued-growth-screener",
    # Issue #495 Batch A: calendars / simple GETs share the family-B core
    # without the per-run API-call budget (their scripts never capped calls).
    "earnings-calendar",
    "economic-calendar-fetcher",
    "institutional-flow-tracker",
    "cot-contrarian-detector",
    # Issue #495 Batch C: stockbee family (stable-only primitives).
    "stockbee-20pct-study",
    "stockbee-episodic-pivot-analyzer",
    "stockbee-exhaustion-hammer-screener",
    "stockbee-momentum-burst-screener",
    "stockbee-setup-fluency-trainer",
}
STOCKBEE_SKILLS = {
    "stockbee-20pct-study",
    "stockbee-episodic-pivot-analyzer",
    "stockbee-exhaustion-hammer-screener",
    "stockbee-momentum-burst-screener",
    "stockbee-setup-fluency-trainer",
}
NO_COMPAT_SKILLS = {
    "news-reaction-failure-analyzer",
    "options-strategy-advisor",
    "theme-detector",
    "trader-memory-core",
    "downtrend-duration-analyzer",
    "signal-postmortem",
    "technical-analyst",
    "pair-trade-screener",
    "value-dividend-screener",
    "dividend-growth-pullback-screener",
    "kanchi-dividend-sop",
    "ftd-detector",
    "canslim-screener",
    "macro-regime-detector",
    "market-top-detector",
    "us-undervalued-growth-screener",
    # Batch A rows target /stable endpoints 1:1, so no v3→stable rewrite.
    "economic-calendar-fetcher",
    "institutional-flow-tracker",
    "cot-contrarian-detector",
    # Batch C rows target /stable endpoints 1:1.
    *STOCKBEE_SKILLS,
}
NO_BUDGET_FAMILY_B = {
    "news-reaction-failure-analyzer",
    "options-strategy-advisor",
    "theme-detector",
    "trader-memory-core",
    "downtrend-duration-analyzer",
    "signal-postmortem",
    "technical-analyst",
    "pair-trade-screener",
    "value-dividend-screener",
    "dividend-growth-pullback-screener",
    "kanchi-dividend-sop",
    "earnings-calendar",
    "economic-calendar-fetcher",
    "institutional-flow-tracker",
    "cot-contrarian-detector",
}


@pytest.fixture(scope="module")
def gen():
    path = REPO_ROOT / "scripts" / "generate_fmp_client.py"
    spec = importlib.util.spec_from_file_location("generate_fmp_client", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _skills(gen):
    return gen._load_registry()


def test_registry_has_expected_skills(gen):
    skills = _skills(gen)
    assert set(skills) == GENERATED_SKILLS
    for cfg in skills.values():
        assert cfg.budget == (cfg.family == "B" and cfg.skill not in NO_BUDGET_FAMILY_B)
        assert cfg.has_compat == (cfg.skill not in NO_COMPAT_SKILLS)
        assert bool(cfg.standalone_template) == (cfg.family == "special")


def test_render_is_idempotent(gen):
    for cfg in _skills(gen).values():
        assert gen.render_fmp_client(cfg) == gen.render_fmp_client(cfg)


def test_no_unsubstituted_tokens(gen):
    for cfg in _skills(gen).values():
        assert "@@" not in gen.render_fmp_client(cfg)


def test_family_b_no_quote_has_budget(gen):
    for cfg in _skills(gen).values():
        if cfg.family != "B":
            continue
        out = gen.render_fmp_client(cfg)
        assert "def get_quote" not in out
        assert '"quote": [' not in out  # no quote fallback entry in _FMP_ENDPOINTS
        if cfg.skill in NO_BUDGET_FAMILY_B:
            # Issue #495 Batch A: no per-run budget surface.
            assert "ApiCallBudgetExceeded" not in out
            assert "max_api_calls" not in out
        else:
            assert "class ApiCallBudgetExceeded(Exception):" in out
            assert "max_api_calls: int = 200" in out
            assert '"budget_remaining"' in out


def test_family_a_has_quote_no_budget(gen):
    for cfg in _skills(gen).values():
        if cfg.family != "A":
            continue
        out = gen.render_fmp_client(cfg)
        assert "def get_quote(self, symbols: str)" in out
        assert '"quote": [' in out  # quote entry in _FMP_ENDPOINTS
        assert "ApiCallBudgetExceeded" not in out
        assert "max_api_calls" not in out
        assert "budget_remaining" not in out
        assert (
            "def get_historical_prices(self, symbol: str, days: int = 365) -> Optional[dict]" in out
        )


def test_core_upgrade_present(gen):
    # The canonical core is the evolved vcp client; family B inherits its diagnostics.
    for cfg in _skills(gen).values():
        if cfg.family == "special":
            continue
        out = gen.render_fmp_client(cfg)
        assert "_warn_fallback" in out
        assert "self._last_error" in out


def test_hist_return_type_per_skill(gen):
    skills = _skills(gen)
    earnings = gen.render_fmp_client(skills["earnings-trade-analyzer"])
    assert (
        "def get_historical_prices(self, symbol: str, days: int = 250) -> Optional[list[dict]]"
        in earnings
    )
    pead = gen.render_fmp_client(skills["pead-screener"])
    assert "def get_historical_prices(self, symbol: str, days: int = 90) -> Optional[dict]" in pead


def test_us_exchanges_only_for_earnings(gen):
    skills = _skills(gen)
    assert "US_EXCHANGES = [" in gen.render_fmp_client(skills["earnings-trade-analyzer"])
    assert "US_EXCHANGES" not in gen.render_fmp_client(skills["pead-screener"])


def test_compat_template_matches_vendored(gen):
    # The byte-match invariant: the canonical compat == each skill's vendored copy.
    compat = gen.render_compat()
    for cfg in _skills(gen).values():
        if not cfg.has_compat:
            continue  # ftd-detector vendors no _fmp_compat.py
        vendored = (REPO_ROOT / "skills" / cfg.skill / "scripts" / "_fmp_compat.py").read_text(
            encoding="utf-8"
        )
        assert vendored == compat


def test_no_compat_file_for_no_compat_skills(gen):
    skills = _skills(gen)
    assert {name for name, cfg in skills.items() if not cfg.has_compat} == NO_COMPAT_SKILLS
    for skill in NO_COMPAT_SKILLS:
        assert not (REPO_ROOT / "skills" / skill / "scripts" / "_fmp_compat.py").exists()


def test_special_templates_preserve_public_surface(gen):
    skills = _skills(gen)
    canslim = gen.render_fmp_client(skills["canslim-screener"])
    for needle in (
        "def get_income_statement(",
        "def get_quote(self, symbols: str)",
        "def get_historical_prices(self, symbol: str, days: int = 365)",
        "def get_profile(self, symbol: str)",
        "def get_institutional_holders(self, symbol: str)",
        "def calculate_ema(self, prices: list[float], period: int = 50)",
        "def clear_cache(self)",
        '"api_calls_made": self.api_calls_made',
        '"retry_count": self.retry_count',
        'p["mktCap"] = p["marketCap"]',
    ):
        assert needle in canslim

    macro = gen.render_fmp_client(skills["macro-regime-detector"])
    for needle in (
        "def _has_usable_history(data) -> bool:",
        "def get_historical_prices(self, symbol: str, days: int = 600)",
        "def _get_from_yfinance(self, symbol: str, days: int)",
        "def get_batch_historical(self, symbols: list[str], days: int = 600)",
        "def get_treasury_rates(self, days: int = 600)",
        '"api_calls_made": self.api_calls_made',
    ):
        assert needle in macro

    market_top = gen.render_fmp_client(skills["market-top-detector"])
    for needle in (
        "def _has_usable_history(data) -> bool:",
        "def get_quote(self, symbols: str)",
        "def _get_quote_from_yfinance(self, symbol: str)",
        "def get_historical_prices(self, symbol: str, days: int = 365)",
        "def _get_hist_from_yfinance(self, symbol: str, days: int)",
        "def get_batch_quotes(self, symbols: list[str])",
        "def get_batch_historical(self, symbols: list[str], days: int = 50)",
        "def calculate_ema(self, prices: list[float], period: int)",
        "def calculate_sma(self, prices: list[float], period: int)",
        "def get_vix_term_structure(self)",
        '"api_calls_made": self.api_calls_made',
    ):
        assert needle in market_top


def test_check_passes_against_committed(gen):
    # The committed vendored files must match the generator output (no drift).
    result = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "generate_fmp_client.py"), "--check"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_check_detects_drift(gen, tmp_path):
    skills = _skills(gen)
    cfg = next(iter(skills.values()))
    target = REPO_ROOT / "skills" / cfg.skill / "scripts" / "fmp_client.py"
    backup = tmp_path / "fmp_client.py.bak"
    shutil.copy(target, backup)
    try:
        target.write_text(target.read_text(encoding="utf-8") + "\n# drift\n", encoding="utf-8")
        result = subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "generate_fmp_client.py"), "--check"],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 1
        assert "DRIFT:" in result.stderr
    finally:
        shutil.copy(backup, target)


def test_generated_output_is_ruff_clean(gen):
    """Generated files must already match ruff 0.9.6 formatting (CI pins 0.9.6)."""
    ruff = shutil.which("ruff")
    if ruff is None:
        pytest.skip("ruff not installed")
    version = subprocess.run([ruff, "--version"], capture_output=True, text=True).stdout
    if "0.9.6" not in version:
        pytest.skip(f"ruff 0.9.6 required for a meaningful format check, found: {version.strip()}")
    files = [
        str(REPO_ROOT / "skills" / cfg.skill / "scripts" / "fmp_client.py")
        for cfg in _skills(gen).values()
    ]
    fmt = subprocess.run([ruff, "format", "--check", *files], capture_output=True, text=True)
    assert fmt.returncode == 0, fmt.stdout + fmt.stderr
    chk = subprocess.run([ruff, "check", *files], capture_output=True, text=True)
    assert chk.returncode == 0, chk.stdout + chk.stderr


def test_generated_output_redacts_apikey_in_stderr(gen):
    """Every rendered client masks apikey=/api_key= before printing (Issue #357).

    The regex is duplicated verbatim (generated clients are standalone and cannot
    import scripts/provider_contracts.py); this guards against the copies drifting
    from the source of truth.
    """
    expected_pattern_literal = f'r"{_APIKEY_RE.pattern}"'
    for cfg in _skills(gen).values():
        out = gen.render_fmp_client(cfg)
        assert "_redact_key(" in out, cfg.skill
        assert expected_pattern_literal in out, cfg.skill


def test_redaction_has_one_selected_template_definition(gen):
    templates = [gen.SRC_DIR / "core_template.py.tmpl", *(gen.SRC_DIR / "specials").glob("*.tmpl")]
    assert all("def _redact_secret" not in path.read_text() for path in templates)
    for name, cfg in _skills(gen).items():
        expected = (
            "static_redaction.py.tmpl"
            if name in {"news-reaction-failure-analyzer", "theme-detector"}
            else "redaction.py.tmpl"
        )
        assert cfg.redaction_template == expected
        fragment = (gen.SRC_DIR / cfg.redaction_template).read_text()
        assert fragment.count("def _redact_secret") == 1
        rendered = gen.render_fmp_client(cfg)
        assert rendered.count(fragment.rstrip()) == 1
        assert rendered.count("def _redact_secret") == 1


def test_batch_b_timeout_option_is_scoped_to_new_targets(gen):
    new_targets = {
        "theme-detector",
        "value-dividend-screener",
        "dividend-growth-pullback-screener",
        "kanchi-dividend-sop",
    }
    for skill, cfg in _skills(gen).items():
        assert cfg.configurable_timeout is (skill in new_targets)
        output = gen.render_fmp_client(cfg)
        if skill in new_targets:
            assert "timeout=self.timeout" in output
            if cfg.query_auth:
                assert 'params = {**params, "apikey": self.api_key}' in output
                assert 'self.session.headers.update({"apikey": self.api_key})' not in output
            else:
                assert 'self.session.headers.update({"apikey": self.api_key})' in output
        elif cfg.family != "special":
            assert "timeout=self.timeout" not in output
            assert "timeout=30" in output


def test_stockbee_stable_extension_is_scoped_to_stockbee_clients(gen):
    for skill, cfg in _skills(gen).items():
        out = gen.render_fmp_client(cfg)
        if skill in STOCKBEE_SKILLS:
            assert cfg.extensions == ("stockbee_stable",)
            assert "def fetch_eod_rows" in out
            assert "def fetch_screener_rows" in out
            assert "def fetch_quote_row" in out
            # No circuit breaker inside the extension block.
            block = out.split("def _stable_rows", 1)[1]
            assert "_record_endpoint_failure" not in block
            assert "_disabled_endpoints" not in block
        else:
            assert "stockbee_stable" not in cfg.extensions
            assert "def fetch_eod_rows" not in out
            assert "def _stable_rows" not in out


def test_pair_history_guard_is_scoped_to_new_target(gen):
    for skill, config in _skills(gen).items():
        output = gen.render_fmp_client(config)
        assert config.pair_history_validation is (skill == "pair-trade-screener")
        assert ("def _pair_history_issue" in output) is (skill == "pair-trade-screener")
        assert ("issue = self._pair_history_issue" in output) is (skill == "pair-trade-screener")


def test_redirect_refusal_is_scoped(gen):
    scoped = {"vcp-screener", "parabolic-short-trade-planner"}
    for skill, config in _skills(gen).items():
        output = gen.render_fmp_client(config)
        assert config.refuse_redirects is (skill in scoped)
        assert ("allow_redirects=False" in output) is (skill in scoped)


def test_strict_history_rows_is_scoped_to_parabolic(gen):
    for skill, config in _skills(gen).items():
        output = gen.render_fmp_client(config)
        assert config.strict_history_rows is (skill == "parabolic-short-trade-planner")
        assert ("_history_row_date" in output) is (skill == "parabolic-short-trade-planner")
