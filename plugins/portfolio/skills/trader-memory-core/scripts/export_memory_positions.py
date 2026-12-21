#!/usr/bin/env python3
"""Export a frozen trader-memory state for read-only equity reconciliation."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import thesis_store as store
import yaml


class ExportError(ValueError):
    """A fixed, safe diagnostic that does not disclose thesis or account data."""


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ExportError("Duplicate key in input")
    return result


class _ThesisLoader(yaml.SafeLoader):
    """Keep the store's YAML types, but reject ambiguous keys and lossy shares."""

    def construct_mapping(self, node, deep=False):
        pairs = self.construct_pairs(node, deep=deep)
        for (key, value), (_, raw) in zip(pairs, node.value):
            if key in ("shares", "shares_remaining", "shares_sold") and type(value) in (float, int):
                if Decimal(raw.value) != Decimal(str(value)):
                    raise ExportError("Share count cannot be represented exactly by the store")
        return _unique(pairs)


def _read(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise ExportError("Expected an existing regular input file")
    return path.read_text(encoding="utf-8")


def _capture(state_dir: Path) -> dict[str, str]:
    # Never create even a .lock file in a saved snapshot. Iterate the directory
    # itself so a failed listing cannot masquerade as an empty account.
    files = {store.INDEX_FILE: _read(state_dir / store.INDEX_FILE)}
    for path in state_dir.iterdir():
        if path.suffix.lower() in (".yaml", ".yml"):
            if not path.match("th_*.yaml"):
                raise ExportError("Unexpected YAML file in thesis directory")
            files[path.name] = _read(path)
    return files


def _theses(files: dict[str, str], cutoff: datetime):
    index = json.loads(files[store.INDEX_FILE], object_pairs_hook=_unique)
    if (
        not isinstance(index, dict)
        or type(index.get("version")) is not int
        or index["version"] != 1
        or not isinstance(index.get("theses"), dict)
    ):
        raise ExportError("Invalid memory index")
    entries = index["theses"]
    if {f"{tid}.yaml" for tid in entries} != files.keys() - {store.INDEX_FILE}:
        raise ExportError("Index and thesis files differ")
    for tid, entry in entries.items():
        # Use only captured files. Never interpret an untrusted index ID as a path.
        loader = _ThesisLoader(files[f"{tid}.yaml"])
        try:
            thesis = loader.get_single_data()
        finally:
            loader.dispose()
        # thesis_store loads these two functions from fragments at runtime.
        store.validate_thesis(thesis, persisted=True)  # type: ignore[attr-defined]
        projection = store._project_index_fields(thesis)  # type: ignore[attr-defined]
        if thesis["thesis_id"] != tid or projection != entry:
            raise ExportError("Thesis identity or index fields disagree")
        dates = [thesis["created_at"], thesis["updated_at"]]
        dates.extend(event["at"] for event in thesis["status_history"])
        for section in ("entry", "exit"):
            if actual := thesis.get(section, {}).get("actual_date"):
                dates.append(actual)
        if any(store._parse_dt(stamp) > cutoff for stamp in dates):
            raise ExportError("Memory contains changes after the capture instant")
        if thesis["status"] in ("ACTIVE", "PARTIALLY_CLOSED"):
            yield thesis


def _validate_trim_history(thesis: dict) -> None:
    """Verify the open equity balance against the store's ordered trim ledger."""
    position = thesis["position"]
    expected = position["shares"]
    for event in thesis["status_history"]:
        if event["status"] != "PARTIALLY_CLOSED":
            if "shares_sold" in event:
                raise ExportError("Unexpected sale in open equity history")
            continue
        sold = event.get("shares_sold")
        if type(sold) not in (int, float) or not 0 < sold <= expected:
            raise ExportError("Missing or invalid equity trim quantity")
        # Match thesis_store.trim(): the rounded balance feeds the next sale.
        expected = round(expected - sold, 8)
    if expected != position["shares_remaining"]:
        raise ExportError("Remaining shares disagree with equity trim history")


def _position(thesis: dict) -> dict:
    position = thesis.get("position") or {}
    # Keep futures identification consistent with the store's validation fragment.
    futures = store._is_futures(thesis)  # type: ignore[attr-defined]
    if futures or any(
        position.get(field) is not None
        for field in ("quantity", "quantity_remaining", "contract_symbol", "contract_spec")
    ):
        raise ExportError("Only long equity positions are supported")
    symbol = thesis["ticker"].strip()
    if not symbol.isascii() or not re.fullmatch(r"[A-Z0-9][A-Z0-9.-]{0,23}", symbol.upper()):
        raise ExportError("Invalid equity symbol")
    # The store accepts legacy records without remaining shares. A reconciliation
    # cannot infer that no partial sale occurred.
    remaining = position.get("shares_remaining")
    if type(remaining) not in (int, float) or position.get("shares") is None:
        raise ExportError("Both original and remaining equity shares are required")
    _validate_trim_history(thesis)
    quantity = Decimal(str(remaining))
    if not quantity.is_finite() or not Decimal("1e-12") <= quantity <= Decimal("1e12"):
        raise ExportError("Remaining shares outside the reconciliation range")
    text = format(quantity, "f")
    return {
        "symbol": symbol.upper(),
        "asset_type": "equity",
        "direction": "LONG",
        "quantity": text.rstrip("0").rstrip(".") if "." in text else text,
    }


def snapshot(
    state_dir: Path, account_map: Path, account_scope: str, as_of: str, *, complete: bool = False
) -> dict:
    """Verify the complete open set against an operator-supplied, single-account map."""
    if complete is not True or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", account_scope):
        raise ExportError("Confirm completeness and provide a non-sensitive account alias")
    cutoff = datetime.fromisoformat(as_of.replace("Z", "+00:00"))
    if cutoff.utcoffset() is None:
        raise ExportError("Capture instant requires a timezone")
    mapping = _read(account_map)
    accounts = json.loads(mapping, object_pairs_hook=_unique)
    if not isinstance(accounts, dict) or any(scope != account_scope for scope in accounts.values()):
        raise ExportError("Every open thesis must belong to the selected account")
    files = _capture(state_dir)
    holdings = {}
    open_ids = set()
    for thesis in _theses(files, cutoff):
        open_ids.add(thesis["thesis_id"])
        row = _position(thesis)
        if row["symbol"] in holdings:
            raise ExportError("Duplicate equity symbol. Resolve lots manually")
        holdings[row["symbol"]] = row
    if open_ids != accounts.keys():
        raise ExportError("Account map must cover exactly all open thesis IDs")
    if files != _capture(state_dir) or mapping != _read(account_map):
        raise ExportError("Inputs changed during export. Freeze both views and recapture")
    return {
        "schema_version": 1,
        "account_scope": account_scope,
        "as_of": cutoff.astimezone(timezone.utc).isoformat(),
        "complete": True,
        "positions": [holdings[symbol] for symbol in sorted(holdings)],
    }


def _publish(path: Path, state_dir: Path, encoded: str) -> None:
    """Atomically publish a new file outside the store, like the broker adapter."""
    if state_dir.resolve() in path.resolve().parents:
        raise ExportError("Choose an output outside the memory directory")
    staged = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as stream:
            staged = Path(stream.name)
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(staged, path)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--state-dir", required=True, type=Path, help="Frozen thesis directory")
    parser.add_argument("--account-map", required=True, type=Path, help="Verified ID-to-alias JSON")
    parser.add_argument("--account-scope", required=True, help="Single non-sensitive account alias")
    parser.add_argument("--as-of", required=True, help="Actual capture instant with timezone")
    parser.add_argument("--confirm-complete", required=True, action="store_true")
    parser.add_argument("--output", type=Path, help="New file in an existing private directory")
    args = parser.parse_args(argv)
    try:
        result = snapshot(
            args.state_dir,
            args.account_map,
            args.account_scope,
            args.as_of,
            complete=args.confirm_complete,
        )
        encoded = json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
        if args.output is None:
            print(encoded, end="")
        else:
            _publish(args.output, args.state_dir, encoded)
            print("Normalized memory snapshot written.")
        return 0
    except ExportError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
    except FileExistsError:
        print("ERROR: Use a new snapshot path", file=sys.stderr)
    except (
        OSError,
        ValueError,
        TypeError,
        AttributeError,
        LookupError,
        ArithmeticError,
        RuntimeError,
        yaml.YAMLError,
    ):
        # Store and parser errors can contain thesis contents, aliases and paths.
        print("ERROR: Check the capture time, state, account map and output path", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
