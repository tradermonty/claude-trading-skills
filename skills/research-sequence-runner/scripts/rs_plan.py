"""A closed, bounded sequence contract. The final data has no local path."""

from __future__ import annotations

import hashlib
import os
import re
import sys
import uuid
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from rs_common import ADAPTERS, SKILLS, content, digest, read, require, save, sha, sync_dir, write

STAGES = ("register", "explore", "validate", "freeze", "evaluate", "audit")
SCHEMAS = (
    "research_registration",
    "research_candidates",
    "research_validation",
    "frozen_research_claim",
    "research_final_result",
    "trading_strategy_audit_report",
)
STEPS = [
    {"id": step, "after": list(STAGES[i - 1 : i]), "output": SCHEMAS[i], "version": "1.0"}
    for i, step in enumerate(STAGES)
]
IDENTIFIERS = "execution_id family_id hypothesis_id revision_id holdout_id run_id comparator"
FIELDS = (
    IDENTIFIERS
    + """ schema schema_version strategy_version data_version route seed periods budget
checks costs objective currency runner scope clock quality inputs explore stages final_checks
capital calendar final_data_sha256 decision_inputs"""
)


def keys(obj, names, where):
    fields = set(names.split())
    require(isinstance(obj, dict), f"{where}: expected an object")
    require(
        set(obj) == fields, f"{where}: missing or unsupported fields {sorted(fields ^ set(obj))}"
    )


def number(value, lo, hi, field, integer=False):
    types = (int,) if integer else (int, float)
    require(type(value) in types and lo <= value <= hi, f"Invalid {field}")


def _day(value):
    require(
        isinstance(value, str) and date.fromisoformat(value).isoformat() == value, "Invalid date"
    )
    return date.fromisoformat(value)


def _periods(cfg):
    periods = cfg["periods"]
    keys(periods, "development validation final", "periods")
    prior = None
    for key in ("development", "validation", "final"):
        period = periods[key]
        keys(period, "start end", key)
        start, end = _day(period["start"]), _day(period["end"])
        require(prior is None or start > prior, "Periods overlap or are out of order")
        require(1 <= (end - start).days <= 36525, "Invalid period length")
        prior = end
    cal = cfg["calendar"]
    keys(cal, "kind holidays", "calendar")
    days = cal["holidays"]
    require(cal["kind"] == "weekdays" and isinstance(days, list), "Expected weekday calendar")
    require(len({_day(day) for day in days}) == len(days), "Duplicate holiday")
    for day in periods["final"].values():
        require(_day(day).weekday() < 5 and day not in days, "Final endpoints must be sessions")


def pin(value):
    return isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value) is not None


def _inputs(cfg):
    pins = cfg["inputs"]
    require(isinstance(pins, dict) and 1 <= len(pins) <= 256, "Declare 1..256 inputs")
    for key, value in pins.items():
        parts = key.split("/")
        require(
            len(parts) <= 5
            and all(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,95}", s) for s in parts)
            and key.endswith((".json", ".csv"))
            and key.lower() != "replies.json"
            and pin(value),
            "Invalid input name or hash",
        )
    require(len({k.lower() for k in pins}) == len(pins), "Duplicate input name")
    require(pin(cfg["final_data_sha256"]), "Missing sealed data fingerprint")
    require(cfg["final_data_sha256"] not in pins.values(), "Final data among development inputs")
    q = cfg["quality"]
    keys(q, "data_version clock cutoff inputs_sha256 status checked_rows", "quality")
    require(
        q["status"] == "PASS"
        and q["clock"] == cfg["clock"] == "close_to_next_open"
        and q["data_version"] == cfg["data_version"]
        and q["inputs_sha256"] == digest(pins)
        and q["cutoff"] == cfg["periods"]["validation"]["end"],
        "Missing or mismatched quality evidence",
    )
    number(q["checked_rows"], 1, 10**10, "quality checked_rows", True)


def _limits(cfg):
    keys(cfg["budget"], "runs candidates", "budget")
    number(cfg["budget"]["runs"], 2, 10000, "run budget", True)
    number(cfg["budget"]["candidates"], 1, 5000, "candidate budget", True)
    number(cfg["seed"], 0, 10**12 - 1, "seed", True)
    number(cfg["capital"], 1e-8, 1e12, "capital")
    keys(cfg["costs"], "fee_bps slippage_bps", "costs")
    for value in cfg["costs"].values():
        number(value, 0, 9999, "costs")
    require(sum(cfg["costs"].values()) < 10000, "Invalid total costs")
    tests = cfg["checks"]
    keys(tests, "min_return min_improvement max_drawdown tolerance", "checks")
    number(tests["min_return"], -1, 1e6, "min_return")
    number(tests["min_improvement"], 0, 1e6, "min_improvement")
    number(tests["max_drawdown"], 0, 1, "max_drawdown")
    require(0 < tests["max_drawdown"] < 1, "Invalid drawdown limit")
    number(tests["tolerance"], 0, 1e-6, "tolerance")


