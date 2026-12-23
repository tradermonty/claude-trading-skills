import json
from pathlib import Path

import pytest

from scripts.evaluation_coverage import build_evaluation_coverage
from scripts.export_market_observations import contract, main

EARLY = "2026-01-05T21:10:00Z"
LATE = "2026-01-05T22:00:00Z"
QUALITY = {"available_count": 5, "total_components": 5}


@pytest.fixture
def pair(tmp_path):
    def make(name="a", ratio=0.42, observed=EARLY, change=None):
        paths = []
        for component, key in [("breadth_level_trend", "current_8ma"), ("market_breadth", "ratio")]:
            data = {
                "data_provenance": contract.build_provenance(
                    provider="fixture",
                    endpoint="fixture.csv",
                    retrieved_at="2026-01-05T21:05:00Z",
                    as_of="2026-01-05",
                    run_id=name,
                ),
                "evaluation_coverage": build_evaluation_coverage({"a": None}),
                "components": {
                    component: {key: ratio, "data_available": True, "date": "2026-01-05"}
                },
                "composite": {"composite_score": 64, "data_quality": dict(QUALITY)},
                "metadata": {"generated_at": "2026-01-05 13:06:00"},
            }
            if key == "ratio":
                data["metadata"]["latest_data_date"] = "2026-01-05"
            else:
                data["metadata"]["data_freshness"] = {"latest_date": "2026-01-05"}
            if change and key == "ratio":
                change(data)
            path = tmp_path / (name + key + ".json")
            path.write_text(json.dumps(data))
            paths.append(str(path))
        return ["--pair", observed, *paths]

    return make


def test_revision_and_dedup(pair, capsys):
    a = pair()
    b = pair("b", 0.55, LATE)
    main(a + b)
    export = capsys.readouterr().out
    assert len(export.splitlines()) == 8
    main(b + a + a)
    assert capsys.readouterr().out == export
    main(b + a + ["--as-of", "2026-01-05T16:10:00-05:00"])
    rows = [json.loads(s) for s in capsys.readouterr().out.splitlines()]
    assert len(rows) == 4
    assert {r["value"] for r in rows} == {0.42, 64}
    assert all(r["provider_published_at"] is None for r in rows)
    main(a + b + ["--as-of", LATE])
    assert len(capsys.readouterr().out.splitlines()) == 8


@pytest.mark.parametrize("observed", [LATE, "unknown", "2026-01-05T21:01:00Z"])
def test_late_or_unproven_availability(pair, capsys, observed):
    main(pair(observed=observed) + ["--as-of", EARLY])
    assert not capsys.readouterr().out


@pytest.mark.parametrize(
    ("change", "flag"),
    [
        (lambda d: d.pop("data_provenance"), "unverified_input"),
        (lambda d: d["data_provenance"].update(run_id="other"), "mixed_run"),
        (lambda d: d["data_provenance"].update(as_of="2025-12-10"), "stale_session"),
        (
            lambda d: d.update(
                evaluation_coverage=build_evaluation_coverage({"a": None, "b": "missing"})
            ),
            "incomplete_coverage",
        ),
        (lambda d: d["evaluation_coverage"].update(evaluated=2), "invalid_coverage"),
        (lambda d: d.pop("evaluation_coverage"), "invalid_coverage"),
    ],
)
def test_audit_only(pair, capsys, change, flag):
    args = pair(change=change)
    main(args)
    rows = [json.loads(s) for s in capsys.readouterr().out.splitlines()]
    assert len(rows) == 4 and all(flag in r["flags"] for r in rows)
    main(args + ["--as-of", LATE])
    assert not capsys.readouterr().out


@pytest.mark.parametrize("value", [None, False, float("nan"), 1.2])
def test_missing_ratio_is_not_zero(pair, capsys, value):
    main(pair(change=lambda d: d["components"]["market_breadth"].update(ratio=value)))
    rows = [json.loads(s) for s in capsys.readouterr().out.splitlines()]
    row = next(r for r in rows if r["metric"] == "uptrend_ratio")
    assert row["value"] is None and row["missing_reason"]


def test_naive_cutoff_rejected(pair):
    with pytest.raises(SystemExit):
        main(pair() + ["--as-of", "2026-01-05T22:00:00"])


def test_swapped_reports(pair, capsys):
    opt, time, a, b = pair()
    main([opt, time, b, a, "--as-of", LATE])
    assert not capsys.readouterr().out


def test_stale_at_query_and_valid_zero(pair, capsys):
    args = pair(ratio=0)
    main(args + ["--as-of", "2026-01-10T12:00:00Z"])
    assert not capsys.readouterr().out
    main(args + ["--as-of", EARLY])
    rows = [json.loads(s) for s in capsys.readouterr().out.splitlines()]
    assert [r["value"] for r in rows if r["unit"] == "fraction"] == [0, 0]


