"""Resolve local v1 catalog pins and check recipe provenance and mappings."""

import hashlib
import re
from urllib.parse import urlsplit

from ideator_review import ROLES, ROOT, Review, array, catalog, parse_json, read_json, text

PROVENANCE = "$.composer_provenance"
PINS = {
    "recipe_catalog": ("notebook.json", "trade-idea-composer", "snapshot_date", "date"),
    "component_catalog": ("catalog.json", "strategy-design-toolkit", "version", "version"),
}


def _texts(r, obj, path, name):
    items = array(obj, name)
    for index, item in enumerate(items):
        if not text(item):
            r.error(f"{path}.{name}[{index}]", "Expected non-empty text")
    return [item for item in items if isinstance(item, str)]


def _resolve(r, obj, key, path, required=False):
    """Never consult IDs in another snapshot. Parse the very bytes we hashed."""
    filename, namespace, label, catalog_label = PINS[key]
    p = f"{path}.{key}"
    pin = r.fields(obj.get(key), p, strings=("namespace", label))
    if pin.get("namespace") != namespace:
        r.error(p + ".namespace", f"Expected {namespace}")

    def unavailable(message):
        if required:
            r.error(p + ".sha256", message)
        else:
            r.warn(p + ".sha256", message, True)

    digest = pin.get("sha256", "")
    if isinstance(digest, str) and digest.strip().upper() in ("", "TBD", "UNSET", "TODO"):
        unavailable("Missing catalog fingerprint")
        return None
    if not isinstance(digest, str) or not re.fullmatch("[a-fA-F0-9]{64}", digest):
        r.error(p + ".sha256", "Expected a SHA-256 hex digest")
        return None
    try:
        raw = (ROOT / "references" / filename).read_bytes()
    except OSError:
        unavailable(f"Cannot read {filename} to resolve this snapshot")
        return None
    if hashlib.sha256(raw).hexdigest() != digest.lower():
        unavailable(f"Requested {filename} snapshot unavailable. Its references remain unchecked.")
        return None
    data = r.fields(parse_json(raw), p, strings=(catalog_label,), arrays=("cards", "sources"))
    if pin.get(label) != data.get(catalog_label):
        r.error(f"{p}.{label}", "Metadata disagrees with the snapshot identified by the hash")
    return data


def _index(snapshot, field="cards"):
    if snapshot is None:
        return None
    items = array(snapshot, field)
    result = {}
    for item in items:
        key = item.get("id") if isinstance(item, dict) else None
        if not text(key) or key in result:
            raise ValueError(f"Invalid or duplicate {field} ID in bundled snapshot")
        result[key] = item
    return result


def _triple(item, id_key):
    if not isinstance(item, dict):
        return None
    values = (item.get(id_key), item.get("version"), item.get("role"))
    return values if all(isinstance(v, str) for v in values) else None


def _binding(r, item, path, seen, cards, selected=None):
    fields = ("component_id", "version", "role")
    if selected is None:
        fields += ("reason", "conditions")
    item = r.fields(item, path, strings=fields)
    triple = _triple(item, "component_id")
    if triple is None:
        return
    cid, version, role = triple
    if (cid, role) in seen:
        r.error(path, "Duplicate component and role")
    seen.add((cid, role))
    if role not in ROLES:
        r.error(path + ".role", "Unknown role")
    if selected is not None and triple not in selected:
        r.error(path, "Binding must match a selected component ID, version and role")
    if cards is None:
        return
    if cid not in cards:
        r.error(path + ".component_id", "Unknown component")
        return
    if cards[cid].get("version") != version:
        r.error(path + ".version", "Component version mismatch")
    if role not in array(cards[cid], "allowed_roles"):
        r.error(path + ".role", "Role not allowed for this component")


def _recipe_id(r, item, path, seen, recipes):
    rid = item.get("recipe_id")
    if not isinstance(rid, str):
        return None
    if rid in seen:
        r.error(path + ".recipe_id", "Duplicate recipe")
    seen.add(rid)
    if re.fullmatch(r"B[0-9]+|[EIPRXS]-.+", rid):
        r.error(path + ".recipe_id", "Component and source IDs cannot name recipes")
    elif recipes is not None and rid not in recipes:
        r.error(path + ".recipe_id", "Unknown recipe")
    return rid


def _recipe_sources(r, ref, path, recipe, sources):
    ids = _texts(r, ref, path, "source_ids")
    p = path + ".source_ids"
    if len(ids) != len(set(ids)):
        r.error(p, "Duplicate recipe source")
    for source in ids:
        if not re.fullmatch(r"B[0-9]+", source):
            r.error(p, "Expected a recipe source ID in the B namespace")
        elif sources is not None and source not in sources:
            r.error(p, f"Unknown recipe source {source}")
    if recipe is not None and set(ids) != set(recipe["source_ids"]):
        r.error(p, "Must preserve every original recipe source ID, without additions")


def _recipe_refs(r, doc, refs, notebook, components):
    recipes, sources = _index(notebook), _index(notebook, "sources")
    cards = _index(components)
    if cards is not None:
        for custom in array(doc, "custom_cards"):
            if isinstance(custom, dict) and isinstance(custom.get("id"), str):
                cards.setdefault(custom["id"], custom)
    selected = {_triple(item, "id") for item in array(doc, "selected_cards")}
    seen = set()
    for i, ref in enumerate(refs):
        p = f"{PROVENANCE}.recipe_refs[{i}]"
        ref = r.fields(
            ref,
            p,
            strings=("recipe_id",),
            arrays=("source_ids", "used_parts", "changes", "component_bindings"),
        )
        rid = _recipe_id(r, ref, p, seen, recipes)
        _recipe_sources(r, ref, p, (recipes or {}).get(rid), sources)
        if not _texts(r, ref, p, "used_parts"):
            r.warn(p + ".used_parts", "Identify what was adopted from this recipe", True)
        for j, change in enumerate(array(ref, "changes")):
            r.fields(
                change,
                f"{p}.changes[{j}]",
                strings=("field", "original", "proposed", "reason"),
            )
        bindings = array(ref, "component_bindings")
        if not bindings:
            r.warn(p + ".component_bindings", "Link the adopted parts to selected components", True)
        bound = set()
        for j, item in enumerate(bindings):
            _binding(r, item, f"{p}.component_bindings[{j}]", bound, cards, selected)


