"""Tests for open_finviz_screener.py"""

from __future__ import annotations

import argparse
import re
import subprocess
from pathlib import Path
from unittest import mock

import pytest
from open_finviz_screener import (
    KNOWN_PREFIXES,
    VIEW_CODES,
    build_filter_parts,
    build_url,
    detect_elite,
    main,
    open_browser,
    validate_filters,
    validate_grouped_slugs,
    validate_order,
)


# ---------------------------------------------------------------------------
# TestValidateGroupedSlugs
# ---------------------------------------------------------------------------
class TestValidateGroupedSlugs:
    """Grouped slug validation for themes and sub-themes."""

    def test_single_theme_slug(self):
        result = validate_grouped_slugs("artificialintelligence", "theme")
        assert result == ["artificialintelligence"]

    def test_multi_theme_slugs(self):
        result = validate_grouped_slugs("artificialintelligence,cybersecurity", "theme")
        assert result == ["artificialintelligence", "cybersecurity"]

    def test_prefix_stripping_theme(self):
        result = validate_grouped_slugs("theme_artificialintelligence", "theme")
        assert result == ["artificialintelligence"]

    def test_prefix_stripping_subtheme(self):
        result = validate_grouped_slugs("subtheme_aicloud", "subtheme")
        assert result == ["aicloud"]

    def test_mixed_prefix_no_prefix(self):
        result = validate_grouped_slugs("theme_artificialintelligence,cybersecurity", "theme")
        assert result == ["artificialintelligence", "cybersecurity"]

    def test_duplicate_removal(self):
        result = validate_grouped_slugs(
            "artificialintelligence,cybersecurity,artificialintelligence", "theme"
        )
        assert result == ["artificialintelligence", "cybersecurity"]

    def test_reject_empty(self):
        with pytest.raises(SystemExit):
            validate_grouped_slugs("", "theme")

    def test_reject_invalid_chars(self):
        with pytest.raises(SystemExit):
            validate_grouped_slugs("ai_cloud", "subtheme")

    def test_reject_uppercase(self):
        with pytest.raises(SystemExit):
            validate_grouped_slugs("ArtificialIntelligence", "theme")

    def test_whitespace_trimming(self):
        result = validate_grouped_slugs("  artificialintelligence , cybersecurity  ", "theme")
        assert result == ["artificialintelligence", "cybersecurity"]


# ---------------------------------------------------------------------------
# TestBuildFilterParts
# ---------------------------------------------------------------------------
class TestBuildFilterParts:
    """Filter parts assembly from themes, sub-themes, and plain filters."""

    def test_theme_only(self):
        result = build_filter_parts([], ["artificialintelligence"], None)
        assert result == ["theme_artificialintelligence"]

    def test_multi_theme_pipe(self):
        result = build_filter_parts([], ["artificialintelligence", "cybersecurity"], None)
        assert result == ["theme_artificialintelligence|cybersecurity"]

    def test_subtheme_only(self):
        result = build_filter_parts([], None, ["aicloud"])
        assert result == ["subtheme_aicloud"]

    def test_multi_subtheme_pipe(self):
        result = build_filter_parts([], None, ["aicloud", "aicompute"])
        assert result == ["subtheme_aicloud|aicompute"]

    def test_all_combined(self):
        result = build_filter_parts(
            ["cap_midover", "ta_perf_13wup"],
            ["artificialintelligence"],
            ["aicloud"],
        )
        assert result == [
            "theme_artificialintelligence",
            "subtheme_aicloud",
            "cap_midover",
            "ta_perf_13wup",
        ]


