"""yfinance download() layout contract, consumer drift and optional canary (#966).

yfinance is a library, not a REST endpoint. The contract records the DataFrame layout
that the production consumers read from ``yf.download``: the two-level ``(Price,
Ticker)`` columns of a single-ticker call (macro-regime-detector, market-top-detector,
theme-detector ``_get_cached``) and the ``(Ticker, Price)`` columns of a ``group_by=
"ticker"`` call (theme-detector batch metrics). The recorded fixtures were captured
from a real yfinance 1.8.0 call and projected to the consumed columns.
"""

import copy
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import check_provider_contracts as cli
from scripts.provider_contracts import (
    frame_to_payload,
    load_contracts,
    normalize_yfinance,
    validate_contract_file,
    validate_rows,
)

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = load_contracts(ROOT)
SINGLE = CONTRACTS["download-single"]
GROUPED = CONTRACTS["download-grouped"]
PRICE_FIELDS = ["Open", "High", "Low", "Close", "Volume"]
ROW_FIELDS = ["open", "high", "low", "close", "volume"]
OWNERS = {
    "download-single": ["macro-regime-detector", "market-top-detector", "theme-detector"],
    "download-grouped": ["theme-detector"],
}


def _raw(contract):
    return copy.deepcopy(contract.response_fixture)


def _frame(payload):
    """Rebuild the real pandas DataFrame the recorded call returned."""
    pd = pytest.importorskip("pandas")
    columns = pd.MultiIndex.from_tuples(
        [tuple(c) for c in payload["columns"]], names=payload["column_levels"]
    )
    return pd.DataFrame(
        payload["data"], index=pd.to_datetime(payload["index"]).rename("Date"), columns=columns
    )


def _load(name, rel):
    path = ROOT / rel
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fake_yf(frame):
    calls = []

    def download(*args, **kwargs):
        calls.append((args, kwargs))
        return frame

    return SimpleNamespace(download=download, Ticker=lambda s: SimpleNamespace(info={})), calls


# --- contract files --------------------------------------------------------


@pytest.mark.parametrize("name", sorted(OWNERS))
def test_contract_is_registered_and_valid(name):
    contract = CONTRACTS[name]
    assert contract.provider == "yfinance"
    assert contract.owners == OWNERS[name]
    assert contract.endpoint_path == "yfinance.download"
    assert validate_contract_file(contract, OWNERS[name]) == []
    assert validate_contract_file(contract, ["other-skill"])


@pytest.mark.parametrize("name", sorted(OWNERS))
def test_recorded_raw_frame_normalizes_to_exact_fixture(name):
    contract = CONTRACTS[name]
    assert normalize_yfinance(name, _raw(contract)) == contract.fixture
    mutated = copy.deepcopy(contract)
    mutated.fixture[0]["close"] += 1.0
    assert validate_contract_file(mutated, OWNERS[name])


@pytest.mark.parametrize("name", sorted(OWNERS))
def test_frame_projection_round_trips_the_recorded_payload(name):
    raw = _raw(CONTRACTS[name])
    assert frame_to_payload(_frame(raw)) == raw


def test_recorded_layouts_are_the_ones_the_consumers_index():
    assert SINGLE.response_fixture["column_levels"] == ["Price", "Ticker"]
    assert GROUPED.response_fixture["column_levels"] == ["Ticker", "Price"]
    assert {r["symbol"] for r in GROUPED.fixture} == {"SPY", "XLK"}


# --- drift: renamed / retyped columns, layout, shape -----------------------


@pytest.mark.parametrize("name", sorted(OWNERS))
@pytest.mark.parametrize("field", PRICE_FIELDS)
def test_renamed_price_column_is_rejected(name, field):
    raw = _raw(CONTRACTS[name])
    level = raw["column_levels"].index("Price")
    for col in raw["columns"]:
        if col[level] == field:
            col[level] = field + "_renamed"
    with pytest.raises(ValueError):
        normalize_yfinance(name, raw)


