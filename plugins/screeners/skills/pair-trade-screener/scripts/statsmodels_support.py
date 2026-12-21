"""Load the required statistical dependency with an actionable error."""

from __future__ import annotations

from pathlib import Path

INSTALL_COMMAND = "uv run --with 'statsmodels>=0.14,<0.15' python"
REQUIREMENTS_PATH = Path(__file__).resolve().parents[1] / "requirements.txt"


class MissingDependencyError(RuntimeError):
    """statsmodels is not installed; CLIs map this to exit status 2."""


def _missing_dependency(exc):
    return MissingDependencyError(
        "statsmodels>=0.14,<0.15 is required for cointegration analysis. "
        f"Install this skill's dependencies: pip install -r {REQUIREMENTS_PATH} "
        f"or run the command with: {INSTALL_COMMAND} <script> [arguments]"
    )


def require_statsmodels():
    """Return the statsmodels tools used by the pair-trading scripts."""
    try:
        from statsmodels.tsa.ar_model import AutoReg
        from statsmodels.tsa.stattools import adfuller
    except ImportError as exc:
        raise _missing_dependency(exc) from exc
    return AutoReg, adfuller


def require_engle_granger():
    """Return the Engle-Granger cointegration test for an OLS-estimated spread.

    The spread is the residual of a regression fitted on the same data, so its ADF
    statistic must be evaluated with MacKinnon's cointegration p-value and critical
    values for two variables with a constant (Engle-Granger), not the plain ADF
    unit-root values. The ADF regression runs on the demeaned spread without a
    constant, matching the residual of a regression that already includes one.
    """
    try:
        from statsmodels.tsa.adfvalues import mackinnoncrit, mackinnonp
        from statsmodels.tsa.stattools import adfuller
    except ImportError as exc:
        raise _missing_dependency(exc) from exc

    def engle_granger_test(spread, maxlag=1):
        values = spread.dropna()
        demeaned = values - values.mean()
        statistic = adfuller(demeaned, maxlag=maxlag, autolag=None, regression="n")[0]
        p_value = float(mackinnonp(statistic, regression="c", N=2))
        crit = mackinnoncrit(N=2, regression="c", nobs=len(values) - 1)
        return (
            float(statistic),
            p_value,
            {"1%": float(crit[0]), "5%": float(crit[1]), "10%": float(crit[2])},
        )

    return engle_granger_test
