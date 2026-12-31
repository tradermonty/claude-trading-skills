"""Offline comparisons using fictional panels and the existing single-panel gate."""

from __future__ import annotations

import json

import check_research_panel as gate
import compare_research_panels as comparison
import pytest
from panel_builder import IDS, OBS_FIELDS, SESSIONS, clean_spec, write_panel

FIELDS = OBS_FIELDS + ["symbol", "raw_close", "split_factor", "dividend_amount", "dividend_ex_date"]


def snapshot(provider="North", upstream="Common Feed"):
    spec = clean_spec()
    spec["manifest"]["source"].update(
        provider=provider, upstream=upstream, calendar="Synthetic", currency="USD"
    )
    for row in spec["observations"]:
        if row["security_id"] == IDS[0]:
            row["symbol"] = "OLD" if row["date"] < SESSIONS[2] else "NEW"
        else:
            row["symbol"] = spec["master"][IDS.index(row["security_id"])]["symbol"]
        row["raw_close"] = "21.00"
    return spec


def save(tmp_path, *specs, fields=FIELDS):
    return [write_panel(tmp_path / str(i), s, obs_fields=fields) for i, s in enumerate(specs)]


def test_three_way_comparison_preserves_hashes_and_dated_labels(tmp_path):
    a, b, c = snapshot(), snapshot("South", " COMMON FEED "), snapshot("East", None)
    b["observations"][0]["close"] = "10.51"
    c["manifest"]["universe"]["membership_kind"] = "fixed_basket"
    paths = save(tmp_path, a, b, c)
    report = comparison.compare_panels(paths, abs_tol="0.01")
    assert report["provider_verification"]["performed"] is False
    assert len(report["pairs"]) == 3
    ab, ac, bc = report["pairs"]
    assert ab["upstream"] == "shared" and ac["upstream"] == bc["upstream"] == "unknown"
    assert not ab["independent_corroboration"]
    assert ab["coverage"]["union_keys"] == ab["coverage"]["aligned_observations"] == 18
    assert ab["fields"]["adjusted_close"]["within_tolerance"] == 1
    assert ab["fields"]["adjusted_close"]["exact"] == 17
    assert not ab["discrepancies"] and ab["first_divergence"] is None
    for path, entry in zip(paths, report["snapshots"]):
        baseline = gate.run_check(path)
        for key in ("gate_flags", "check_hash", "inputs", "status"):
            assert entry[key] == baseline[key]
    assert report["snapshots"][2]["gate_flags"] == ["survivorship_unchecked"]


def test_union_roster_actions_and_delisted_security(tmp_path):
    a, b = snapshot(), snapshot("South")
    b["membership"][1]["start_date"] = SESSIONS[1]
    a["observations"][4]["split_factor"] = "2"
    for spec, day in ((a, SESSIONS[2]), (b, SESSIONS[3])):
        spec["observations"][8].update(dividend_amount="0.30", dividend_ex_date=day)
    b["master"].pop()
    b["membership"].pop()
    b["observations"] = [r for r in b["observations"] if r["security_id"] != IDS[3]]
    report = comparison.compare_panels(save(tmp_path, a, b))
    pair = report["pairs"][0]
    assert pair["coverage"]["union_keys"] == 18
    assert pair["coverage"]["aligned_observations"] == 15
    assert pair["first_divergence"]["date"] == SESSIONS[0]
    assert pair["affected_sessions"] == SESSIONS[:3]
    rows = pair["discrepancies"]
    assert {(r["kind"], r["field"]) for r in rows} >= {
        ("different", "membership"),
        ("missing", "split_factor"),
        ("different", "dividend_ex_date"),
        ("unmatched_security", "security_id"),
        ("missing", "terminal_outcome"),
    }
    assert all(r["security_id"] == IDS[3] for r in rows if r["kind"] == "unmatched_security")


def test_duplicate_ambiguous_and_jointly_missing_are_distinct(tmp_path):
    a, b = snapshot(), snapshot("South")
    a["observations"].append(dict(a["observations"][0], split_factor="3"))
    b["master"].append(dict(b["master"][1], symbol="OTHER"))
    for spec in (a, b):
        spec["observations"].pop(2)
    report = comparison.compare_panels(save(tmp_path, a, b))
    pair = report["pairs"][0]
    assert report["status"] == "INSUFFICIENT_DATA"
    assert pair["key_issues"] == {
        "duplicate_observation": 1,
        "ambiguous_identity": 5,
        "missing_observation": 1,
    }
    assert pair["coverage"]["union_keys"] == 18
    assert pair["fields"]["adjusted_close"] == {"eligible": 11, "exact": 11}
    assert all("absolute_difference" not in r for r in pair["discrepancies"])