@pytest.mark.parametrize("name", sorted(OWNERS))
@pytest.mark.parametrize("field", ROW_FIELDS + ["date", "symbol"])
def test_renamed_row_field_fails_row_contract(name, field):
    rows = copy.deepcopy(CONTRACTS[name].fixture)
    rows[0][field + "_renamed"] = rows[0].pop(field)
    assert not validate_rows(CONTRACTS[name], rows).ok


@pytest.mark.parametrize("name", sorted(OWNERS))
@pytest.mark.parametrize("field", ROW_FIELDS)
@pytest.mark.parametrize("value", ["12.5", None, True, float("nan"), float("inf")])
def test_retyped_cell_is_rejected_in_raw_and_row_contract(name, field, value):
    contract = CONTRACTS[name]
    raw = _raw(contract)
    price_idx = raw["column_levels"].index("Price")
    col = next(i for i, c in enumerate(raw["columns"]) if c[price_idx] == field.capitalize())
    raw["data"][0][col] = value
    with pytest.raises(ValueError):
        normalize_yfinance(name, raw)
    rows = copy.deepcopy(contract.fixture)
    rows[0][field] = value
    assert not validate_rows(contract, rows).ok


@pytest.mark.parametrize(
    "mutate",
    [
        lambda p: p.update(column_levels=["Ticker", "Price"]),  # levels swapped
        lambda p: p.update(column_levels=[None, None]),
        lambda p: p.update(column_levels=["Price"]),
        lambda p: p.update(index=["2026-12-01"]),  # index/data length mismatch
        lambda p: p.update(index=["12/01/2026"] + p["index"][1:]),
        lambda p: p.update(index=[0] + p["index"][1:]),
        lambda p: p.update(index=[], data=[]),
        lambda p: p["data"][0].pop(),  # ragged row
        lambda p: p.pop("columns"),
        lambda p: p.update(data="x"),
    ],
)
def test_single_layout_drift_is_rejected(mutate):
    raw = _raw(SINGLE)
    mutate(raw)
    with pytest.raises(ValueError):
        normalize_yfinance("download-single", raw)


def test_grouped_payload_is_not_accepted_as_single_and_vice_versa():
    with pytest.raises(ValueError):
        normalize_yfinance("download-single", _raw(GROUPED))
    with pytest.raises(ValueError):
        normalize_yfinance("download-grouped", _raw(SINGLE))


def test_grouped_requires_every_requested_ticker_complete():
    raw = _raw(GROUPED)
    keep = [i for i, c in enumerate(raw["columns"]) if c[0] != "XLK"]
    raw["columns"] = [raw["columns"][i] for i in keep]
    raw["data"] = [[row[i] for i in keep] for row in raw["data"]]
    with pytest.raises(ValueError):
        normalize_yfinance("download-grouped", raw)


def test_extra_columns_such_as_adj_close_are_tolerated():
    raw = _raw(SINGLE)
    raw["columns"].append(["Adj Close", "SPY"])
    for row in raw["data"]:
        row.append(1.0)
    assert normalize_yfinance("download-single", raw) == SINGLE.fixture


def test_unknown_endpoint_is_rejected():
    with pytest.raises(ValueError):
        normalize_yfinance("nope", _raw(SINGLE))


# --- the real consumers read the recorded layout ---------------------------


def _consumer_bars(result):
    return [
        {k: bar[k] for k in ("open", "high", "low", "close", "volume")}
        for bar in reversed(result["historical"])  # consumers return most-recent-first
    ]


def _expected_bars():
    return [{k: r[k] for k in ROW_FIELDS} for r in SINGLE.fixture]


@pytest.mark.parametrize(
    ("module", "rel", "method"),
    [
        (
            "_t_macro_fmp",
            "skills/macro-regime-detector/scripts/fmp_client.py",
            "_get_from_yfinance",
        ),
        (
            "_t_top_fmp",
            "skills/market-top-detector/scripts/fmp_client.py",
            "_get_hist_from_yfinance",
        ),
    ],
)
def test_fmp_client_fallbacks_read_the_recorded_single_ticker_frame(
    monkeypatch, module, rel, method
):
    mod = _load(module, rel)
    fake, calls = _fake_yf(_frame(_raw(SINGLE)))
    monkeypatch.setitem(sys.modules, "yfinance", fake)
    client = mod.FMPClient(api_key="x")
    result = getattr(client, method)("SPY", 5)
    assert result["symbol"] == "SPY"
    assert _consumer_bars(result) == _expected_bars()
    assert result["historical"][0]["date"] == SINGLE.fixture[-1]["date"]
    assert calls and calls[0][1]["auto_adjust"] is True


