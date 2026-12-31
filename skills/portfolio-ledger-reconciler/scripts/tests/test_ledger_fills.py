"""Checks for the recorded, offline execution replay handoff."""

from decimal import Decimal
from hashlib import sha256

import pytest
from ledger_fills import import_fills

HEADER = b"date,symbol,side,quantity,price,fees,decision_date\n"
BUY = b"2025-01-07,DEMO,buy,2,100.00000000000000000001,1E-32,2025-01-06\n"
SELL = b"2025-01-08,DEMO,sell,1,102,0,2025-01-08\n"
META = {"id": "entry", "instrument": "DEMO", "sequence": 1, "settlement_date": "2025-01-07"}


def export(base, raw=HEADER + BUY):
    (base / "fills.csv").write_bytes(raw)
    return {"path": "fills.csv", "sha256": sha256(raw).hexdigest(), "rows": [dict(META)]}


def test_export_preserves_row_identity_and_exact_amounts(tmp_path):
    spec = export(tmp_path, HEADER + BUY + SELL)
    spec["rows"].append(dict(META, id="exit", settlement_date="2025-01-09"))
    assert import_fills(tmp_path, spec) == [
        dict(
            META,
            date="2025-01-07",
            type="fill",
            side="buy",
            quantity=2,
            price=Decimal("100.00000000000000000001"),
            fees=Decimal("1E-32"),
        ),
        dict(
            spec["rows"][1],
            date="2025-01-08",
            type="fill",
            side="sell",
            quantity=1,
            price=Decimal(102),
            fees=Decimal(0),
        ),
    ]
    assert spec["rows"][0] == META


def test_no_executions(tmp_path):
    spec = export(tmp_path, HEADER)
    spec["rows"] = []
    assert import_fills(tmp_path, spec) == []


@pytest.mark.parametrize(
    "changes",
    [
        {"extra": None},
        {"sha256": "0" * 64},
        {"rows": None},
        {"rows": []},
        {"rows": [META, META]},
        {"rows": [dict(META, side="buy")]},
        {"rows": [dict(META, instrument="OTHER")]},
        {"rows": [{}]},
        {"path": "../fills.csv"},
        {"path": "/fills.csv"},
        {"path": "sub/fills.csv"},
        {"path": "absent.csv"},
        {"path": "private\\fills.csv"},
    ],
)
def test_export_requires_exact_manifest_and_row_binding(tmp_path, changes):
    with pytest.raises(ValueError):
        import_fills(tmp_path, {**export(tmp_path), **changes})


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        HEADER.upper() + BUY,
        HEADER + BUY + b"\n",
        HEADER + b"\xff",
        HEADER + b'"unfinished',
        HEADER + b"short\n",
        HEADER + SELL.replace(b"sell", b"SELL"),
        HEADER + SELL.replace(b",1,", b",1.0,"),
        HEADER + SELL.replace(b",1,", b",0,"),
        HEADER + SELL.replace(b"102", b"-1"),
        HEADER + SELL.replace(b"102", b"0"),
        HEADER + SELL.replace(b"102", b"NaN"),
        HEADER + SELL.replace(b",0,", b",,"),
        HEADER + SELL.replace(b",0,", b",-1,"),
        HEADER + SELL.replace(b",0,", b",inf,"),
        HEADER + BUY.replace(b"2025-01-06", b"2025-01-08"),
        HEADER + BUY.replace(b"2025-01-06", b"20250106"),
        HEADER + BUY.replace(b"2025-01-07", b"private-date"),
    ],
)
def test_reject_malformed_csv_even_with_correct_digest(tmp_path, raw):
    with pytest.raises(ValueError) as err:
        import_fills(tmp_path, export(tmp_path, raw))
    assert "private-date" not in str(err.value)


def test_reject_links_directories_and_oversize_inputs(tmp_path):
    spec = export(tmp_path)
    (tmp_path / "link.csv").symlink_to(tmp_path / "fills.csv")
    (tmp_path / "folder").mkdir()
    for name in ("link.csv", "folder"):
        with pytest.raises(ValueError, match="regular"):
            import_fills(tmp_path, dict(spec, path=name))
    with pytest.raises(ValueError, match="50000"):
        import_fills(tmp_path, dict(spec, rows=[META] * 50_001))
    with (tmp_path / "fills.csv").open("wb") as handle:
        handle.truncate(16 * 1024**2 + 1)
    with pytest.raises(ValueError, match="16 MiB"):
        import_fills(tmp_path, spec)