def test_period_and_roster_boundaries(tmp_path):
    a, b = snapshot(), snapshot("South")
    a["membership"][-1]["end_date"] = SESSIONS[3]
    a["master"].append(dict(a["master"][-1], security_id="OUTSIDE", delisting_date=SESSIONS[0]))
    pair = comparison.compare_panels(save(tmp_path, a, b))["pairs"][0]
    assert [(r["date"], r["field"]) for r in pair["discrepancies"]] == [(SESSIONS[3], "membership")]
    assert not pair["key_issues"]
    a["manifest"]["period"]["end"] = SESSIONS[1]
    pair = comparison.compare_panels(save(tmp_path, a, b))["pairs"][0]
    assert pair["coverage"]["common_sessions"] == 2
    assert pair["key_issues"]["unmatched_session"] == 10
    assert pair["fields"]["terminal_outcome"] == {"eligible": 1, "missing": 1}


@pytest.mark.parametrize("currency", ["EUR", "GBp", None, "XXX", "UNK"])
def test_monetary_values_need_compatible_currency(tmp_path, currency):
    a, b = snapshot(), snapshot("South")
    a["manifest"]["source"]["currency"] = "GBP"
    b["manifest"]["source"]["currency"] = currency
    for spec in (a, b):
        spec["observations"][0].update(dividend_amount="1.23", split_factor="2")
    pair = comparison.compare_panels(save(tmp_path, a, b))["pairs"][0]
    assert {"adjusted_open", "raw_close", "dividend_amount"} <= set(pair["incompatible_fields"])
    assert pair["fields"]["split_factor"]["exact"] == 1
    assert pair["fields"]["dividend_ex_date"]["missing"] == 1
    assert not pair["largest_differences"]


def test_raw_and_adjusted_prices_require_matching_bases(tmp_path):
    a, b = snapshot(), snapshot("South")
    b["manifest"]["corporate_actions"].update(
        price_adjustment="raw", total_return=False, adjusted_close_basis="split_adjusted"
    )
    for row in b["observations"]:
        row.update(adjusted_close="9.75", close="10.50")
    for row in a["observations"]:
        row["raw_close"] = "10.50"
    paths = save(tmp_path, a, b, fields=FIELDS + ["adjusted_close"])
    pair = comparison.compare_panels(paths)["pairs"][0]
    assert pair["fields"]["adjusted_close"]["incompatible_basis"] == 18
    assert pair["fields"]["raw_close"]["exact"] == 18
    assert not pair["discrepancies"]
    b["manifest"]["corporate_actions"]["adjusted_close_basis"] = "split_and_dividend_adjusted"
    paths = save(tmp_path, a, b, fields=FIELDS + ["adjusted_close"])
    pair = comparison.compare_panels(paths)["pairs"][0]
    assert pair["fields"]["adjusted_close"]["different"] == 18
    assert pair["largest_differences"]["adjusted_close"]["absolute_difference"] == "0.75"


def test_tolerance_units_order_and_dated_context(tmp_path):
    a, b = snapshot(), snapshot("South")
    a["observations"][0]["split_factor"] = "2.00"
    b["observations"][0]["split_factor"] = "2.01"
    b["observations"][4]["raw_close"] = "21.02"
    b["observations"][8]["close"] = "10.60"
    b["observations"][12]["close"] = "10.80"
    b["master"][-1]["terminal_outcome"] = "0.06"
    b["observations"].reverse()
    paths = save(tmp_path, a, b)
    pair = comparison.compare_panels(paths, abs_tol="0.01", rel_tol="0.001")["pairs"][0]
    assert pair["fields"]["raw_close"]["within_tolerance"] == 1
    assert pair["fields"]["terminal_outcome"]["different"] == 1
    assert pair["first_divergence"]["field"] == "split_factor"
    assert pair["first_divergence"]["context"][0]["symbol"] == "OLD"
    largest = pair["largest_differences"]["adjusted_close"]
    assert largest["absolute_difference"] == "0.30"
    assert largest["context"][1] == {"symbol": "NEW", "available_at": f"{SESSIONS[3]}T22:00:00Z"}
    assert pair["affected_sessions"] == [SESSIONS[0], SESSIONS[2], SESSIONS[3]]


def test_cli_outputs_and_identity(tmp_path):
    a, b = snapshot(), snapshot("South", "Other feed")
    b["observations"][0]["close"] = "10.75"
    paths = save(tmp_path, a, b)
    out = tmp_path / "out"
    args = ["--manifest", str(paths[0]), "--manifest", str(paths[1]), "--output-dir", str(out)]
    assert comparison.main(args) == 0
    (path,) = out.glob("*.json")
    data = path.read_bytes()
    doc = json.loads(data)
    assert doc["comparison_hash"][:12] in path.name
    assert doc["pairs"][0]["upstream"] == "distinct_declared"
    assert "18/18" in path.with_suffix(".md").read_text()
    assert comparison.main(args) == 0 and path.read_bytes() == data
    assert comparison.main([*args, "--abs-tol", "0.25"]) == 0
    assert len(list(out.glob("*.json"))) == 2
    (paths[0].parent / "observations.csv").unlink()
    assert comparison.main(args) == 1
    assert comparison.main(args[:2]) == 2