@pytest.mark.parametrize(
    ("module", "rel", "method"),
    [
        (
            "_t_macro_fmp2",
            "skills/macro-regime-detector/scripts/fmp_client.py",
            "_get_from_yfinance",
        ),
        (
            "_t_top_fmp2",
            "skills/market-top-detector/scripts/fmp_client.py",
            "_get_hist_from_yfinance",
        ),
    ],
)
@pytest.mark.parametrize("field", PRICE_FIELDS)
def test_fmp_client_fallbacks_degrade_to_none_when_a_column_is_renamed(
    monkeypatch, module, rel, method, field
):
    mod = _load(module, rel)
    raw = _raw(SINGLE)
    for col in raw["columns"]:
        if col[0] == field:
            col[0] = field + "_renamed"
    monkeypatch.setitem(sys.modules, "yfinance", _fake_yf(_frame(raw))[0])
    assert getattr(mod.FMPClient(api_key="x"), method)("SPY", 5) is None


def test_theme_detector_grouped_batch_reads_the_recorded_group_by_ticker_frame(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "skills/theme-detector/scripts"))
    scanner_mod = _load("_t_theme_scanner", "skills/theme-detector/scripts/etf_scanner.py")
    fake, calls = _fake_yf(_frame(_raw(GROUPED)))
    monkeypatch.setattr(scanner_mod, "yf", fake, raising=False)
    monkeypatch.setattr(scanner_mod, "HAS_YFINANCE", True)
    results = scanner_mod.ETFScanner()._batch_stock_metrics_yfinance(["SPY", "XLK"])
    assert [r["symbol"] for r in results] == ["SPY", "XLK"]
    for entry in results:
        rows = [r for r in GROUPED.fixture if r["symbol"] == entry["symbol"]]
        high, low, close = (
            max(r["high"] for r in rows),
            min(r["low"] for r in rows),
            rows[-1]["close"],
        )
        assert entry["dist_from_52w_high"] == round((high - close) / high, 4)
        assert entry["dist_from_52w_low"] == round((close - low) / close, 4)
    assert calls[0][1]["group_by"] == "ticker"


def test_theme_detector_grouped_batch_degrades_when_a_column_is_renamed(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "skills/theme-detector/scripts"))
    scanner_mod = _load("_t_theme_scanner2", "skills/theme-detector/scripts/etf_scanner.py")
    raw = _raw(GROUPED)
    for col in raw["columns"]:
        if col[1] == "Close":
            col[1] = "Close_renamed"
    monkeypatch.setattr(scanner_mod, "yf", _fake_yf(_frame(raw))[0], raising=False)
    monkeypatch.setattr(scanner_mod, "HAS_YFINANCE", True)
    for entry in scanner_mod.ETFScanner()._batch_stock_metrics_yfinance(["SPY", "XLK"]):
        assert entry["dist_from_52w_high"] is None


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Known consumer gap, not fixed here (#966 scope is the contract): "
        "etf_scanner._get_etf_volume_ratio_yfinance reads the single-ticker frame as flat "
        "columns, but yfinance 1.x returns (Price, Ticker) MultiIndex columns, so "
        "float(DataFrame.mean()) raises and the volume ratio silently becomes None."
    ),
)
def test_theme_detector_single_ticker_volume_ratio_reads_the_recorded_layout(monkeypatch):
    pd = pytest.importorskip("pandas")
    monkeypatch.syspath_prepend(str(ROOT / "skills/theme-detector/scripts"))
    scanner_mod = _load("_t_theme_scanner3", "skills/theme-detector/scripts/etf_scanner.py")
    base = _frame(_raw(SINGLE))
    frame = pd.concat([base] * 25)  # >= 20 rows; layout identical to the recorded frame
    scanner = scanner_mod.ETFScanner()
    scanner._cache["SPY_6mo_live"] = frame
    monkeypatch.setattr(scanner_mod, "HAS_YFINANCE", True)
    assert scanner._get_etf_volume_ratio_yfinance("SPY")["vol_20d"] is not None


