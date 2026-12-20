#!/usr/bin/env python3
"""Build a FinViz screener URL from filter codes and open it in Chrome.

Usage:
    python3 open_finviz_screener.py --filters "cap_small,fa_div_o3,fa_pe_u20" --url-only
    python3 open_finviz_screener.py --themes "artificialintelligence" --url-only
    python3 open_finviz_screener.py --themes "artificialintelligence" --subthemes "aicloud" --filters "cap_midover" --url-only
    python3 open_finviz_screener.py --filters "cap_small,fa_div_o3" --view valuation
    python3 open_finviz_screener.py --filters "cap_small,fa_div_o3" --elite
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path
from urllib.parse import urlencode

# View type name -> code mapping
VIEW_CODES: dict[str, str] = {
    "overview": "111",
    "valuation": "121",
    "ownership": "131",
    "performance": "141",
    "custom": "151",
    "financial": "161",
    "technical": "171",
}

# Known filter prefixes (warning only if unknown)
KNOWN_PREFIXES: set[str] = {
    "ah_",
    "industry_",
    "an_",
    "cap_",
    "earningsdate_",
    "etf_",
    "exch_",
    "fa_",
    "geo_",
    "idx_",
    "ind_",
    "ipodate_",
    "news_",
    "sec_",
    "sh_",
    "subtheme_",
    "ta_",
    "targetprice_",
    "theme_",
}

# Strict token pattern: lowercase letters, digits, underscore, dot, hyphen only
_TOKEN_RE = re.compile(r"^[a-z0-9_.\-]+$")

# Slug pattern for theme/sub-theme values: lowercase letters and digits only
_SLUG_RE = re.compile(r"^[a-z0-9]+$")

# Order parameter pattern: optional leading dash, then lowercase letters/digits/underscore
_ORDER_RE = re.compile(r"^-?[a-z0-9_]+$")


def normalize_grouped_slug(value: str, prefix: str) -> str:
    """Strip optional prefix and whitespace from a theme/sub-theme slug."""
    value = value.strip()
    full_prefix = f"{prefix}_"
    if value.startswith(full_prefix):
        value = value[len(full_prefix) :]
    return value


def validate_grouped_slugs(raw: str, prefix: str) -> list[str]:
    """Validate comma-separated theme or sub-theme slugs.

    Args:
        raw: Comma-separated slug values (with or without prefix).
        prefix: ``"theme"`` or ``"subtheme"``.

    Returns:
        Deduplicated list of bare slugs in input order.

    Raises:
        SystemExit: If any slug is empty or contains invalid characters.
    """
    parts = [normalize_grouped_slug(p, prefix) for p in raw.split(",") if p.strip()]
    if not parts:
        print(f"Error: --{prefix}s must contain at least one slug.", file=sys.stderr)
        sys.exit(1)

    validated: list[str] = []
    for slug in parts:
        if not _SLUG_RE.match(slug):
            print(
                f"Error: Invalid {prefix} slug '{slug}'. "
                "Only lowercase letters and digits are allowed (no underscores, dots, or hyphens).",
                file=sys.stderr,
            )
            sys.exit(1)
        validated.append(slug)

    # Deduplicate preserving order
    return list(dict.fromkeys(validated))


def build_filter_parts(
    filters: list[str],
    themes: list[str] | None = None,
    subthemes: list[str] | None = None,
) -> list[str]:
    """Assemble filter parts in canonical order: theme → subtheme → plain filters."""
    parts: list[str] = []
    if themes:
        parts.append("theme_" + "|".join(themes))
    if subthemes:
        parts.append("subtheme_" + "|".join(subthemes))
    parts.extend(filters)
    return parts


def validate_filters(raw_filters: str) -> list[str]:
    """Validate and return a list of filter tokens.

    Each token must match ``^[a-z0-9_.\\-]+$`` (lowercase, digits, underscore,
    dot, hyphen).  Tokens containing ``&``, ``=``, spaces, or other characters
    are rejected to prevent URL injection.

    Unknown prefixes generate a warning to stderr but are not rejected.

    Returns:
        Syntactically valid tokens in input order. build_url checks preset semantics.

    Raises:
        SystemExit: If any token fails the character-class check.
    """
    tokens: list[str] = [t.strip() for t in raw_filters.split(",") if t.strip()]
    if not tokens:
        print("Error: --filters must contain at least one filter code.", file=sys.stderr)
        sys.exit(1)

    validated: list[str] = []
    for token in tokens:
        # Check for theme/subtheme BEFORE regex validation
        if token.startswith("theme_") or token.startswith("subtheme_"):
            suggested = "--themes" if token.startswith("theme_") else "--subthemes"
            print(
                f"Error: '{token}' detected in --filters. "
                f"Use {suggested} instead for theme/sub-theme filtering.",
                file=sys.stderr,
            )
            sys.exit(1)
        if not _TOKEN_RE.match(token):
            print(
                f"Error: Invalid filter token '{token}'. "
                "Only lowercase letters, digits, underscores, hyphens, and dots are allowed.",
                file=sys.stderr,
            )
            sys.exit(1)

        # Warn on unknown prefix (not an error)
        prefix = token.split("_", 1)[0] + "_" if "_" in token else ""
        if prefix and prefix not in KNOWN_PREFIXES:
            print(f"Warning: Unknown filter prefix '{prefix}' in '{token}'.", file=sys.stderr)

        validated.append(token)

    return validated


def validate_order(order: str) -> str:
    """Validate the sort order parameter.

    Must match ``^-?[a-z0-9_]+$`` (optional leading dash, then lowercase
    letters, digits, underscores).  Rejects characters that could inject
    additional URL parameters.

    Returns:
        The validated order string.

    Raises:
        SystemExit: If the order value fails validation.
    """
    if not _ORDER_RE.match(order):
        print(
            f"Error: Invalid order value '{order}'. "
            "Only lowercase letters, digits, underscores, and an optional leading dash are allowed.",
            file=sys.stderr,
        )
        sys.exit(1)
    return order


def detect_elite(args: argparse.Namespace) -> bool:
    """Determine whether to use elite.finviz.com.

    Priority:
    1. ``--elite`` flag → True
    2. ``$FINVIZ_API_KEY`` environment variable present → True
    3. Otherwise → False (public)
    """
    if args.elite:
        return True
    if os.environ.get("FINVIZ_API_KEY"):
        return True
    return False


ETF_VIEWS = {
    "overview": "181",
    "analytics": "191",
    "technical": "171",
    "performance": "141",
    "custom": "151",
}
SIGNALS = frozenset(
    """