def validate_plan(cfg):
    from rs_explore import check_explore

    keys(cfg, FIELDS, "sequence")
    require(
        cfg["schema"] == "research_sequence" and cfg["schema_version"] == "1.0",
        "Expected research_sequence 1.0",
    )
    require(
        cfg["stages"] == STEPS, "Use the six documented stages, dependencies and output schemas"
    )
    for key in IDENTIFIERS.split():
        require(
            isinstance(cfg[key], str) and re.fullmatch("[a-z0-9][a-z0-9-]{0,39}", cfg[key]),
            f"Invalid {key}",
        )
    require(
        len({cfg[key] for key in IDENTIFIERS.split()}) == len(IDENTIFIERS.split()),
        "IDs must be distinct",
    )
    require(
        cfg["comparator"] not in {"strategy", "replayed", "spa-base", "spa-with-candidate"},
        "Reserved comparator",
    )
    for key in ("strategy_version", "data_version"):
        require(
            isinstance(cfg[key], str)
            and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,95}", cfg[key]),
            f"Invalid {key}",
        )
    require(
        isinstance(cfg["currency"], str) and re.fullmatch("[A-Z]{3}", cfg["currency"]),
        "Invalid currency",
    )
    require(
        cfg["objective"] == "total_return" and cfg["runner"] == "external-v1",
        "Unsupported objective or runner",
    )
    require(cfg["route"] in ("pool", "genetic", "frozen"), "Unsupported route")
    portfolio = cfg["route"] == "pool"
    require(
        cfg["scope"] == ("portfolio" if portfolio else "standalone"), "Inconsistent claim scope"
    )
    required = ["A1", "A2", "A4", "A6", "A7"] + (["A10"] if portfolio else [])
    require(cfg["final_checks"] == required, "Missing or changed final checks")
    inputs = cfg["decision_inputs"]
    require(
        isinstance(inputs, list)
        and 1 <= len(inputs) <= 64
        and all(isinstance(i, str) and re.fullmatch("[a-z0-9_]{1,64}", i) for i in inputs)
        and len(inputs) == len(set(inputs)),
        "Declare the decision inputs",
    )
    _periods(cfg)
    _limits(cfg)
    _inputs(cfg)
    check_explore(cfg)


def code_digest():
    modules = {}
    for skill in ADAPTERS:
        folder = SKILLS / skill / "scripts"
        require(folder.is_dir() and folder.resolve() == folder, f"Install sibling skill {skill}")
        for path in sorted(folder.glob("*.py")):
            modules[skill + "/" + path.name] = sha(path)
    return digest([sys.version_info[:3], modules])


def check_inputs(cfg, directory, target=None):
    require(directory.is_dir() and not directory.is_symlink(), "Missing or unsafe inputs directory")
    total = 0
    for name, expected in cfg["inputs"].items():
        file = directory / name
        require(file.resolve() == file, f"Unsafe input: {name}")
        raw = content(file)
        total += len(raw)
        require(total <= 128 * 1024**2, "Development inputs exceed 128 MiB")
        require(hashlib.sha256(raw).hexdigest() == expected, f"Changed input: {name}")
        if target:
            save(target / name, raw)


def journal_pin(journal):
    raw = content(journal / "events.jsonl")
    require(raw and raw.endswith(b"\n"), "Missing or incomplete journal")
    return [len(raw), hashlib.sha256(raw).hexdigest()]


def check_history(journal, prefix):
    raw = content(journal / "events.jsonl")
    require(hashlib.sha256(raw[: prefix[0]]).hexdigest() == prefix[1], "Journal history changed")


def plan(sequence, journal, root):
    """Bind the declared inputs and existing history without dispatching a stage."""
    require(not sequence.is_symlink(), "Unsafe sequence path")
    request = read(sequence)
    validate_plan(request)
    require(not root.exists() and not root.is_symlink(), "Use a new work directory")
    require(journal.is_dir() and not journal.is_symlink(), "Provide an existing research journal")
    root.parent.mkdir(parents=True, exist_ok=True)
    cfg = {
        **request,
        "nonce": uuid.uuid4().hex,
        "code_sha256": code_digest(),
        "sequence": str(sequence.resolve()),
        "journal": str(journal.resolve()),
        "prior_history": journal_pin(journal),
    }
    cfg["plan_sha256"] = digest(cfg)
    with TemporaryDirectory(dir=root.parent) as tmp:
        folder = Path(tmp)
        check_inputs(cfg, sequence.resolve().parent / "inputs", folder / "inputs")
        write(folder / "plan.json", cfg)
        write(
            folder / "checkpoint.json",
            {"plan_sha256": cfg["plan_sha256"], "count": 0, "tail": cfg["plan_sha256"]},
        )
        save(folder / "decisions.jsonl", b"")
        os.rename(folder, root)
        sync_dir(root.parent)
    return cfg


def restore(root):
    cfg = read(root / "plan.json")
    fingerprint = cfg.pop("plan_sha256")
    require(digest(cfg) == fingerprint, "Plan changed")
    cfg["plan_sha256"] = fingerprint
    sequence = Path(cfg["sequence"])
    original = read(sequence)
    require(digest(original) == digest({k: cfg[k] for k in FIELDS.split()}), "Sequence changed")
    require(
        code_digest() == cfg["code_sha256"], "Code changed. Preserve history and create a new plan"
    )
    check_inputs(cfg, sequence.parent / "inputs")
    check_inputs(cfg, root / "inputs")
    files = list((root / "inputs").rglob("*"))
    require(not any(p.is_symlink() for p in files), "Unsafe staged input")
    actual = {p.relative_to(root / "inputs").as_posix() for p in files if p.is_file()}
    require(actual == set(cfg["inputs"]), "Unexpected staged inputs")
    check_history(Path(cfg["journal"]), cfg["prior_history"])
    return cfg