# --- canary (optional import, one bounded call per contract) ---------------


def _fake_download_for(contract):
    frame = _frame(_raw(contract))
    return _fake_yf(frame)


def test_canary_is_bounded_and_ok_on_recorded_shape(monkeypatch):
    fake, calls = _fake_download_for(SINGLE)
    monkeypatch.setitem(sys.modules, "yfinance", fake)
    result = cli.run_canary({"download-single": SINGLE}, {"yfinance": cli._build_yfinance_fetch()})[
        "download-single"
    ]
    assert result["ok"] and result["status"] == 200 and result["rows"] == len(SINGLE.fixture)
    assert len(calls) == 1
    args, kwargs = calls[0]
    assert args == ("SPY",)
    assert kwargs["period"] == "5d" and kwargs["interval"] == "1d"
    assert kwargs["progress"] is False and kwargs["timeout"] <= 10


def test_canary_grouped_probe_asks_for_group_by_ticker(monkeypatch):
    fake, calls = _fake_download_for(GROUPED)
    monkeypatch.setitem(sys.modules, "yfinance", fake)
    result = cli.run_canary(
        {"download-grouped": GROUPED}, {"yfinance": cli._build_yfinance_fetch()}
    )["download-grouped"]
    assert result["ok"] and len(calls) == 1
    assert calls[0][0] == (["SPY", "XLK"],) and calls[0][1]["group_by"] == "ticker"


def test_canary_flags_renamed_column_as_fatal(monkeypatch):
    raw = _raw(SINGLE)
    for col in raw["columns"]:
        if col[0] == "Close":
            col[0] = "Price_close"
    monkeypatch.setitem(sys.modules, "yfinance", _fake_yf(_frame(raw))[0])
    result = cli.run_canary({"download-single": SINGLE}, {"yfinance": cli._build_yfinance_fetch()})[
        "download-single"
    ]
    assert not result["ok"]
    assert {a["code"] for a in result["anomalies"]} == {"invalid_yfinance_payload"}


def test_canary_empty_frame_and_exception_are_fatal_without_leaking(monkeypatch):
    pd = pytest.importorskip("pandas")
    fake = SimpleNamespace(download=lambda *a, **k: pd.DataFrame())
    monkeypatch.setitem(sys.modules, "yfinance", fake)
    fetch = cli._build_yfinance_fetch()
    assert {a.code for a in fetch(SINGLE).extra_anomalies} == {"invalid_yfinance_payload"}

    def boom(*a, **k):
        raise RuntimeError("https://x?api_key=SECRET")

    monkeypatch.setitem(sys.modules, "yfinance", SimpleNamespace(download=boom))
    result = fetch(SINGLE)
    assert result.status == -1 and "SECRET" not in repr(result)
    assert {a.code for a in result.extra_anomalies} == {"transport_error"}


def test_canary_refuses_unknown_probe_configuration():
    changed = copy.deepcopy(SINGLE)
    changed.query = {**changed.query, "tickers": "QQQ"}
    result = cli._build_yfinance_fetch()(changed)
    assert result.status == -1
    assert result.extra_anomalies[0].code == "unsupported_probe_configuration"
    assert validate_contract_file(changed, OWNERS["download-single"])