def _source_ref(r, ref, p, recipe_sources, component_sources):
    if isinstance(ref, str):
        if re.fullmatch(r"B[0-9]+", ref):
            sources = recipe_sources
        elif ref.startswith("S-") and len(ref) > 2:
            sources = component_sources
        else:
            r.error(p, "Expected a recipe or component source ID")
            return
        if sources is not None and ref not in sources:
            r.error(p, "Unknown source ID")
        return
    ref = r.fields(ref, p, strings=("url", "claim", "limitations"))
    if "id" in ref or "source_id" in ref:
        r.error(p, "External citations cannot assign catalog IDs")
    url = ref.get("url")
    if isinstance(url, str):
        try:
            parsed = urlsplit(url)
            valid = parsed.scheme in ("https", "http") and parsed.hostname
        except ValueError:
            valid = False
        if not valid or re.search(r"\s", url):
            r.error(p + ".url", "Expected an absolute HTTP(S) source URL")


def _origin(r, ext, notebook, components):
    origin = ext.get("origin")
    p = PROVENANCE + ".custom_origin"
    if origin == "recipe_composition":
        if not ext.get("recipe_refs"):
            r.warn(PROVENANCE + ".recipe_refs", "Identify at least one recipe", True)
        if "custom_origin" not in ext or ext["custom_origin"] is not None:
            r.error(p, "Must be null for recipe_composition")
    elif origin == "custom_design":
        if ext.get("custom_origin") is None:
            r.warn(p, "Describe the custom design and why no recipe fits", True)
            return
        custom = r.fields(
            ext["custom_origin"],
            p,
            strings=("description", "why_no_recipe"),
            arrays=("source_refs",),
        )
        recipes, cards = _index(notebook, "sources"), _index(components, "sources")
        for i, ref in enumerate(array(custom, "source_refs")):
            _source_ref(r, ref, f"{p}.source_refs[{i}]", recipes, cards)
    else:
        r.error(PROVENANCE + ".origin", "Unknown design origin")


def check_provenance(doc, profile, review):
    """Return extension status and the sole catalog permitted for base validation."""
    if "composer_provenance" not in doc:
        if profile == "composer":
            review.warn(PROVENANCE, "Composer handoff requires provenance", True)
        return "absent", catalog()
    ext = review.fields(doc["composer_provenance"], PROVENANCE, arrays=("recipe_refs",))
    review.scan(ext, PROVENANCE)
    if ext.get("schema_version") != "trade-idea-composer-provenance/v1":
        review.error(PROVENANCE + ".schema_version", "Unsupported provenance version")
    notebook = _resolve(review, ext, "recipe_catalog", PROVENANCE)
    components = _resolve(review, ext, "component_catalog", PROVENANCE)
    _origin(review, ext, notebook, components)
    _recipe_refs(review, doc, array(ext, "recipe_refs"), notebook, components)
    state = review.result()["readiness"]
    return ("verified" if state == "ready_for_research" else state), components


def _mapping(r, item, path, cards):
    status = item.get("status")
    parts = _texts(r, item, path, "uncovered_parts")
    bindings = array(item, "components")
    if status not in ("partial", "reviewed", "unmapped"):
        r.error(path + ".status", "Unknown mapping status")
        return None
    if bool(parts) != (status != "reviewed"):
        r.error(path + ".uncovered_parts", "Describe gaps for partial or unmapped recipes only")
    if bool(bindings) != (status != "unmapped"):
        r.error(path + ".components", "Provide components for partial or reviewed recipes only")
    seen = set()
    for i, binding in enumerate(bindings):
        _binding(r, binding, f"{path}.components[{i}]", seen, cards)
    return status


def check_mappings():
    """Audit the distributed map against both bundled snapshots, without selecting cards."""
    r = Review()
    obj = read_json(ROOT / "references" / "recipe-component-map.json")
    obj = r.fields(obj, "$", arrays=("mappings",))
    r.scan(obj)
    if any(w["blocking"] for w in r.warnings):
        r.error("$", "Describe unmapped parts explicitly instead of using placeholders")
    if obj.get("schema_version") != "recipe-component-map/v1":
        r.error("$.schema_version", "Unsupported mapping version")
    recipes = _index(_resolve(r, obj, "recipe_catalog", "$", required=True))
    cards = _index(_resolve(r, obj, "component_catalog", "$", required=True))
    counts = {"reviewed": 0, "partial": 0, "unmapped": 0}
    unresolved = {}
    seen = set()
    for i, item in enumerate(array(obj, "mappings")):
        p = f"$.mappings[{i}]"
        item = r.fields(
            item, p, strings=("recipe_id", "notes"), arrays=("components", "uncovered_parts")
        )
        rid = _recipe_id(r, item, p, seen, recipes)
        status = _mapping(r, item, p, cards)
        if status:
            counts[status] += 1
            if rid and status != "reviewed":
                unresolved[rid] = array(item, "uncovered_parts")
    if recipes is not None:
        for rid in sorted(recipes.keys() - seen):
            r.error("$.mappings", f"Missing recipe {rid}")
    return {**r.result(), "counts": counts, "unresolved": unresolved}