ta_topgainers ta_toplosers ta_newhigh ta_newlow ta_mostvolatile ta_mostactive
ta_unusualvolume ta_overbought ta_oversold ta_downgrades ta_upgrades ta_earnbefore
ta_earnafter n_majornews ta_p_wedgeup ta_p_wedgedown ta_p_tri_ascending
ta_p_tri_descending ta_p_channelup ta_p_channeldown ta_p_channel ta_p_doubletop
ta_p_doublebottom ta_p_headandshoulders ta_p_headandshouldersinv
""".split()
)
PRESETS = Path(__file__).resolve().parents[1] / "references" / "presets.json"
SUGGESTIONS = {
    "ta_highlow52w_a0to5l": "use ta_highlow52w_a0to5h",
    "ta_highlow52w_b20to30h": "use ta_highlow52w_20to30-bhx",
    "ipodate_thismonth": "ipodate_prevmonth covers the last month, check calendar dates separately",
    "ind_exchangetradedfund": "use --asset-type etf --filters etf_sectype_exchangetradedfund",
    "ind_stocksonly": "use the default stock route",
}


def _check_value(key: str, value: str, options: str | None, elite: bool) -> None:
    if not options:
        print(f"Warning: verify the dynamic {key} value on Finviz.", file=sys.stderr)
        return
    if value in options.split():
        return
    if key in {"ta_highlow52w", "ta_highlow20d", "ta_highlow50d", "ta_alltime"}:
        bounds = re.fullmatch(r"([0-9]{1,3})to([0-9]{1,3})-(bhx|alx)", value)
        if (
            bounds
            and int(bounds[1]) < int(bounds[2])
            and (bounds[3] == "alx" or int(bounds[2]) <= 100)
        ):
            return
    num = r"-?[0-9]+(?:[.][0-9]+)?"
    if re.fullmatch(f"{num}to{num}", value) or (elite and re.fullmatch(f"{num}to|to{num}", value)):
        if elite:
            print(
                "Warning: verify the custom range bounds in your signed-in Elite browser.",
                file=sys.stderr,
            )
            return
        raise ValueError(
            f"{key}_{value} is not a public preset. Use one bound and check the other separately."
        )
    raise ValueError(f"Unknown Finviz preset {key}_{value}. Check the current filter menu.")


def _check_filters(parts: list[str], asset_type: str, elite: bool) -> None:
    catalog = json.loads(PRESETS.read_text(encoding="utf-8"))
    presets = {**catalog["common"], **catalog[asset_type]}
    elite_values = catalog.get("elite_values", {}).get(asset_type, {})
    seen = set()
    for token in parts:
        if token in SUGGESTIONS:
            raise ValueError(f"{token}: {SUGGESTIONS[token]}")
        key, _, value = token.rpartition("_")
        key = "industry" if key == "ind" else key
        if key not in presets or not value:
            raise ValueError(
                f"Unsupported {asset_type} filter: {token}. Check --asset-type and the filter menu."
            )
        if key in seen:
            hint = (
                "Use ta_perf2 for a second performance period or run separate screens."
                if key == "ta_perf"
                else "Finviz applies one value per filter; choose one or run separate screens."
            )
            raise ValueError(f"Repeated {key} filter. {hint}")
        seen.add(key)
        if key in catalog["elite"] and not elite:
            raise ValueError(f"{key} requires an authenticated Elite browser session.")
        for item in value.split("|"):
            if item in elite_values.get(key, "").split():
                if not elite:
                    raise ValueError(
                        f"{key}_{item} requires an authenticated Elite browser session."
                    )
                continue
            _check_value(key, item, presets[key], elite)


def _ticker_list(raw: str) -> str:
    symbols = [symbol.strip().upper() for symbol in raw.split(",")]
    if not all(re.fullmatch(r"[A-Z0-9]+(?:[.-][A-Z0-9]+)*", symbol) for symbol in symbols):
        raise ValueError("Expected comma-separated ticker symbols such as AAPL,MSFT.")
    # Finviz uses a dash for share classes (BRK-B); a dot returns zero rows.
    return ",".join(dict.fromkeys(symbol.replace(".", "-") for symbol in symbols))


def build_url(
    filters: list[str],
    *,
    elite: bool = False,
    view: str = "overview",
    order: str | None = None,
    themes: list[str] | None = None,
    subthemes: list[str] | None = None,
    asset_type: str = "stock",
    signal: str | None = None,
    tickers: str | None = None,
) -> str:
    """Build a screener URL, rejecting combinations that silently drop criteria."""
    if asset_type not in ("stock", "etf"):
        raise ValueError("Expected stock or etf.")
    views = ETF_VIEWS if asset_type == "etf" else VIEW_CODES
    if view not in views:
        raise ValueError(f"Unsupported {asset_type} view: {view}")
    parts = build_filter_parts(filters, themes, subthemes)
    if any("|" in part for part in parts) and not elite:
        raise ValueError(
            "Use separate public screens for each theme or sub-theme and combine tickers."
        )
    if elite:
        print(
            "Elite host selected. Sign in and verify the active filters in your browser.",
            file=sys.stderr,
        )
    _check_filters(parts, asset_type, elite)
    params = {"v": views[view]}
    if parts:
        params["f"] = ",".join(parts)
    if order:
        params["o"] = validate_order(order)
    if signal is not None:
        if signal not in SIGNALS or asset_type != "stock":
            raise ValueError("Use a documented stock signal with --signal.")
        params["s"] = signal
    if tickers is not None:
        params["t"] = _ticker_list(tickers)
    host = "elite.finviz.com" if elite else "finviz.com"
    path = "screener/etf" if asset_type == "etf" else "screener/stocks"
    return f"https://{host}/{path}?" + urlencode(params, safe=",")


def open_browser(url: str) -> None:
    """Open *url* in Google Chrome, with fallbacks.

    macOS: ``open -a "Google Chrome"``  → ``open``
    Linux: ``google-chrome`` → ``chromium-browser`` → ``xdg-open``
    Final fallback: ``webbrowser.open()``.
    """
    if sys.platform == "darwin":
        # Try Chrome first
        try:
            subprocess.run(  # nosec B607 — macOS open is a known local tool
                ["open", "-a", "Google Chrome", url],
                check=True,
                capture_output=True,
            )
            return
        except (subprocess.CalledProcessError, FileNotFoundError):
            pass
        # Fallback to default browser on macOS
        try:
            subprocess.run(["open", url], check=True, capture_output=True)  # nosec B607
            return
        except (subprocess.CalledProcessError, FileNotFoundError):
            pass
    elif sys.platform.startswith("linux"):
        for cmd in ("google-chrome", "chromium-browser", "xdg-open"):
            if shutil.which(cmd):
                try:
                    subprocess.run([cmd, url], check=True, capture_output=True)
                    return
                except (subprocess.CalledProcessError, FileNotFoundError):
                    continue

    # Final fallback
    webbrowser.open(url)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build a FinViz screener URL and open it in Chrome.",
    )
    parser.add_argument(
        "--filters",
        required=False,
        default=None,
        help="(optional) Comma-separated FinViz filter codes (e.g., cap_small,fa_div_o3,fa_pe_u20).",
    )
    parser.add_argument(
        "--themes",
        default=None,
        help="Theme slug (one per public screen, e.g. artificialintelligence).",
    )
    parser.add_argument(
        "--subthemes",
        default=None,
        help="Sub-theme slug (one per public screen, e.g. aicloud).",
    )
    parser.add_argument(
        "--elite",
        action="store_true",
        default=False,
        help="Use elite.finviz.com (auto-detected from $FINVIZ_API_KEY if not set).",
    )
    parser.add_argument(
        "--view",
        default="overview",
        choices=sorted(VIEW_CODES.keys() | ETF_VIEWS.keys()),
        help="Screener view type (default: overview).",
    )
    parser.add_argument(
        "--order",
        default=None,
        help="Use --order=-marketcap for descending order.",
    )
    parser.add_argument(
        "--url-only",
        action="store_true",
        default=False,
        help="Print the URL without opening a browser.",
    )
    parser.add_argument("--asset-type", choices=("stock", "etf"), default="stock")
    parser.add_argument("--signal", help="Stock signal code, e.g. ta_topgainers")
    parser.add_argument("--tickers", help="Comma-separated ticker symbols")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)

    # Validate inputs
    filters: list[str] = []
    themes: list[str] | None = None
    subthemes: list[str] | None = None

    if args.filters is not None:
        filters = validate_filters(args.filters)
    if args.themes is not None:
        themes = validate_grouped_slugs(args.themes, "theme")
    if args.subthemes is not None:
        subthemes = validate_grouped_slugs(args.subthemes, "subtheme")

    if not any((filters, themes, subthemes, args.signal, args.tickers)):
        print(
            "Error: Provide --filters, --themes, --subthemes, --signal or --tickers.",
            file=sys.stderr,
        )
        sys.exit(1)

    elite = detect_elite(args)
    try:
        url = build_url(
            filters,
            elite=elite,
            view=args.view,
            order=args.order,
            themes=themes,
            subthemes=subthemes,
            asset_type=args.asset_type,
            signal=args.signal,
            tickers=args.tickers,
        )
    except (ValueError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)

    mode = "Elite" if elite else "Public"
    print(f"[{mode}] {url}")

    if not args.url_only:
        open_browser(url)


if __name__ == "__main__":
    main()