# ---------------------------------------------------------------------------
# TestBuildUrl
# ---------------------------------------------------------------------------
class TestBuildUrl:
    """URL construction for various configurations."""

    def test_public_overview_default(self):
        url = build_url(["cap_small", "fa_div_o3"])
        assert url == "https://finviz.com/screener/stocks?v=111&f=cap_small,fa_div_o3"

    def test_elite_url(self):
        url = build_url(["cap_small", "fa_div_o3"], elite=True)
        assert url.startswith("https://elite.finviz.com/screener/stocks")
        assert "f=cap_small,fa_div_o3" in url

    def test_valuation_view(self):
        url = build_url(["fa_pe_u20"], view="valuation")
        assert "v=121" in url

    def test_financial_view(self):
        url = build_url(["fa_roe_o15"], view="financial")
        assert "v=161" in url

    def test_technical_view(self):
        url = build_url(["ta_rsi_os30"], view="technical")
        assert "v=171" in url

    def test_ownership_view(self):
        url = build_url(["sh_instown_o50"], view="ownership")
        assert "v=131" in url

    def test_performance_view(self):
        url = build_url(["ta_perf_13wup"], view="performance")
        assert "v=141" in url

    def test_custom_view(self):
        url = build_url(["cap_large"], view="custom")
        assert "v=151" in url

    def test_order_parameter(self):
        url = build_url(["cap_small"], order="-marketcap")
        assert "&o=-marketcap" in url

    def test_no_order_parameter(self):
        url = build_url(["cap_small"])
        assert "&o=" not in url

    def test_unknown_view_fails(self):
        with pytest.raises(ValueError):
            build_url(["cap_small"], view="nonexistent")

    def test_all_view_codes_covered(self):
        expected = {"111", "121", "131", "141", "151", "161", "171"}
        assert set(VIEW_CODES.values()) == expected

    def test_single_theme_url(self):
        url = build_url([], themes=["artificialintelligence"])
        assert "theme_artificialintelligence" in url

    def test_multi_theme_url_encoded(self):
        url = build_url([], elite=True, themes=["artificialintelligence", "cybersecurity"])
        assert "%7C" in url
        assert "theme_artificialintelligence%7Ccybersecurity" in url

    def test_theme_subtheme_filters_url(self):
        url = build_url(
            ["cap_midover"],
            themes=["artificialintelligence"],
            subthemes=["aicloud"],
        )
        assert "theme_artificialintelligence" in url
        assert "subtheme_aicloud" in url
        assert "cap_midover" in url