@pytest.mark.parametrize("bad", ["-1", "NaN", "inf", "1_0", "1e-999999999999999999999"])
def test_reject_invalid_tolerances_and_action_values(tmp_path, bad):
    a, b = snapshot(), snapshot("South")
    a["observations"][0]["split_factor"] = bad
    b["observations"][0]["split_factor"] = "2"
    paths = save(tmp_path, a, b)
    with pytest.raises(gate.PanelInputError):
        comparison.compare_panels(paths, rel_tol=bad)
    pair = comparison.compare_panels(paths)["pairs"][0]
    assert pair["fields"]["split_factor"]["invalid"] == 1


def test_missing_basis_suppresses_price_claims_and_unavailable_actions(tmp_path):
    paths = save(tmp_path, clean_spec(), clean_spec(), fields=OBS_FIELDS)
    report = comparison.compare_panels(paths)
    pair = report["pairs"][0]
    assert not pair["discrepancies"]
    assert pair["upstream"] == "unknown"
    assert pair["fields"]["split_factor"]["unavailable"] == 18
    assert pair["fields"]["raw_close"]["unavailable"] == 18
    assert pair["fields"]["adjusted_close"] == {"eligible": 18, "incompatible_basis": 18}
    assert "Incompatible basis" in comparison.render_markdown(report)


def test_dividend_amounts_dates_and_terminal_events(tmp_path):
    a, b = snapshot(), snapshot("South")
    a["observations"][1].update(dividend_amount="0.30", dividend_ex_date=SESSIONS[0])
    b["observations"][1].update(dividend_amount="0.45", dividend_ex_date="2026-02-30")
    b["master"][-1]["delisting_date"] = SESSIONS[1]
    pair = comparison.compare_panels(save(tmp_path, a, b))["pairs"][0]
    assert pair["fields"]["dividend_ex_date"]["invalid"] == 1
    assert pair["largest_differences"]["dividend_amount"]["absolute_difference"] == "0.15"
    assert pair["fields"]["terminal_outcome"]["unmatched_event"] == 1
    assert "terminal_outcome" not in pair["largest_differences"]


def test_disjoint_sessions_and_missing_declarations(tmp_path):
    a, b = snapshot(), snapshot("South")
    a["manifest"]["period"]["end"] = SESSIONS[1]
    b["manifest"]["period"]["start"] = SESSIONS[2]
    report = comparison.compare_panels(save(tmp_path, a, b))
    assert report["status"] == "INSUFFICIENT_DATA"
    assert report["pairs"][0]["coverage"]["aligned_observations"] == 0
    assert "unmatched_session" in comparison.render_markdown(report)
    del a["manifest"]["source"]["provider"]
    with pytest.raises(gate.PanelInputError):
        comparison.compare_panels(save(tmp_path, a, b))


def test_membership_exit_before_later_delisting_preserves_outcome(tmp_path):
    a, b, c = snapshot(), snapshot("South"), snapshot("East")
    for spec in (a, b):
        spec["master"][-1].update(delisting_date="2026-03-09", terminal_outcome="continues_trading")
        last = spec["observations"][11]
        for day in SESSIONS[3:]:
            spec["observations"].append(dict(last, date=day, available_at=f"{day}T22:00:00Z"))
    report = comparison.compare_panels(save(tmp_path, a, b, c))
    assert not any(s["blocking_reasons"] for s in report["snapshots"])
    ab, ac, _ = report["pairs"]
    assert ab["first_divergence"] is None
    assert ab["affected_sessions"] == []
    assert ab["fields"]["terminal_outcome"] == {"eligible": 1, "exact": 1}
    assert ac["fields"]["terminal_outcome"] == {"eligible": 1, "unmatched_event": 1}


@pytest.mark.parametrize("reverse", [False, True])
def test_mixed_primary_bases_distinguish_missing_extra_closes(tmp_path, reverse):
    a, b = snapshot(), snapshot("South")
    b["manifest"]["corporate_actions"].update(
        price_adjustment="raw",
        total_return=False,
        adjusted_close_basis="split_and_dividend_adjusted",
    )
    paths = save(tmp_path, a, b, fields=OBS_FIELDS)
    pair = comparison.compare_panels(paths[::-1] if reverse else paths)["pairs"][0]
    for prefix in ("raw", "adjusted"):
        assert pair["fields"][f"{prefix}_close"] == {"eligible": 18, "missing": 18}
        assert f"{prefix}_close" not in pair["incompatible_fields"]
        for field in ("open", "high", "low"):
            assert pair["fields"][f"{prefix}_{field}"] == {"eligible": 18, "incompatible_basis": 18}
    assert len(pair["discrepancies"]) == 36

    # A raw panel with no declared adjusted basis still cannot corroborate adjusted prices.
    del b["manifest"]["corporate_actions"]["adjusted_close_basis"]
    pair = comparison.compare_panels(save(tmp_path, a, b, fields=OBS_FIELDS))["pairs"][0]
    assert pair["fields"]["adjusted_close"]["incompatible_basis"] == 18
    assert pair["fields"]["raw_close"]["missing"] == 18
