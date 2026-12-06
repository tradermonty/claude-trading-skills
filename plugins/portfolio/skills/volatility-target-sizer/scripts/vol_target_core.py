"""Pure sizing arithmetic for the volatility-target-sizer skill.

Standard library only. Nothing here reads files, prints, or touches the network.
Every number that shapes a result (target volatility, cap, band, lookback,
periods per year) is a caller-supplied argument; this module holds no defaults
for them.

Conventions (see references/methodology.md):
  * simple returns r_i = C_i / C_{i-1} - 1
  * annualized realized volatility = sample stdev (ddof=1) x sqrt(periods_per_year)
  * raw target = target_vol / realized_vol, capped BEFORE the band is applied
  * band: update the posted target only if |capped - posted| > band + 1e-9
  * trend multiplier and post-band multiplier are applied AFTER the band
  * signal is known at the close of the signal date; execution is the next open
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_DOWN, Decimal

BAND_EPSILON = 1e-9
TARGET_VOL_MAX = 3.0
CHANGE_EPSILON = 1e-9
BAND_MODES = ("posted-target", "holdings")
ASSET_CLASSES = ("equity", "crypto")
PRICE_ADJUSTMENTS = ("declared-adjusted", "declared-unadjusted", "unknown")
EQUITY_DEFAULT_MAX_GAP_DAYS = 5
CRYPTO_DEFAULT_MAX_GAP_DAYS = 1


class SizingError(ValueError):
    """Input or arithmetic problem that must stop the run (fail-closed)."""

    def __init__(self, message: str, code: str = "INVALID_INPUT") -> None:
        super().__init__(message)
        self.code = code


# --------------------------------------------------------------------------- basics
def simple_returns(closes: Sequence[float]) -> list[float]:
    """Simple returns C_i / C_{i-1} - 1 for i = 1..len-1."""
    return [closes[i] / closes[i - 1] - 1.0 for i in range(1, len(closes))]


def sample_stdev(values: Sequence[float]) -> float:
    """Sample standard deviation (ddof=1). Exactly 0.0 when all values are equal."""
    n = len(values)
    if n < 2:
        raise SizingError("At least two observations are required for a standard deviation")
    if max(values) == min(values):
        return 0.0
    mean = math.fsum(values) / n
    ss = math.fsum((v - mean) ** 2 for v in values)
    return math.sqrt(ss / (n - 1))


def annualized_volatility(window_returns: Sequence[float], periods_per_year: float) -> float:
    return sample_stdev(window_returns) * math.sqrt(periods_per_year)


def raw_target(target_vol: float, realized_vol: float) -> float:
    """target_vol / realized_vol. Realized volatility of exactly zero is an error (D-11)."""
    if realized_vol <= 0.0:
        raise SizingError(
            "Realized volatility is exactly zero over the window; prices may be stale or "
            "frozen. Check the data.",
            code="ZERO_VOLATILITY",
        )
    return target_vol / realized_vol


def apply_cap(raw: float, cap: float) -> float:
    return min(raw, cap)


def band_step(prev_posted: float | None, capped: float, band: float) -> tuple[float, bool]:
    """One band step. Returns (posted, updated).

    Updates only when |capped - prev_posted| > band + 1e-9 (strict, with a tolerance so
    that a boundary such as 1.10 - 1.00 = 0.10000000000000009 does not trigger).
    The first finite value initializes the state and counts as an update.
    """
    if prev_posted is None:
        return capped, True
    if abs(capped - prev_posted) > band + BAND_EPSILON:
        return capped, True
    return prev_posted, False


def replay_band(capped_values: Sequence[float | None], band: float) -> list[float | None]:
    """Replay the band over a series; None entries (warm-up) leave the state empty."""
    posted: float | None = None
    out: list[float | None] = []
    for value in capped_values:
        if value is None:
            out.append(posted)
            continue
        posted, _ = band_step(posted, value, band)
        out.append(posted)
    return out


def simple_moving_average(closes: Sequence[float], window: int) -> list[float | None]:
    """SMA including the current close; None until `window` closes are available."""
    out: list[float | None] = []
    for i in range(len(closes)):
        if i + 1 < window:
            out.append(None)
        else:
            out.append(math.fsum(closes[i + 1 - window : i + 1]) / window)
    return out


def weak_flags(closes: Sequence[float], sma: Sequence[float | None]) -> list[bool]:
    """weak_t = close_t <= SMA_t, False while the SMA is undefined."""
    return [s is not None and c <= s for c, s in zip(closes, sma)]


def delayed_index(i: int, delay: int, first_valid: int) -> int:
    """Index whose trend judgement applies at row i, delayed by `delay` rows.

    Rows before the first available judgement reuse the first judgement.
    """
    return max(i - delay, first_valid)


def apply_multipliers(
    posted: float, weak: bool, trend_multiplier: float | None, post_multiplier: float | None
) -> float:
    """final = posted x (M if weak else 1) x M2, applied after the band."""
    value = posted
    if weak and trend_multiplier is not None:
        value *= trend_multiplier
    if post_multiplier is not None:
        value *= post_multiplier
    return value


# --------------------------------------------------------------------------- series
def compute_series(
    closes: Sequence[float],
    lookback: int,
    periods_per_year: float,
    target_vol: float,
    cap: float,
    band: float,
    sma_window: int | None = None,
    trend_multiplier: float | None = None,
    dates: Sequence[str] | None = None,
) -> dict[str, list]:
    """Daily series of vol, capped target, posted target, SMA, weak flag, trend target.

    Entries are None while undefined. Used for history replay and for parity checks.
    """
    n = len(closes)
    rets = simple_returns(closes)
    vol: list[float | None] = [None] * n
    capped: list[float | None] = [None] * n
    raw: list[float | None] = [None] * n
    for i in range(lookback, n):
        window = rets[i - lookback : i]
        v = annualized_volatility(window, periods_per_year)
        if v <= 0.0:
            where = f" ending {dates[i]}" if dates is not None else ""
            raise SizingError(
                f"Realized volatility is exactly zero over the window{where}; prices may be stale "
                "or frozen. Check the data.",
                code="ZERO_VOLATILITY",
            )
        vol[i] = v
        raw[i] = raw_target(target_vol, v)
        capped[i] = apply_cap(raw[i], cap)  # type: ignore[arg-type]
    posted = replay_band(capped, band)
    sma = simple_moving_average(closes, sma_window) if sma_window else [None] * n
    weak = weak_flags(closes, sma)
    trend_target: list[float | None] = []
    for p, w in zip(posted, weak):
        if p is None:
            trend_target.append(None)
        else:
            trend_target.append(apply_multipliers(p, w, trend_multiplier, None))
    return {
        "vol": vol,
        "raw": raw,
        "capped": capped,
        "posted": posted,
        "sma": sma,
        "weak": weak,
        "trend_target": trend_target,
    }


# --------------------------------------------------------------------------- trades
def weight_gap(target: float, current: float) -> float:
    """target - current in decimal, so 0.30 - 0.10 is 0.20, not 0.19999999999999998.

    Binary float error here would survive into the toward-zero truncation of the
    trade quantity and drop a whole share.
    """
    return float(Decimal(repr(target)) - Decimal(repr(current)))


def trade_quantity(
    delta_weight: float,
    account_equity: float,
    reference_price: float,
    fractional: bool,
    share_precision: int,
) -> dict[str, object]:
    """Notional and quantity toward zero (never rounds a trade up)."""
    try:
        exact_notional = Decimal(repr(delta_weight)) * Decimal(repr(account_equity))
        notional = float(exact_notional)
        exact = abs(exact_notional) / Decimal(repr(reference_price))
        if fractional:
            quantum = Decimal(1).scaleb(-share_precision)
            qty: object = float(exact.quantize(quantum, rounding=ROUND_DOWN))
        else:
            qty = int(exact.to_integral_value(rounding=ROUND_DOWN))
    except ArithmeticError:
        raise SizingError(
            "Trade quantity is out of range; check --account-equity and --reference-price"
        ) from None
    if qty == 0 or notional == 0:
        side = "NONE"
    else:
        side = "BUY" if notional > 0 else "SELL"
    return {
        "side": side,
        "trade_notional": notional,
        "trade_quantity": qty,
        "rounding": "toward_zero",
    }


# --------------------------------------------------------------------------- validation
@dataclass
class SingleParams:
    target_vol: float
    cap: float
    band: float
    lookback: int
    periods_per_year: float
    band_mode: str
    posted_target: float | None = None
    trend_sma: int | None = None
    trend_multiplier: float | None = None
    trend_delay_sessions: int = 0
    post_band_multiplier: float | None = None
    current_weight: float | None = None
    account_equity: float | None = None
    reference_price: float | None = None
    fractional: bool = False
    share_precision: int = 4
    leverage_factor: float | None = None
    asset_class: str = "equity"
    max_gap_days: int | None = None
    price_adjustment: str = "unknown"


def _need_finite(name: str, value: float) -> None:
    if not isinstance(value, (int, float)) or not math.isfinite(value):
        raise SizingError(f"{name} must be a finite number")


def validate_common(
    target_vol: float,
    cap: float,
    band: float,
    lookback: int,
    periods_per_year: float,
    band_mode: str,
    asset_class: str = "equity",
    price_adjustment: str = "unknown",
    max_gap_days: int | None = None,
    account_equity: float | None = None,
    reference_price: float | None = None,
    fractional: bool = False,
    share_precision: int = 4,
) -> None:
    for name, value in (
        ("--target-vol", target_vol),
        ("--cap", cap),
        ("--band", band),
        ("--periods-per-year", periods_per_year),
    ):
        _need_finite(name, value)
    if target_vol <= 0:
        raise SizingError("--target-vol must be > 0")
    if target_vol > TARGET_VOL_MAX:
        raise SizingError(
            f"--target-vol {target_vol} is above {TARGET_VOL_MAX}: did you enter a percentage? "
            "Use decimals (20% is 0.20)."
        )
    if cap <= 0:
        raise SizingError("--cap must be > 0")
    if band < 0:
        raise SizingError("--band must be >= 0")
    if lookback < 2:
        raise SizingError("--lookback must be >= 2")
    if periods_per_year <= 0:
        raise SizingError("--periods-per-year must be > 0")
    if band_mode not in BAND_MODES:
        raise SizingError("--band-mode must be one of {}".format(", ".join(BAND_MODES)))
    if asset_class not in ASSET_CLASSES:
        raise SizingError("--asset-class must be one of {}".format(", ".join(ASSET_CLASSES)))
    if price_adjustment not in PRICE_ADJUSTMENTS:
        raise SizingError(
            "--price-adjustment must be one of {}".format(", ".join(PRICE_ADJUSTMENTS))
        )
    if max_gap_days is not None and max_gap_days < 1:
        raise SizingError("--max-gap-days must be >= 1")
    if account_equity is not None:
        _need_finite("--account-equity", account_equity)
        if account_equity <= 0:
            raise SizingError("--account-equity must be > 0")
    if reference_price is not None:
        _need_finite("--reference-price", reference_price)
        if reference_price <= 0:
            raise SizingError("--reference-price must be > 0")
    if share_precision < 0 or share_precision > 8:
        raise SizingError("--share-precision must be between 0 and 8")


def validate_single(params: SingleParams) -> None:
    validate_common(
        params.target_vol,
        params.cap,
        params.band,
        params.lookback,
        params.periods_per_year,
        params.band_mode,
        params.asset_class,
        params.price_adjustment,
        params.max_gap_days,
        params.account_equity,
        params.reference_price,
        params.fractional,
        params.share_precision,
    )
    if params.posted_target is not None:
        _need_finite("--posted-target", params.posted_target)
        if params.posted_target < 0:
            raise SizingError("--posted-target must be >= 0")
        if params.posted_target > params.cap + BAND_EPSILON:
            raise SizingError(
                f"--posted-target {params.posted_target} is above --cap {params.cap}; "
                "supplied state must respect the cap"
            )
    if params.current_weight is not None:
        _need_finite("--current-weight", params.current_weight)
        if params.current_weight < 0:
            raise SizingError("--current-weight must be >= 0 (long-only in v1)")
    if params.band_mode == "holdings" and params.current_weight is None:
        raise SizingError("--band-mode holdings requires --current-weight")
    if params.account_equity is not None and params.current_weight is None:
        raise SizingError("--account-equity requires --current-weight")
    if params.band_mode == "holdings" and params.posted_target is not None:
        raise SizingError("--posted-target applies only to --band-mode posted-target")
    _validate_trend(params)
    if params.post_band_multiplier is not None:
        _need_finite("--post-band-multiplier", params.post_band_multiplier)
        if not 0 < params.post_band_multiplier <= 1:
            raise SizingError("--post-band-multiplier must satisfy 0 < M2 <= 1")
    if params.leverage_factor is not None:
        _need_finite("--leverage-factor", params.leverage_factor)
        if params.leverage_factor <= 0:
            raise SizingError("--leverage-factor must be > 0")


def _validate_trend(params: SingleParams) -> None:
    has_sma = params.trend_sma is not None
    has_mult = params.trend_multiplier is not None
    if has_sma != has_mult:
        raise SizingError("--trend-sma and --trend-multiplier must be given together")
    if params.trend_delay_sessions < 0:
        raise SizingError("--trend-delay-sessions must be >= 0")
    if params.trend_delay_sessions and not has_sma:
        raise SizingError("--trend-delay-sessions requires --trend-sma")
    if has_sma:
        if params.trend_sma < 2:  # type: ignore[operator]
            raise SizingError("--trend-sma must be >= 2")
        _need_finite("--trend-multiplier", params.trend_multiplier)  # type: ignore[arg-type]
        if not 0 < params.trend_multiplier <= 1:  # type: ignore[operator]
            raise SizingError("--trend-multiplier must satisfy 0 < M <= 1")


# --------------------------------------------------------------------------- data checks
def truncate_as_of(
    dates: Sequence[str], closes: Sequence[float], as_of: str | None
) -> tuple[list[str], list[float], int]:
    """Keep rows dated on or before `as_of`. Later rows are dropped unread."""
    if as_of is None:
        return list(dates), list(closes), 0
    keep = [i for i, d in enumerate(dates) if d <= as_of]
    if not keep:
        raise SizingError(
            f"--as-of {as_of} is earlier than the first row ({dates[0]})",
            code="INSUFFICIENT_DATA",
        )
    last = keep[-1] + 1
    return list(dates[:last]), list(closes[:last]), len(dates) - last


def _day_number(iso: str) -> int:
    year, month, day = (int(p) for p in iso.split("-"))
    return date(year, month, day).toordinal()


def check_date_gaps(dates: Sequence[str], asset_class: str, max_gap_days: int | None) -> list[str]:
    """Gap policy: crypto raises on any gap above the limit, equity only warns."""
    limit = max_gap_days
    if limit is None:
        limit = (
            CRYPTO_DEFAULT_MAX_GAP_DAYS if asset_class == "crypto" else EQUITY_DEFAULT_MAX_GAP_DAYS
        )
    gaps = []
    for prev, cur in zip(dates, dates[1:]):
        span = _day_number(cur) - _day_number(prev)
        if span > limit:
            gaps.append((prev, cur, span))
    if not gaps:
        return []
    first = gaps[0]
    text = f"{len(gaps)} date gap(s) larger than {limit} calendar day(s); first: {first[0]} -> {first[1]} ({first[2]} days)"
    if asset_class == "crypto":
        raise SizingError("Missing calendar days in a 365-day series: " + text, code="DATE_GAP")
    return [text + ". Market holidays are not checked."]


def require_rows(count: int, needed: int, what: str) -> None:
    if count < needed:
        raise SizingError(
            f"INSUFFICIENT_DATA: {what} needs at least {needed} rows, got {count}",
            code="INSUFFICIENT_DATA",
        )


# --------------------------------------------------------------------------- single asset
def _trend_state(closes: Sequence[float], params: SingleParams) -> dict[str, object] | None:
    """Trend judgement for the last row and the row before it (None if trend disabled)."""
    if params.trend_sma is None:
        return None
    n = len(closes)
    window = params.trend_sma
    last = n - 1
    first_valid = window - 1
    sma_last = math.fsum(closes[n - window :]) / window

    def weak_at(idx: int) -> bool:
        idx = max(idx, first_valid)
        sma_i = math.fsum(closes[idx + 1 - window : idx + 1]) / window
        return closes[idx] <= sma_i

    eval_idx = delayed_index(last, params.trend_delay_sessions, first_valid)
    prev_idx = delayed_index(last - 1, params.trend_delay_sessions, first_valid)
    return {
        "sma_window": window,
        "sma_value": sma_last,
        "close": closes[last],
        "weak": weak_at(eval_idx),
        # compute_single guarantees trend_sma + delay + 1 rows, so the previous
        # evaluation always has a full SMA window.
        "weak_prev": weak_at(prev_idx),
        "evaluated_row": eval_idx,
        "multiplier": params.trend_multiplier,
        "delay_sessions": params.trend_delay_sessions,
    }


def _band_state_single(
    closes: Sequence[float], dates: Sequence[str], params: SingleParams
) -> dict[str, object]:
    """Realized vol, targets, and band state at the last row."""
    rets = simple_returns(closes)
    last = len(closes) - 1
    window = rets[last - params.lookback : last]
    vol = annualized_volatility(window, params.periods_per_year)
    if vol <= 0.0:
        raise SizingError(
            f"Realized volatility is exactly zero over the window ending {dates[last]}; prices may be "
            "stale or frozen. Check the data.",
            code="ZERO_VOLATILITY",
        )
    raw = raw_target(params.target_vol, vol)
    capped = apply_cap(raw, params.cap)
    state: dict[str, object] = {
        "vol": vol,
        "raw": raw,
        "capped": capped,
        "window_start": dates[last - params.lookback + 1],
    }
    if params.band_mode == "holdings":
        state.update(
            posted_before=None,
            posted_after=None,
            band_triggered=None,
            origin="not_used",
            replay_start_date=None,
        )
        return state
    if params.posted_target is not None:
        before: float | None = params.posted_target
        after, updated = band_step(before, capped, params.band)
        state.update(
            posted_before=before,
            posted_after=after,
            band_triggered=updated,
            origin="user_supplied",
            replay_start_date=None,
        )
        return state
    series = compute_series(
        closes,
        params.lookback,
        params.periods_per_year,
        params.target_vol,
        params.cap,
        params.band,
        dates=dates,
    )
    posted = series["posted"]
    start = params.lookback
    before = posted[last - 1] if last - 1 >= start else None
    after = posted[last]
    state.update(
        posted_before=before,
        posted_after=after,
        band_triggered=(before is None) or (abs(after - before) > CHANGE_EPSILON),
        origin="replayed_from_csv",
        replay_start_date=dates[start],
    )
    return state


def _rebalance_single(
    params: SingleParams,
    state: dict[str, object],
    trend: dict[str, object] | None,
    final: float,
    price: float,
) -> dict[str, object]:
    cur = params.current_weight
    delta = None if cur is None else weight_gap(final, cur)
    prev_final: float | None = None
    if params.band_mode == "holdings":
        needed = delta is not None and abs(delta) > params.band + BAND_EPSILON
        rule = "holdings_gap"
    else:
        before = state["posted_before"]
        if before is not None:
            prev_weak = bool(trend["weak_prev"]) if trend else False
            prev_final = apply_multipliers(
                before, prev_weak, params.trend_multiplier, params.post_band_multiplier
            )
        triggered = bool(state["band_triggered"])
        trend_changed = prev_final is not None and abs(final - prev_final) > CHANGE_EPSILON
        needed = triggered or trend_changed
        rule = (
            "band_triggered" if triggered else ("trend_state_changed" if trend_changed else "none")
        )
    out: dict[str, object] = {
        "needed": bool(needed),
        "rule": rule,
        "current_weight": cur,
        "delta_weight": delta,
        "account_equity": params.account_equity,
        "reference_price": price,
        "side": None,
        "trade_notional": None,
        "trade_quantity": None,
        "rounding": "toward_zero",
    }
    if params.account_equity is not None and delta is not None:
        if needed:
            out.update(
                trade_quantity(
                    delta, params.account_equity, price, params.fractional, params.share_precision
                )
            )
        else:
            out.update(side="NONE", trade_notional=0.0, trade_quantity=0)
    return out


def compute_single(
    dates: Sequence[str], closes: Sequence[float], params: SingleParams
) -> dict[str, object]:
    """Full single-asset computation on already-validated, as-of-truncated data."""
    validate_single(params)
    require_rows(len(closes), params.lookback + 1, "the volatility window")
    trend_rows = 0
    if params.trend_sma is not None:
        # current AND previous evaluation each need a full SMA window (plus the delay)
        trend_rows = params.trend_sma + params.trend_delay_sessions + 1
        require_rows(
            len(closes),
            trend_rows,
            "the trend test (SMA window + delay sessions + 1, for the previous evaluation)",
        )
    check_span = (
        len(closes) if params.posted_target is None else max(params.lookback + 1, trend_rows)
    )
    gap_warnings = check_date_gaps(
        list(dates)[-check_span:], params.asset_class, params.max_gap_days
    )
    state = _band_state_single(closes, dates, params)
    trend = _trend_state(closes, params)
    base = state["capped"] if params.band_mode == "holdings" else state["posted_after"]
    weak = bool(trend["weak"]) if trend else False
    final = apply_multipliers(
        base,  # type: ignore[arg-type]
        weak,
        params.trend_multiplier,
        params.post_band_multiplier,
    )
    price = params.reference_price if params.reference_price is not None else closes[-1]
    rebalance = _rebalance_single(params, state, trend, final, price)
    raw = state["raw"]
    implied = None if params.leverage_factor is None else final * params.leverage_factor
    return {
        "signal_date": dates[-1],
        "rows_used": len(closes),
        "volatility": {
            "window_returns": params.lookback,
            "window_start": state["window_start"],
            "realized_annualized": state["vol"],
        },
        "target": {
            "raw_uncapped": raw,
            "capped": state["capped"],
            "cap_binding": bool(raw > params.cap),  # type: ignore[operator]
            "posted_before": state["posted_before"],
            "posted_after": state["posted_after"],
            "band_triggered": state["band_triggered"],
            "band_state": {
                "origin": state["origin"],
                "replay_start_date": state["replay_start_date"],
            },
            "trend": _trend_block(trend, params),
            "post_band_multiplier": params.post_band_multiplier,
            "final_target_weight": final,
            "cash_weight": 1.0 - final,
        },
        "rebalance": rebalance,
        "implied_underlying_exposure": implied,
        "gap_warnings": gap_warnings,
    }


def _trend_block(trend: dict[str, object] | None, params: SingleParams) -> dict[str, object]:
    if trend is None:
        return {"enabled": False}
    return {
        "enabled": True,
        "sma_window": trend["sma_window"],
        "sma_value": trend["sma_value"],
        "close": trend["close"],
        "weak": trend["weak"],
        "multiplier": params.trend_multiplier,
        "multiplier_applied": params.trend_multiplier if trend["weak"] else 1.0,
        "delay_sessions": params.trend_delay_sessions,
    }


# --------------------------------------------------------------------------- portfolio
@dataclass
class PortfolioParams:
    weights: dict[str, float]
    target_vol: float
    cap: float
    band: float
    lookback: int
    periods_per_year: float
    band_mode: str
    posted_scale: float | None = None
    holdings: dict[str, float] | None = None
    account_equity: float | None = None
    fractional: bool = False
    share_precision: int = 4
    asset_class: str = "equity"
    max_gap_days: int | None = None
    price_adjustment: str = "unknown"


def validate_weights(weights: dict[str, float]) -> None:
    if not weights:
        raise SizingError("--weights must list at least one asset")
    for sym, w in weights.items():
        _need_finite(f"weight for {sym}", w)
        if w < 0:
            raise SizingError(f"weight for {sym} must be >= 0 (long-only)")
    total = math.fsum(weights.values())
    if abs(total - 1.0) > 1e-6:
        raise SizingError(f"--weights must sum to 1 (+/- 1e-6); got {total!r}")


def validate_portfolio(params: PortfolioParams) -> None:
    validate_common(
        params.target_vol,
        params.cap,
        params.band,
        params.lookback,
        params.periods_per_year,
        params.band_mode,
        params.asset_class,
        params.price_adjustment,
        params.max_gap_days,
        params.account_equity,
        None,
        params.fractional,
        params.share_precision,
    )
    validate_weights(params.weights)
    if params.posted_scale is not None:
        _need_finite("--posted-scale", params.posted_scale)
        if params.posted_scale < 0:
            raise SizingError("--posted-scale must be >= 0")
        if params.posted_scale > params.cap + BAND_EPSILON:
            raise SizingError(
                f"--posted-scale {params.posted_scale} is above --cap {params.cap}; "
                "supplied state must respect the cap"
            )
        if params.band_mode == "holdings":
            raise SizingError("--posted-scale applies only to --band-mode posted-target")
    if params.band_mode == "holdings" and params.holdings is None:
        raise SizingError("--band-mode holdings requires --holdings")
    if params.holdings is not None:
        if set(params.holdings) != set(params.weights):
            raise SizingError("--holdings must list exactly the assets in --weights")
        for sym, h in params.holdings.items():
            _need_finite(f"holding for {sym}", h)
            if h < 0:
                raise SizingError(f"holding for {sym} must be >= 0 (long-only)")
    if params.account_equity is not None and params.holdings is None:
        raise SizingError("--account-equity requires --holdings")


def sample_covariance(columns: Sequence[Sequence[float]]) -> list[list[float]]:
    """Sample covariance matrix (ddof=1) of equal-length return columns."""
    n_assets = len(columns)
    n = len(columns[0])
    if n < 2:
        raise SizingError("At least two observations are required for a covariance")
    means = [math.fsum(c) / n for c in columns]
    cov = [[0.0] * n_assets for _ in range(n_assets)]
    for a in range(n_assets):
        for b in range(a, n_assets):
            s = math.fsum((columns[a][k] - means[a]) * (columns[b][k] - means[b]) for k in range(n))
            cov[a][b] = cov[b][a] = s / (n - 1)
    return cov


def portfolio_volatility(
    columns: Sequence[Sequence[float]], weights: Sequence[float], periods_per_year: float
) -> float:
    """sqrt(w' Sigma w) x sqrt(P) with the weights held fixed over the window."""
    cov = sample_covariance(columns)
    n = len(weights)
    var = math.fsum(weights[a] * weights[b] * cov[a][b] for a in range(n) for b in range(n))
    if var <= 0.0:
        return 0.0
    return math.sqrt(var) * math.sqrt(periods_per_year)


def scale_factor(target_vol: float, port_vol: float, cap: float) -> tuple[float, float]:
    """Returns (raw_k, k) with k = min(target_vol / sigma_p, cap)."""
    if port_vol <= 0.0:
        raise SizingError(
            "Portfolio realized volatility is exactly zero over the window; prices may be "
            "stale or frozen. Check the data.",
            code="ZERO_VOLATILITY",
        )
    raw_k = target_vol / port_vol
    return raw_k, min(raw_k, cap)


def _portfolio_columns(
    price_columns: Sequence[Sequence[float]], end: int, lookback: int
) -> list[list[float]]:
    """Return columns for the window ending at row `end` (inclusive)."""
    cols = []
    for prices in price_columns:
        seg = prices[end - lookback : end + 1]
        cols.append(simple_returns(seg))
    return cols


def compute_portfolio(
    dates: Sequence[str],
    price_columns: Sequence[Sequence[float]],
    symbols: Sequence[str],
    params: PortfolioParams,
) -> dict[str, object]:
    """Portfolio-volatility scaling on a joined, as-of-truncated panel."""
    validate_portfolio(params)
    n_rows = len(dates)
    require_rows(n_rows, params.lookback + 1, "the common-date window")
    check_span = n_rows if params.posted_scale is None else params.lookback + 1
    gap_warnings = check_date_gaps(
        list(dates)[-check_span:], params.asset_class, params.max_gap_days
    )
    weights = [params.weights[s] for s in symbols]
    last = n_rows - 1

    def k_at(end: int) -> tuple[float, float, float]:
        cols = _portfolio_columns(price_columns, end, params.lookback)
        sigma = portfolio_volatility(cols, weights, params.periods_per_year)
        if sigma <= 0.0:
            raise SizingError(
                f"Portfolio realized volatility is exactly zero over the window ending {dates[end]}; "
                "prices may be stale or frozen. Check the data.",
                code="ZERO_VOLATILITY",
            )
        raw_k, k = scale_factor(params.target_vol, sigma, params.cap)
        return sigma, raw_k, k

    sigma, raw_k, k = k_at(last)
    if params.band_mode == "holdings":
        before, after, triggered = None, None, None
        origin, start_date = "not_used", None
        scale = k
    elif params.posted_scale is not None:
        before = params.posted_scale
        after, triggered = band_step(before, k, params.band)
        origin, start_date, scale = "user_supplied", None, after
    else:
        posted: float | None = None
        prev: float | None = None
        for end in range(params.lookback, n_rows):
            prev = posted
            k_i = k if end == last else k_at(end)[2]
            posted, _ = band_step(posted, k_i, params.band)
        before, after = prev, posted
        triggered = before is None or abs(after - before) > CHANGE_EPSILON  # type: ignore[operator]
        origin, start_date, scale = "replayed_from_csv", dates[params.lookback], after
    target_w = {s: params.weights[s] * scale for s in symbols}  # type: ignore[operator]
    rebalance = _rebalance_portfolio(params, symbols, price_columns, target_w, triggered)
    return {
        "signal_date": dates[-1],
        "rows_used": n_rows,
        "volatility": {
            "window_returns": params.lookback,
            "window_start": dates[last - params.lookback + 1],
            "portfolio_realized_annualized": sigma,
        },
        "scale": {
            "raw_uncapped": raw_k,
            "capped": k,
            "cap_binding": bool(raw_k > params.cap),
            "posted_before": before,
            "posted_after": after,
            "band_triggered": triggered,
            "band_state": {"origin": origin, "replay_start_date": start_date},
            "applied": scale,
        },
        "cash_weight": 1.0 - math.fsum(target_w.values()),
        "target_weights": target_w,
        "rebalance": rebalance,
        "gap_warnings": gap_warnings,
    }


def _rebalance_portfolio(
    params: PortfolioParams,
    symbols: Sequence[str],
    price_columns: Sequence[Sequence[float]],
    target_w: dict[str, float],
    triggered: bool | None,
) -> dict[str, object]:
    holdings = params.holdings
    per_asset: list[dict[str, object]] = []
    max_gap = None
    for idx, sym in enumerate(symbols):
        price = price_columns[idx][-1]
        entry: dict[str, object] = {
            "symbol": sym,
            "base_weight": params.weights[sym],
            "target_weight": target_w[sym],
            "reference_price": price,
            "current_weight": None,
            "delta_weight": None,
            "side": None,
            "trade_notional": None,
            "trade_quantity": None,
        }
        if holdings is not None:
            delta = weight_gap(target_w[sym], holdings[sym])
            entry["current_weight"] = holdings[sym]
            entry["delta_weight"] = delta
            max_gap = abs(delta) if max_gap is None else max(max_gap, abs(delta))
        per_asset.append(entry)
    if params.band_mode == "holdings":
        needed = max_gap is not None and max_gap > params.band + BAND_EPSILON
        rule = "holdings_gap"
    else:
        needed = bool(triggered)
        rule = "band_triggered" if needed else "none"
    if holdings is not None and params.account_equity is not None:
        for entry in per_asset:
            if needed:
                entry.update(
                    trade_quantity(
                        entry["delta_weight"],  # type: ignore[arg-type]
                        params.account_equity,
                        entry["reference_price"],  # type: ignore[arg-type]
                        params.fractional,
                        params.share_precision,
                    )
                )
            else:
                entry.update(side="NONE", trade_notional=0.0, trade_quantity=0)
    return {
        "needed": bool(needed),
        "rule": rule,
        "max_abs_delta_weight": max_gap,
        "account_equity": params.account_equity,
        "per_asset": per_asset,
        "rounding": "toward_zero",
    }