# ---------------------------------------------------------------------------
# TestValidateFilters
# ---------------------------------------------------------------------------
class TestValidateFilters:
    """Filter token validation."""

    # --- Valid tokens ---
    def test_single_filter(self):
        result = validate_filters("cap_small")
        assert result == ["cap_small"]

    def test_multiple_filters(self):
        result = validate_filters("cap_small,fa_div_o3,fa_pe_u20")
        assert result == ["cap_small", "fa_div_o3", "fa_pe_u20"]

    def test_whitespace_trimming(self):
        result = validate_filters("  cap_small , fa_div_o3  ")
        assert result == ["cap_small", "fa_div_o3"]

    def test_filter_with_dot(self):
        result = validate_filters("fa_ltdebteq_u0.5")
        assert result == ["fa_ltdebteq_u0.5"]

    def test_long_prefix_earningsdate(self):
        result = validate_filters("earningsdate_thisweek")
        assert result == ["earningsdate_thisweek"]

    def test_filter_with_hyphen(self):
        """Filters like fa_grossmargin_u-10 contain hyphens."""
        result = validate_filters("fa_grossmargin_u-10")
        assert result == ["fa_grossmargin_u-10"]

    def test_filter_with_hyphen_negative_value(self):
        result = validate_filters("fa_roa_u-50,sh_insidertrans_u-90")
        assert result == ["fa_roa_u-50", "sh_insidertrans_u-90"]

    def test_known_prefixes_accepted(self):
        # One filter from each known prefix category (theme_ and subtheme_ excluded — use --themes/--subthemes)
        tokens = [
            "an_recom_strongbuy",
            "cap_large",
            "earningsdate_thisweek",
            "etf_return_1yo10",
            "exch_nasd",
            "fa_pe_u20",
            "geo_usa",
            "idx_sp500",
            "ind_semiconductors",
            "ipodate_prevweek",
            "news_date_today",
            "sec_technology",
            "sh_avgvol_o200",
            "ta_rsi_os30",
            "targetprice_a20",
        ]
        result = validate_filters(",".join(tokens))
        assert len(result) == len(tokens)

    # --- Range pattern tokens ---
    def test_filter_with_range_pattern(self):
        """Syntax is valid. Mode-specific checks run during URL construction."""
        result = validate_filters("fa_div_3to8")
        assert result == ["fa_div_3to8"]

    def test_filter_with_decimal_range(self):
        """Decimal range filter like ta_beta_0.5to1.5 should pass validation."""
        result = validate_filters("ta_beta_0.5to1.5")
        assert result == ["ta_beta_0.5to1.5"]

    def test_filter_with_custom_highlow_below_high(self):
        """Custom 52-week below-high range like ta_highlow52w_10to30-bhx should pass."""
        result = validate_filters("ta_highlow52w_10to30-bhx")
        assert result == ["ta_highlow52w_10to30-bhx"]

    def test_filter_with_custom_highlow_above_low(self):
        """Custom 52-week above-low range like ta_highlow52w_10to30-alx should pass."""
        result = validate_filters("ta_highlow52w_10to30-alx")
        assert result == ["ta_highlow52w_10to30-alx"]

    # --- Rejected tokens (URL injection) ---
    def test_reject_ampersand(self):
        with pytest.raises(SystemExit):
            validate_filters("cap_small&evil=1")

    def test_reject_equals(self):
        with pytest.raises(SystemExit):
            validate_filters("cap_small=bad")

    def test_reject_space_in_token(self):
        with pytest.raises(SystemExit):
            validate_filters("cap small")

    def test_reject_url_encoded(self):
        with pytest.raises(SystemExit):
            validate_filters("cap%20small")

    def test_reject_uppercase(self):
        with pytest.raises(SystemExit):
            validate_filters("Cap_Small")

    def test_reject_semicolon(self):
        with pytest.raises(SystemExit):
            validate_filters("cap_small;drop")

    def test_reject_slash(self):
        with pytest.raises(SystemExit):
            validate_filters("cap_small/evil")

    def test_reject_question_mark(self):
        with pytest.raises(SystemExit):
            validate_filters("cap_small?v=111")

    # --- Empty input ---
    def test_reject_empty_string(self):
        with pytest.raises(SystemExit):
            validate_filters("")

    def test_reject_only_commas(self):
        with pytest.raises(SystemExit):
            validate_filters(",,,")

    # --- Unknown prefix warning (stderr, no error) ---
    def test_unknown_prefix_warns(self, capsys):
        result = validate_filters("xyz_something")
        assert result == ["xyz_something"]
        captured = capsys.readouterr()
        assert "Warning: Unknown filter prefix" in captured.err

    def test_known_prefix_no_warning(self, capsys):
        validate_filters("fa_pe_u20")
        captured = capsys.readouterr()
        assert "Warning" not in captured.err

    def test_current_prefixes(self):
        assert {"ah_", "industry_", "ind_", "etf_"} <= KNOWN_PREFIXES

    def test_known_prefixes_include_theme(self):
        assert "theme_" in KNOWN_PREFIXES

    def test_known_prefixes_include_subtheme(self):
        assert "subtheme_" in KNOWN_PREFIXES

    def test_conflict_theme_in_filters(self, capsys):
        with pytest.raises(SystemExit):
            validate_filters("theme_artificialintelligence,cap_small")
        captured = capsys.readouterr()
        assert "--themes" in captured.err

    def test_conflict_subtheme_in_filters(self, capsys):
        with pytest.raises(SystemExit):
            validate_filters("subtheme_aicloud,cap_small")
        captured = capsys.readouterr()
        assert "--subthemes" in captured.err

    def test_conflict_theme_pipe_in_filters(self, capsys):
        """Pipe-containing theme token must be caught before _TOKEN_RE rejects it."""
        with pytest.raises(SystemExit):
            validate_filters("theme_artificialintelligence|cybersecurity")
        captured = capsys.readouterr()
        assert "--themes" in captured.err


