"""Local, explicit file inventories for the blind replication workflow."""

import hashlib
import json
import math
import re
from datetime import date
from pathlib import Path

COLUMNS = ["date", "key", "selection", "signal", "order", "fill", "weight", "nav"]
SPEC = {
    "run_id",
    "strategy_version",
    "universe",
    "sources",
    "upstream_models",
    "clock",
    "costs",
    "seed",
    "calendar",
    "currency",
    "columns",
    "tolerances",
}
PARTICIPANT = re.compile(r"[a-z][a-z0-9_-]{0,31}")
# A prompt to investigate obvious leaks. The coordinator must also inspect content.
DISCLOSURE = re.compile(
    r"answer[ _-]?key|expected[ _-]?(?:value|result|nav|return|profit|output|pnl)|"
    r"reference[ _-]?(?:implementation|return|nav|code|result)|ground[ _-]?truth|"
    r"author[ _-]?(?:result|performance|code)|(?:sharpe|cagr|max[ _-]?dd)\s*[:=]|"
    r"作者(?:成績|結果|コード)|照合用|正解|期待(?:値|収益率)\s*[:：=]|"
    r"^date,key,selection,signal,order,fill,weight,nav|"
    r"^\s*(?:def [A-Za-z_]\w*\s*\(|from [\w.]+ import |import [A-Za-z_]\w*|#!.*python)",
    re.IGNORECASE | re.MULTILINE,
)
SUSPICIOUS_NAME = re.compile(
    r"answer|author|commentary|solution|expected|output|result|report|code|return|"
    r"replay|reference|comparison|profit|sharpe|cagr|\.py\b",
    re.I,
)
INSTRUCTIONS = (
    "Use only these rules and inputs. Record any missing upstream dependencies. "
    "Do not open author material or other submissions. Pin your first implementation, "
    "environment, interpretation choices and conclusions before comparison. "
    "Submit one trace CSV with the column order in spec.json and the packet digest.\n"
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(obj):
    return (json.dumps(obj, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def read(path):
    require(path.is_file() and not path.is_symlink(), f"missing or unsafe file: {path.name}")
    require(path.stat().st_size <= 64 * 1024**2, f"file too large: {path.name}")
    return path.read_bytes()


def put(path, data):
    with path.open("xb") as file:
        file.write(data)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def _finite(value):
    number = float(value)
    require(math.isfinite(number), "non-finite number")
    return number


def _load_json(data):
    return json.loads(
        data.decode("utf-8-sig"),
        object_pairs_hook=_unique,
        parse_float=_finite,
        parse_constant=_finite,
    )


def decode(data):
    obj = _load_json(data)
    require(isinstance(obj, dict), "expected a JSON object")
    return obj


def fields(obj, expected, label):
    require(isinstance(obj, dict) and set(obj) == expected, f"missing or extra {label} fields")


def words(value, label, limit=4096):
    require(isinstance(value, str) and value.strip() and len(value) <= limit, f"invalid {label}")


def leaf(name):
    require(
        isinstance(name, str)
        and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,100}", name)
        and not name.endswith("."),
        "use plain local filenames",
    )
    return name


def verify_spec(spec):
    fields(spec, SPEC, "spec")
    for key in ("strategy_version", "universe", "sources", "upstream_models", "clock", "costs"):
        words(spec[key], key)
    words(spec["run_id"], "run_id")
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", spec["run_id"]), "invalid run_id")
    require(len(spec["strategy_version"]) <= 64, "invalid strategy_version")
    require(re.fullmatch(r"[A-Z]{3}", str(spec["currency"])), "invalid currency")
    require(type(spec["seed"]) is int and 0 <= spec["seed"] < 10**12, "invalid seed")
    require(spec["columns"] == COLUMNS, f"expected columns {COLUMNS}")
    calendar = spec["calendar"]
    require(isinstance(calendar, list) and 2 <= len(calendar) <= 200000, "invalid calendar")
    for d in calendar:
        require(isinstance(d, str) and date.fromisoformat(d).isoformat() == d, "invalid session")
    require(calendar == sorted(set(calendar)), "sessions must be unique and increasing")
    fields(spec["tolerances"], {"weight", "nav"}, "tolerance")
    for value in spec["tolerances"].values():
        require(type(value) in (float, int) and 0 <= value <= 10**12, "invalid absolute tolerance")


def verify_plan(plan):
    fields(
        plan,
        {
            "spec",
            "reviewers",
            "comparator",
            "reviewer_files",
            "author_files",
            "disclosure_reviewed",
        },
        "plan",
    )
    verify_spec(plan["spec"])
    require(plan["disclosure_reviewed"] is True, "manual disclosure review required")
    reviewers = plan["reviewers"]
    require(isinstance(reviewers, list) and reviewers, "missing reviewers")
    for person in [*reviewers, plan["comparator"]]:
        require(isinstance(person, str) and PARTICIPANT.fullmatch(person), "invalid participant")
    require(len(set(reviewers)) == len(reviewers), "duplicate reviewer")
    names = {"instructions.txt", "spec.json", "packet.json"}
    for group, allowed, mandatory in (
        ("reviewer_files", {"rules", "input"}, "rules"),
        ("author_files", {"trace", "code", "notes"}, "trace"),
    ):
        items = plan[group]
        require(isinstance(items, list), f"invalid {group}")
        roles = []
        for item in items:
            fields(item, {"name", "role", "sha256", "required_for"}, "file")
            name = leaf(item["name"]).lower()
            require(name not in names, "conflicting filename")
            names.add(name)
            role = item["role"]
            require(isinstance(role, str) and role in allowed, f"invalid role in {group}")
            roles.append(item["role"])
            words(item["required_for"], "required_for")
            require(
                isinstance(item["sha256"], str) and re.fullmatch("[0-9a-f]{64}", item["sha256"]),
                "invalid sha256",
            )
        require(roles.count(mandatory) == 1, f"expected one {mandatory} file")
        if group == "reviewer_files":
            require("input" in roles, "missing input for replication")


def _json_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from _json_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _json_strings(item)


def _discloses(text):
    return "\x00" in text or DISCLOSURE.search(text)


def check_disclosure(files, author_hashes):
    for name, data in files.items():
        extension = Path(name).suffix.lower()
        require(
            extension in {".csv", ".md", ".txt", ".json"},
            "reviewer material must be plain text",
        )
        content = data.decode("utf-8-sig")
        suspect = (
            digest(data) in author_hashes
            or SUSPICIOUS_NAME.search(name)
            or _discloses(content)
            # JSON escapes can hide text that will be visible to the reviewer.
            or (extension == ".json" and any(map(_discloses, _json_strings(_load_json(data)))))
        )
        require(not suspect, f"possible disclosure in {name}, manual review required")


def read_items(root, items):
    require(root.is_dir() and not root.is_symlink(), "missing or unsafe bundle directory")
    files = {}
    for item in items:
        name = item["name"]
        try:
            data = read(root / name)
            require(data.strip() and digest(data) == item["sha256"], "empty or changed file")
        except (ValueError, OSError) as error:
            raise ValueError(f"{name} blocks {item['required_for']}: {error}") from error
        files[name] = data
    return files


def reviewer_packet(plan, files):
    # No participant list, author manifest, paths, or coordinator notes in the packet.
    packet = {**files, "spec.json": encode(plan["spec"]), "instructions.txt": INSTRUCTIONS.encode()}
    check_disclosure(packet, {item["sha256"] for item in plan["author_files"]})
    packet["packet.json"] = encode({name: digest(data) for name, data in packet.items()})
    return packet


def check_directory(root, names):
    require(root.is_dir() and not root.is_symlink(), f"unsafe directory {root.name}")
    require({p.name for p in root.iterdir()} == set(names), f"inventory mismatch in {root.name}")


def verify_packet(root):
    """Verify the standalone handoff in the reviewer's separate work area."""
    require(root.is_dir() and not root.is_symlink(), "unsafe reviewer directory")
    raw = read(root / "packet.json")
    inventory = decode(raw)
    require({"spec.json", "instructions.txt"}.issubset(inventory), "incomplete packet")
    check_directory(root, [*inventory, "packet.json"])
    files = {leaf(name): read(root / name) for name in inventory}
    require({n: digest(b) for n, b in files.items()} == inventory, "packet hash mismatch")
    verify_spec(decode(files["spec.json"]))
    check_disclosure(files, set())
    return digest(raw)