def test_cli_provider_flag_runs_one_call_per_contract(tmp_path, monkeypatch):
    calls = []

    def download(*args, **kwargs):
        calls.append(args)
        return _frame(_raw(GROUPED if kwargs.get("group_by") else SINGLE))

    monkeypatch.setitem(sys.modules, "yfinance", SimpleNamespace(download=download))
    report = tmp_path / "yf.json"
    assert cli.main(["canary", "--provider", "yfinance", "--report", str(report)]) == 0
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["provider"] == "yfinance"
    assert set(data["contracts"]) == {"download-single", "download-grouped"}
    assert data["budget"] == {"max": 2, "used": 2}
    assert len(calls) == 2
    assert cli.main(["canary", "--provider", "yfinance", "--max-calls", "1"]) == 1
    assert len(calls) == 2


def test_cli_skips_with_a_clear_message_when_yfinance_is_absent(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "_yfinance_importable", lambda: False)
    report = tmp_path / "yf.json"
    assert cli.main(["canary", "--provider", "yfinance", "--report", str(report)]) == 0
    out = capsys.readouterr()
    assert "SKIP" in out.out + out.err and "yfinance" in out.out + out.err
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["skipped"] == {"provider": "yfinance", "reason": "yfinance_not_installed"}
    assert data["contracts"] == {} and data["budget"]["used"] == 0 and data["ok"] is True


def test_provider_all_drops_yfinance_when_absent_but_still_runs_the_rest(monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "_yfinance_importable", lambda: False)
    monkeypatch.setenv("FMP_API_KEY", "FAKEKEY123")
    seen = []
    for builder in (
        "_build_coingecko_fetch",
        "_build_fxmacrodata_fetch",
        "_build_public_csv_fetch",
    ):
        if hasattr(cli, builder):
            monkeypatch.setattr(
                cli,
                builder,
                lambda: lambda c: seen.append(c.provider) or cli.FetchResult(200, c.fixture),
            )
    monkeypatch.setattr(
        cli,
        "_build_requests_fetch",
        lambda api_key: lambda path, query: (200, None),
    )
    cli.main(["canary", "--provider", "all", "--report", str(tmp_path / "all.json")])
    assert "yfinance" not in seen
    data = json.loads((tmp_path / "all.json").read_text(encoding="utf-8"))
    assert "download-single" not in data["contracts"]
    assert data["skipped"]["provider"] == "yfinance"


@pytest.mark.parametrize("name", sorted(OWNERS))
def test_duplicate_price_column_is_rejected(name):
    raw = _raw(CONTRACTS[name])
    price_at = raw["column_levels"].index("Price")
    dup = next(c for c in raw["columns"] if c[price_at] == "Close")
    raw["columns"].append(list(dup))
    for row in raw["data"]:
        row.append(1.0)
    with pytest.raises(ValueError):
        normalize_yfinance(name, raw)


def test_canary_flags_duplicate_close_column_as_fatal(monkeypatch):
    pd = pytest.importorskip("pandas")
    frame = _frame(_raw(SINGLE))
    frame = pd.concat([frame, frame[["Close"]]], axis=1)  # second ("Close", "SPY") column
    monkeypatch.setitem(sys.modules, "yfinance", _fake_yf(frame)[0])
    result = cli.run_canary({"download-single": SINGLE}, {"yfinance": cli._build_yfinance_fetch()})[
        "download-single"
    ]
    assert not result["ok"]
    assert {a["code"] for a in result["anomalies"]} == {"invalid_yfinance_payload"}


def _all_canary_report(monkeypatch, tmp_path):
    from scripts.tests import test_provider_contracts as tpc

    monkeypatch.setattr(cli, "_yfinance_importable", lambda: False)
    monkeypatch.setenv("FMP_API_KEY", "FAKEKEY123")
    for builder in ("_build_coingecko_fetch", "_build_fxmacrodata_fetch"):
        if hasattr(cli, builder):
            monkeypatch.setattr(cli, builder, lambda: lambda c: cli.FetchResult(200, c.fixture))
    monkeypatch.setattr(cli, "_build_requests_fetch", lambda api_key: tpc._stub_fetch_ok)
    tpc._use_stub_public_fetch(monkeypatch)
    report = tmp_path / "all.json"
    assert cli.main(["canary", "--provider", "all", "--report", str(report)]) == 0
    return report


def _health(report):
    args = ["health", "--provider", "all", "--report", str(report)]
    return cli.main(args + ["--probe-outcome", "success", "--probe-exit-code", "0"])