# ---------------------------------------------------------------------------
# TestValidateOrder
# ---------------------------------------------------------------------------
class TestValidateOrder:
    """Order parameter validation."""

    # --- Valid orders ---
    def test_simple_order(self):
        assert validate_order("marketcap") == "marketcap"

    def test_descending_order(self):
        assert validate_order("-marketcap") == "-marketcap"

    def test_order_with_underscore(self):
        assert validate_order("dividend_yield") == "dividend_yield"

    def test_order_with_digits(self):
        assert validate_order("sma200") == "sma200"

    # --- Rejected orders (URL injection) ---
    def test_reject_ampersand(self):
        with pytest.raises(SystemExit):
            validate_order("-marketcap&evil=1")

    def test_reject_equals(self):
        with pytest.raises(SystemExit):
            validate_order("order=bad")

    def test_reject_space(self):
        with pytest.raises(SystemExit):
            validate_order("market cap")

    def test_reject_url_encoded(self):
        with pytest.raises(SystemExit):
            validate_order("-market%20cap")

    def test_reject_semicolon(self):
        with pytest.raises(SystemExit):
            validate_order("-marketcap;drop")

    def test_reject_uppercase(self):
        with pytest.raises(SystemExit):
            validate_order("-MarketCap")

    def test_reject_dot(self):
        with pytest.raises(SystemExit):
            validate_order("market.cap")


# ---------------------------------------------------------------------------
# TestEliteDetection
# ---------------------------------------------------------------------------
class TestEliteDetection:
    """Elite vs Public detection logic."""

    def _make_args(self, elite: bool = False) -> argparse.Namespace:
        return argparse.Namespace(elite=elite)

    def test_elite_flag_explicit(self):
        args = self._make_args(elite=True)
        assert detect_elite(args) is True

    def test_env_var_present(self):
        args = self._make_args(elite=False)
        with mock.patch.dict(
            "os.environ",
            {"FINVIZ_API_KEY": "test_key_123"},  # pragma: allowlist secret
        ):
            assert detect_elite(args) is True

    def test_no_flag_no_env(self):
        args = self._make_args(elite=False)
        with mock.patch.dict("os.environ", {}, clear=True):
            assert detect_elite(args) is False

    def test_elite_flag_overrides_missing_env(self):
        args = self._make_args(elite=True)
        with mock.patch.dict("os.environ", {}, clear=True):
            assert detect_elite(args) is True

    def test_empty_env_var_not_detected(self):
        args = self._make_args(elite=False)
        with mock.patch.dict("os.environ", {"FINVIZ_API_KEY": ""}):
            assert detect_elite(args) is False


# ---------------------------------------------------------------------------
# TestOpenBrowser
# ---------------------------------------------------------------------------
class TestOpenBrowser:
    """Browser opening with OS-specific fallbacks."""

    @mock.patch("open_finviz_screener.sys")
    @mock.patch("open_finviz_screener.subprocess.run")
    def test_macos_chrome(self, mock_run, mock_sys):
        mock_sys.platform = "darwin"
        mock_run.return_value = mock.MagicMock(returncode=0)
        open_browser("https://finviz.com/screener/stocks?v=111&f=cap_small")
        mock_run.assert_called_once_with(
            ["open", "-a", "Google Chrome", "https://finviz.com/screener/stocks?v=111&f=cap_small"],
            check=True,
            capture_output=True,
        )

    @mock.patch("open_finviz_screener.sys")
    @mock.patch("open_finviz_screener.subprocess.run")
    def test_macos_fallback_to_open(self, mock_run, mock_sys):
        mock_sys.platform = "darwin"
        # First call (Chrome) fails, second call (open) succeeds
        mock_run.side_effect = [
            subprocess.CalledProcessError(1, "open"),
            mock.MagicMock(returncode=0),
        ]
        open_browser("https://finviz.com/screener/stocks?v=111&f=cap_small")
        assert mock_run.call_count == 2
        assert mock_run.call_args_list[1][0][0] == [
            "open",
            "https://finviz.com/screener/stocks?v=111&f=cap_small",
        ]

    @mock.patch("open_finviz_screener.sys")
    @mock.patch("open_finviz_screener.shutil.which")
    @mock.patch("open_finviz_screener.subprocess.run")
    def test_linux_chrome(self, mock_run, mock_which, mock_sys):
        mock_sys.platform = "linux"
        mock_which.return_value = "/usr/bin/google-chrome"
        mock_run.return_value = mock.MagicMock(returncode=0)
        open_browser("https://finviz.com/screener/stocks?v=111&f=cap_small")
        mock_run.assert_called_once()
        assert mock_run.call_args[0][0][0] == "google-chrome"

    @mock.patch("open_finviz_screener.webbrowser.open")
    @mock.patch("open_finviz_screener.sys")
    @mock.patch("open_finviz_screener.subprocess.run")
    def test_fallback_to_webbrowser(self, mock_run, mock_sys, mock_wb_open):
        # Both macOS calls fail → webbrowser fallback
        mock_sys.platform = "darwin"
        mock_run.side_effect = [
            subprocess.CalledProcessError(1, "open"),
            subprocess.CalledProcessError(1, "open"),
        ]
        url = "https://finviz.com/screener/stocks?v=111&f=cap_small"
        open_browser(url)
        mock_wb_open.assert_called_once_with(url)


