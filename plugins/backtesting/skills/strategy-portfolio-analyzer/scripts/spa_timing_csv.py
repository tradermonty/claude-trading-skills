"""Incremental CSV output for the aligned allocation paths and their wealth bridges."""

from __future__ import annotations

from io import BytesIO

from spa_csv import _num

_COMPONENTS = (
    "gross_invested",
    "gross_cash",
    "incremental_cost_difference",
    "cost_carry_difference",
)


def _line(buffer, cells):
    # Text is limited to internal labels, ISO dates and validated sleeve IDs.
    buffer.write((",".join(cells) + "\n").encode("utf-8"))


def _table(columns, label="policy"):
    buffer = BytesIO()
    _line(buffer, ["date", label, "retrospective", *columns])
    return buffer


def _prefix(day, name):
    return [day.isoformat(), name, "true" if "hindsight" in name else "false"]


class Tables:
    """Keep only encoded rows while processing one policy or comparison at a time."""

    def __init__(self, model):
        self.dates = model.dates
        ids = model.sleeve_ids
        self.nav = _table(["nav", "nav_post", "net_return", "nav_before_incremental_costs"])
        self.weights = _table(
            ["start_weight_" + sid for sid in ids] + ["end_weight_" + sid for sid in ids]
        )
        self.turnover = _table(
            ["phase", "turnover_one_way", "incremental_cost"]
            + ["trade_" + sid for sid in ids]
            + ["cost_" + sid for sid in ids]
        )
        self.attribution = _table(
            [*_COMPONENTS, "wealth_change_difference", "wealth_difference", "residual"]
            + ["gross_pnl_" + sid for sid in ids],
            label="comparison",
        )

    def policy(self, name, sim, closes, fees):
        """The anchor starts at capital. Later intervals start at the previous post-trade close."""
        start = [""] * len(fees)
        for t, day in enumerate(self.dates):
            prefix = _prefix(day, name)
            row = closes[t]
            _line(
                self.nav,
                prefix
                + [
                    _num(sim["nav"][t]),
                    _num(row["nav_post"]),
                    _num(sim["net_returns"][t - 1]) if t else "",
                    _num(sim["nav_before_costs"][t]),
                ],
            )
            end = [_num(w) for w in row["weights"]]
            _line(self.weights, prefix + start + end)
            start = end
            trades = row["trades"]
            _line(
                self.turnover,
                prefix
                + [row["phase"], _num(row["turnover"]), _num(row["cost"])]
                + [_num(x) for x in trades]
                + [_num(fee * abs(x)) for fee, x in zip(fees, trades)],
            )

    def bridge(self, t, comparison, components, gross_pnl, change, gap, residual):
        _line(
            self.attribution,
            _prefix(self.dates[t], comparison)
            + [_num(components[key]) for key in _COMPONENTS]
            + [_num(change), _num(gap), _num(residual)]
            + [_num(x) for x in gross_pnl],
        )

    def files(self):
        return {
            "timing/nav.csv": self.nav.getvalue(),
            "timing/weights.csv": self.weights.getvalue(),
            "timing/turnover.csv": self.turnover.getvalue(),
            "timing/attribution.csv": self.attribution.getvalue(),
        }