def test_health_accepts_recorded_yfinance_skip_for_provider_all(monkeypatch, tmp_path):
    report = _all_canary_report(monkeypatch, tmp_path)
    assert json.loads(report.read_text(encoding="utf-8"))["skipped"]["provider"] == "yfinance"
    assert _health(report) == 0


def test_health_still_fails_for_other_missing_contracts_or_skip_reasons(monkeypatch, tmp_path):
    report = _all_canary_report(monkeypatch, tmp_path)
    original = json.loads(report.read_text(encoding="utf-8"))

    other = copy.deepcopy(original)
    other["contracts"].pop(sorted(other["contracts"])[0])
    other["budget"]["used"] -= 1
    report.write_text(json.dumps(other), encoding="utf-8")
    assert _health(report) == 1

    reason = copy.deepcopy(original)
    reason["skipped"]["reason"] = "something_else"
    report.write_text(json.dumps(reason), encoding="utf-8")
    assert _health(report) == 1

    wrong_provider = copy.deepcopy(original)
    wrong_provider["skipped"]["provider"] = "coingecko"
    report.write_text(json.dumps(wrong_provider), encoding="utf-8")
    assert _health(report) == 1


def test_consumer_tests_run_when_yfinance_is_not_installed():
    pytest.importorskip("pandas")
    code = (
        "import sys, pytest; sys.modules['yfinance'] = None; "
        "sys.exit(pytest.main(['-q', '-p', 'no:cacheprovider', sys.argv[1], '-k', "
        "'theme_detector_grouped']))"
    )
    done = subprocess.run(
        [sys.executable, "-I", "-c", code, str(Path(__file__).resolve())],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        env={**os.environ, "PYTHONPATH": str(ROOT)},
    )
    assert done.returncode == 0, done.stdout[-800:]


def test_nonempty_invalid_payload_keeps_observed_rows_and_health_is_report_only(
    monkeypatch, tmp_path
):
    pytest.importorskip("pandas")
    frame = _frame(_raw(SINGLE))
    frame.columns = frame.columns.set_names([None, None])  # level names lost, values intact
    monkeypatch.setitem(sys.modules, "yfinance", _fake_yf(frame)[0])
    result = cli._build_yfinance_fetch()(SINGLE)
    assert result.observed_rows == len(SINGLE.response_fixture["index"])
    report = tmp_path / "yf.json"
    assert cli.main(["canary", "--provider", "yfinance", "--report", str(report)]) == 1
    entry = json.loads(report.read_text(encoding="utf-8"))["contracts"]["download-single"]
    assert entry["rows"] == 3 and entry["status"] == 200
    args = ["health", "--provider", "yfinance", "--report", str(report)]
    assert cli.main(args + ["--probe-outcome", "failure", "--probe-exit-code", "1"]) == 0


def test_unconvertible_index_still_keeps_observed_rows(monkeypatch):
    pd = pytest.importorskip("pandas")
    frame = _frame(_raw(SINGLE))
    frame.index = pd.DatetimeIndex([pd.NaT, *frame.index[1:]])  # first date unusable
    monkeypatch.setitem(sys.modules, "yfinance", _fake_yf(frame)[0])
    result = cli._build_yfinance_fetch()(SINGLE)
    assert result.extra_anomalies and result.extra_anomalies[0].code == "invalid_yfinance_payload"
    assert result.observed_rows == len(SINGLE.response_fixture["index"])


def test_summarize_reports_a_recorded_yfinance_skip_as_a_notice(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(cli, "_yfinance_importable", lambda: False)
    report = tmp_path / "yf.json"
    assert cli.main(["canary", "--provider", "yfinance", "--report", str(report)]) == 0
    capsys.readouterr()
    assert (
        cli.main(["summarize", "--provider", "yfinance", "--report", str(report), "--github"]) == 0
    )
    out = capsys.readouterr().out
    assert "yfinance_not_installed" in out and "::notice" in out
    assert "::error" not in out and "ANOMALIES" not in out