# ---------------------------------------------------------------------------
# TestMainIntegration
# ---------------------------------------------------------------------------
class TestMainIntegration:
    """Integration tests via parse_args + main logic."""

    def test_url_only_prints_url(self, capsys):

        with mock.patch.dict("os.environ", {}, clear=True):
            main(["--filters", "cap_small,fa_div_o3", "--url-only"])
        captured = capsys.readouterr()
        assert "https://finviz.com/screener/stocks" in captured.out
        assert "cap_small,fa_div_o3" in captured.out
        assert "[Public]" in captured.out

    def test_elite_flag_in_output(self, capsys):

        with mock.patch.dict("os.environ", {}, clear=True):
            main(["--filters", "cap_small", "--elite", "--url-only"])
        captured = capsys.readouterr()
        assert "[Elite]" in captured.out
        assert "elite.finviz.com" in captured.out

    def test_view_selection(self, capsys):

        with mock.patch.dict("os.environ", {}, clear=True):
            main(["--filters", "fa_pe_u20", "--view", "valuation", "--url-only"])
        captured = capsys.readouterr()
        assert "v=121" in captured.out

    def test_order_in_output(self, capsys):

        with mock.patch.dict("os.environ", {}, clear=True):
            # Use = syntax because argparse treats -marketcap as a flag
            main(["--filters", "cap_small", "--order=-marketcap", "--url-only"])
        captured = capsys.readouterr()
        assert "o=-marketcap" in captured.out

    def test_themes_only_no_filters(self, capsys):

        with mock.patch.dict("os.environ", {}, clear=True):
            main(["--themes", "artificialintelligence", "--url-only"])
        captured = capsys.readouterr()
        assert "theme_artificialintelligence" in captured.out

    def test_themes_and_filters(self, capsys):

        with mock.patch.dict("os.environ", {}, clear=True):
            main(["--themes", "artificialintelligence", "--filters", "cap_midover", "--url-only"])
        captured = capsys.readouterr()
        assert "theme_artificialintelligence" in captured.out
        assert "cap_midover" in captured.out

    def test_subthemes_cli(self, capsys):

        with mock.patch.dict("os.environ", {}, clear=True):
            main(["--elite", "--subthemes", "aicloud,aicompute", "--url-only"])
        captured = capsys.readouterr()
        assert "%7C" in captured.out or "|" in captured.out
        assert "subtheme_" in captured.out

    def test_empty_themes_string(self, capsys):
        """--themes '' should produce a specific error, not the generic 'at least one' error."""

        with pytest.raises(SystemExit):
            main(["--themes", "", "--url-only"])
        captured = capsys.readouterr()
        assert "--themes must contain at least one slug" in captured.err

    def test_no_input_at_all(self):

        with pytest.raises(SystemExit):
            main(["--url-only"])


