"""Reject ambiguous schedules, undeclared replays and untrusted series before analysis."""

import hashlib
import json

import pytest
import start_date_risk as cli


def reject(path, manifest, error):
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match=error):
        cli.analyze(path)


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("schema", "unknown", "unsupported schema"),
        ("extra", 1, "manifest fields"),
        ("calendar", ["2019-01-31"] * 2, "calendar must be unique"),
        ("as_of", "2021-01-31", "calendar must cover"),
        ("as_of", "2019-02-28", "after cutoff"),
        ("starts", ["2019-02-27"], "outside calendar"),
        ("starts", ["2019-02-28", "2019-01-31"], "starts must be unique"),
        ("horizons_months", [3, 3], "horizons must be unique"),
        ("horizons_months", [True], "invalid month horizon"),
        ("horizons_months", [0], "invalid month horizon"),
        ("currency", "usd", "invalid currency"),
        ("capital", 0, "positive"),
        ("capital", True, "numeric monetary amount"),
        ("capital", float("nan"), "non-finite JSON"),
        ("scenarios", [], "expected 1 to 10 scenarios"),
    ],
)
def test_invalid_manifest(sample, field, value, error):
    path, manifest = sample()
    manifest[field] = value
    reject(path, manifest, error)


def test_only_one_start_in_each_month(sample):
    path, manifest = sample()
    manifest["calendar"] = ["2019-01-30", *manifest["calendar"]]
    manifest["starts"].insert(0, "2019-01-30")
    reject(path, manifest, "one start per month")


@pytest.mark.parametrize(
    ("changes", "error"),
    [
        ({"dates": []}, "explicit charge dates"),
        ({"dates": ["2019-02-01"]}, "fee outside calendar"),
        ({"dates": ["2019-02-28"] * 2}, "fee dates must be unique"),
        ({"amount": -1}, "invalid monetary amount"),
        ({"included": 1}, "declare whether"),
    ],
)
def test_invalid_fee(sample, changes, error):
    path, manifest = sample()
    manifest["fixed_fee"].update(changes)
    reject(path, manifest, error)


@pytest.mark.parametrize(
    ("changes", "error"),
    [
        ({"id": "flat|other"}, "invalid scenario id"),
        ({"mode": "combined"}, "unknown scenario mode"),
        ({"mode": "new_account"}, "new account fields"),
        ({"replays": []}, "history fields"),
    ],
)
def test_invalid_scenario(sample, changes, error):
    path, manifest = sample()
    manifest["scenarios"][0].update(changes)
    reject(path, manifest, error)


def test_duplicate_scenario_id(sample):
    path, manifest = sample()
    manifest["scenarios"].append({"id": "flat", "mode": "new_account", "replays": []})
    reject(path, manifest, "duplicate scenario id")


@pytest.mark.parametrize(
    ("changes", "error"),
    [
        ({"value_column": ["nav", "net_return"]}, "select exactly one"),
        ({"anchor": "2019-01-30"}, "invalid series anchor"),
        ({"flow_adjusted": False}, "flow-adjusted"),
        ({"sha256": "0" * 64}, "hash mismatch"),
        ({"path": "../flat.csv"}, "invalid series path"),
        ({"path": "/flat.csv"}, "invalid series path"),
        ({"path": "https://example.org/flat.csv"}, "invalid series path"),
        ({"path": "absent.csv"}, "regular local file"),
    ],
)
def test_invalid_series(sample, changes, error):
    path, manifest = sample()
    manifest["scenarios"][0]["series"].update(changes)
    reject(path, manifest, error)


@pytest.mark.parametrize("directory", [False, True])
def test_reject_series_symlinks_before_publish(sample, directory, capsys):
    path, manifest = sample()
    link = path.parent / "link"
    link.symlink_to(
        path.parent if directory else path.parent / "flat.csv", target_is_directory=directory
    )
    manifest["scenarios"][0]["series"]["path"] = "link/flat.csv" if directory else "link"
    path.write_text(json.dumps(manifest))
    out = path.parent / "reports"
    assert cli.main(["--manifest", str(path), "--output-dir", str(out)]) == 2
    assert "symlink" in capsys.readouterr().err
    assert not out.exists()


@pytest.mark.parametrize(
    ("column", "csv", "error"),
    [
        ("nav", "date,nav,nav", "duplicate CSV columns"),
        ("nav", "date,net_return", "missing or duplicate CSV columns"),
        ("nav", "date,nav\n2019-01-31,100,1", "row width"),
        ("nav", "date,nav\n2019-01-31,1\n2019-01-31,2", "dates must increase"),
        ("nav", "date,nav\n2019-01-31,1\n2019-02-01,2", "outside calendar"),
        ("nav", "date,nav\n2019-02-28,1", "positive NAV"),
        ("nav", "date,nav\n2019-01-31,-1", "NAV below zero"),
        ("nav", "date,nav\n2019-01-31,NaN", "finite decimal"),
        ("nav", "date,nav\n2019-01-31,1e99", "out of range"),
        ("net_return", "date,net_return\n2019-01-31,0", "anchor must be empty"),
        ("net_return", "date,net_return\n2019-02-28,-1.01", "return below"),
        ("net_return", "date,net_return\n2019-02-28,", "finite decimal"),
    ],
)
def test_invalid_csv_with_matching_digest(sample, column, csv, error):
    path, manifest = sample()
    series = manifest["scenarios"][0]["series"]
    raw = csv.encode()
    (path.parent / series["path"]).write_bytes(raw)
    series.update(value_column=column, sha256=hashlib.sha256(raw).hexdigest())
    reject(path, manifest, error)


@pytest.mark.parametrize(
    ("changes", "error"),
    [
        ({"start": "2019-03-31"}, "unexpected or duplicate replay"),
        ({"start": "2019-02-28"}, "own start date"),
        ({"opening_capital": 999}, "opening capital mismatch"),
        ({"positions": " "}, "declare replay positions"),
        ({"funding": None}, "declare replay funding"),
        ({"execution": ""}, "declare replay execution"),
        ({"extra": 1}, "replay fields"),
    ],
)
def test_invalid_replay(sample, changes, error):
    path, manifest = sample()
    replay = {
        "start": manifest["starts"][0],
        "opening_capital": manifest["capital"],
        "positions": "Cash only",
        "funding": "No deposits",
        "execution": "No fills",
        "series": manifest["scenarios"][0]["series"],
    }
    replay.update(changes)
    manifest["scenarios"] = [{"id": "fresh", "mode": "new_account", "replays": [replay]}]
    reject(path, manifest, error)