def test_known_generation_after_receipt(pair, capsys):
    args = pair(change=lambda d: d["metadata"].update(generated_at=LATE))
    main(args + ["--as-of", EARLY])
    assert not capsys.readouterr().out


def test_different_session(pair, capsys):
    args = pair(change=lambda d: d["data_provenance"].update(as_of="2026-01-04"))
    main(args)
    assert "session_mismatch" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("index", "section", "field", "flag"),
    [
        (2, "breadth_level_trend", "date", "session_mismatch"),
        (3, "market_breadth", "date", "session_mismatch"),
        (2, "data_freshness", "latest_date", "session_mismatch"),
        (3, "metadata", "latest_data_date", "session_mismatch"),
        (3, "components", "breadth_level_trend", "unverified_input"),
        (2, "components", "breadth_level_trend", "unverified_input"),
    ],
)
def test_inconsistent_report_is_audit_only(pair, capsys, index, section, field, flag):
    args = pair()
    path = Path(args[index])
    report = json.loads(path.read_text())
    targets = {
        **report["components"],
        "data_freshness": report["metadata"].setdefault("data_freshness", {}),
        "metadata": report["metadata"],
        "components": report["components"],
    }
    targets[section][field] = "2026-01-06"
    path.write_text(json.dumps(report))
    main(args + ["--as-of", EARLY])
    assert not capsys.readouterr().out
    main(args)
    rows = [json.loads(s) for s in capsys.readouterr().out.splitlines()]
    assert len(rows) == 4 and all(flag in row["flags"] for row in rows)


def test_duplicate_json_keys_cannot_hide_late_retrieval(pair, capsys):
    args = pair()
    path = Path(args[3])
    path.write_text(
        path.read_text().replace(
            '"retrieved_at":', '"retrieved_at": "2026-01-05T22:00:00Z", "retrieved_at":'
        )
    )
    with pytest.raises(SystemExit):
        main(args + ["--as-of", EARLY])
    assert not capsys.readouterr().out


def rows_of(capsys):
    return {r["metric"]: r for r in map(json.loads, capsys.readouterr().out.splitlines())}


def edit(path, change):
    report = json.loads(Path(path).read_text())
    change(report)
    Path(path).write_text(json.dumps(report))


@pytest.mark.parametrize(
    ("quality", "flag"),
    [
        ({"available_count": 1, "total_components": 5}, "partial_composite"),
        (None, "composite_quality_unknown"),
        ({"available_count": "5", "total_components": 5}, "composite_quality_unknown"),
        ({"available_count": 6, "total_components": 5}, "composite_quality_unknown"),
        ({"available_count": True, "total_components": True}, "composite_quality_unknown"),
        ({"available_count": 5.0, "total_components": 5}, "composite_quality_unknown"),
    ],
)
def test_composite_from_neutral_defaults_is_audit_only(pair, capsys, quality, flag):
    def change(d):
        if quality is None:
            d["composite"].pop("data_quality")
        else:
            d["composite"]["data_quality"] = quality

    args = pair(change=change)
    main(args)
    rows = rows_of(capsys)
    composite = rows["uptrend_composite"]
    assert composite["value"] == 64 and flag in composite["flags"]
    assert composite["available_at"] is None
    assert all(
        rows[m]["flags"] == [] for m in ("uptrend_ratio", "breadth_8ma", "breadth_composite")
    )
    main(args + ["--as-of", LATE])
    assert sorted(rows_of(capsys)) == ["breadth_8ma", "breadth_composite", "uptrend_ratio"]


def test_zero_total_composite_is_missing(pair, capsys):
    quality = {"available_count": 0, "total_components": 0}
    main(pair(change=lambda d: d["composite"].update(data_quality=quality)))
    row = rows_of(capsys)["uptrend_composite"]
    assert row["value"] is None and row["missing_reason"] == "no_components_available"


def test_no_component_composite_is_missing(pair, capsys):
    args = pair()
    edit(
        args[2],
        lambda d: d["composite"].update(
            composite_score=50.0, data_quality={"available_count": 0, "total_components": 6}
        ),
    )
    main(args + ["--as-of", LATE])
    row = rows_of(capsys)["breadth_composite"]
    assert row["value"] is None and row["missing_reason"] == "no_components_available"


@pytest.mark.parametrize("cutoff", ["0001-01-01T00:00:00+05:00", "9999-12-31T23:59:59-05:00"])
def test_out_of_range_cutoff_is_a_usage_error(pair, capsys, cutoff):
    with pytest.raises(SystemExit) as exc:
        main(pair() + ["--as-of", cutoff])
    assert exc.value.code == 2
    assert "Traceback" not in capsys.readouterr().err