@pytest.mark.parametrize(
    "args",
    [
        ["--filters", "fa_div_3to8"],
        ["--filters", "fa_pe_10to20"],
        ["--filters", "ta_highlow52w_a0to5l"],
        ["--filters", "ipodate_thismonth"],
        ["--filters", "ta_highlow52w_b20to30h"],
        ["--filters", "ta_highlow52w_30to10-bhx"],
        ["--filters", "ta_perf_13wup,ta_perf_26wup"],
        ["--filters", "sec_utilities,sec_consumerdefensive"],
        ["--filters", "fa_pe_o10,fa_pe_u20"],
        ["--filters", "ind_semiconductors,industry_gold"],
        ["--filters", "ind_exchangetradedfund"],
        ["--filters", "etf_netexpense_u05"],
        ["--filters", "sh_dilution_unknown"],
        ["--filters", "sh_avgusdvol_o999"],
        ["--filters", "ta_topgainers"],
        ["--filters", "news_keywords_merger"],
        ["--filters", "ah_close_o5"],
        ["--filters", "etf_heldby_spy"],
        ["--asset-type", "etf", "--filters", "etf_active_yes"],
        ["--asset-type", "etf", "--filters", "fa_pe_u20"],
        ["--asset-type", "etf", "--tickers", "SPY", "--view", "valuation"],
        ["--themes", "artificialintelligence,cybersecurity"],
        ["--subthemes", "aicloud,aicompute"],
        ["--themes", "misspelled"],
        ["--signal", "ta_unsupported"],
        ["--signal", "ta_topgainers&t=AAPL"],
        ["--tickers", "AA,,BB"],
        ["--tickers", "MSFT&v=171"],
        ["--tickers", "AAPL%26foo"],
    ],
)
def test_invalid_public_request_never_opens_browser(args, monkeypatch, capsys):
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    with mock.patch("open_finviz_screener.open_browser") as browser, pytest.raises(SystemExit):
        main(args)
    browser.assert_not_called()
    output = capsys.readouterr()
    assert "Error:" in output.err and not output.out


@pytest.mark.parametrize(
    "args,expected",
    [
        (["--signal", "ta_topgainers"], "stocks?v=111&s=ta_topgainers"),
        (["--tickers", "aapl, msft,AAPL"], "stocks?v=111&t=AAPL,MSFT"),
        (
            [
                "--tickers",
                "AAPL,MSFT",
                "--filters",
                "cap_mega",
                "--signal",
                "ta_topgainers",
                "--order=-marketcap",
            ],
            "stocks?v=111&f=cap_mega&o=-marketcap&s=ta_topgainers&t=AAPL,MSFT",
        ),
        (
            [
                "--asset-type",
                "etf",
                "--filters",
                "etf_sectype_exchangetradedfund,etf_netexpense_u05",
            ],
            "etf?v=181&f=etf_sectype_exchangetradedfund,etf_netexpense_u05",
        ),
        (
            ["--asset-type", "etf", "--filters", "etf_aum_large", "--view", "analytics"],
            "etf?v=191&f=etf_aum_large",
        ),
    ],
)
def test_current_routes(args, expected, monkeypatch, capsys):
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    main([*args, "--url-only"])
    assert capsys.readouterr().out.strip() == "[Public] https://finviz.com/screener/" + expected


@pytest.mark.parametrize(
    "tokens",
    [
        "ta_highlow52w_a0to5h,ipodate_prevmonth",
        "ta_highlow52w_20to30-bhx,sh_avgusdvol_o20,sh_dilution_low",
        "ta_highlow52w_10to30-alx,ta_perf_13wup,ta_perf2_26wup",
        "ta_beta_0.5to1.5,sh_price_10to50,sh_curvol_o500",
    ],
)
def test_public_presets(tokens):
    assert build_url(validate_filters(tokens)).endswith("&f=" + tokens)


@pytest.mark.parametrize("token", ["fa_pe_10to", "fa_pe_to20", "fa_pe_-5to", "fa_pe_to-2.5"])
def test_elite_accepts_one_sided_custom_range(token, monkeypatch, capsys):
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    main(["--elite", "--filters", token, "--url-only"])
    captured = capsys.readouterr()
    assert f"f={token}" in captured.out and "verify" in captured.err


ELITE_ONLY_VALUES = [
    ["--filters", "sh_opt_halted"],
    ["--filters", "sh_opt_shortsalerestricted"],
    ["--asset-type", "etf", "--filters", "etf_fundflows_1yo10"],
    ["--asset-type", "etf", "--filters", "etf_return_10yo10"],
]


@pytest.mark.parametrize("args", ELITE_ONLY_VALUES)
def test_elite_accepts_elite_only_menu_values(args, monkeypatch, capsys):
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    main(["--elite", *args, "--url-only"])
    assert f"f={args[-1]}" in capsys.readouterr().out


@pytest.mark.parametrize("args", ELITE_ONLY_VALUES)
def test_public_rejects_elite_only_menu_values(args, monkeypatch, capsys):
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    with pytest.raises(SystemExit) as exc:
        main([*args, "--url-only"])
    assert exc.value.code == 1
    assert "requires an authenticated Elite" in capsys.readouterr().err


def test_elite_only_etf_value_is_not_valid_on_stock_route(monkeypatch, capsys):
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    with pytest.raises(SystemExit):
        main(["--elite", "--filters", "etf_fundflows_1yo10", "--url-only"])
    assert "Unsupported stock filter" in capsys.readouterr().err


def test_catalog_without_elite_values_still_loads(tmp_path, monkeypatch, capsys):
    import json

    import open_finviz_screener as screener

    catalog = json.loads(screener.PRESETS.read_text(encoding="utf-8"))
    del catalog["elite_values"]
    older = tmp_path / "presets.json"
    older.write_text(json.dumps(catalog), encoding="utf-8")
    monkeypatch.setattr(screener, "PRESETS", older)
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    main(["--filters", "sh_opt_option", "--url-only"])
    assert "f=sh_opt_option" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(["--elite", "--filters", "sh_opt_halted", "--url-only"])
    assert "Unknown Finviz preset" in capsys.readouterr().err


@pytest.mark.parametrize(
    "args", [["--elite", "--filters", "fa_pe_to"], ["--filters", "fa_pe_10to"]]
)
def test_bare_to_and_public_one_sided_range_rejected(args, monkeypatch, capsys):
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    with pytest.raises(SystemExit) as exc:
        main([*args, "--url-only"])
    assert exc.value.code == 1
    assert "Error:" in capsys.readouterr().err


def test_ticker_dot_normalised_to_dash(monkeypatch, capsys):
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    main(["--tickers", "brk.b,BRK-B,AAPL", "--url-only"])
    assert capsys.readouterr().out.strip().endswith("t=BRK-B,AAPL")


@pytest.mark.parametrize(
    "tokens,hint",
    [
        ("ta_perf_13wup,ta_perf_26wup", True),
        ("fa_pe_profitable,fa_pe_u20", False),
    ],
)
def test_repeated_key_hint_only_for_ta_perf(tokens, hint, monkeypatch, capsys):
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    with pytest.raises(SystemExit):
        main(["--filters", tokens, "--url-only"])
    err = capsys.readouterr().err
    assert "Repeated" in err and ("ta_perf2" in err) is hint
    # Values cannot be combined on the command line, so never suggest it.
    assert "Combine" not in err
    if not hint:
        assert "one value per filter" in err


def test_elite_host_does_not_expose_key(monkeypatch, capsys):
    monkeypatch.setenv("FINVIZ_API_KEY", "local-mode-flag")
    main(["--filters", "fa_div_3to8,ah_close_o5", "--url-only"])
    captured = capsys.readouterr()
    assert "elite.finviz.com" in captured.out and "verify" in captured.err
    assert "local-mode-flag" not in captured.out + captured.err


def test_documented_public_recipes():
    root = Path(__file__).resolve().parents[2]
    skill = (root / "SKILL.md").read_text(encoding="utf-8")
    reference = (root / "references/finviz_screener_filters.md").read_text(encoding="utf-8")
    examples = re.findall(r'^--filters "([^"]+)"', skill, re.M)
    recipes = re.findall(r"^f=(.+)$", reference, re.M)
    assert len(examples) >= 6 and len(recipes) >= 12
    for tokens in examples + recipes:
        build_url(validate_filters(tokens))
    assert "ta_sma50_pa,ta_sma200_sb50" in skill
    assert "ta_volatility_wo3" not in skill
    assert "ta_highlow52w_0to30-bhx" in skill
    assert "ta_perf_13wup,ta_perf2_26wup" in reference

    mappings = skill.split("**Common Concept Mapping:**")[1].split("### Step 3")[0]
    for tokens in re.findall(r"`([a-z][a-z0-9_.-]+(?:,[a-z0-9_.-]+)*)`", mappings):
        build_url(validate_filters(tokens))
