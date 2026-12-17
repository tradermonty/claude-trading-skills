"""Fold an event log into the effective journal state.

``State`` is built by replaying events in ``seq`` order. An as-of view is the prefix
``seq <= k``, because ``recorded_at`` never decreases. Corrections replace an entity's
payload but keep every earlier version, so a snapshot taken before a correction shows
the original values and reasons.
"""

from __future__ import annotations

from journal_io import canonical_bytes, sha256_hex
from journal_model import ID_FIELD, KIND_OF, norm_id

LINEAGE_FIELDS = (
    ("hypothesis", "parent_hypothesis_id"),
    ("revision", "parent_revision_id"),
    ("trial", "derived_from_trial_id"),
    ("run", "replay_of_run_id"),
)
NAME_FIELDS = {"family": "name", "hypothesis": "name", "alias": "alias"}


def event_refs(etype: str, p: dict):
    """Entity IDs an event refers to (used for existence and dependents checks)."""
    out = []

    def add(*values):
        for value in values:
            if isinstance(value, list):
                out.extend(value)
            elif value:
                out.append(value)

    if etype == "revision_declared":
        content = p["content"]
        add(
            p["hypothesis_id"],
            p.get("parent_revision_id"),
            content.get("evaluation_protocol", {}).get("holdout_id"),
            (p.get("change") or {}).get("affected_trial_ids"),
        )
    elif etype == "variant_rejected":
        add(p["target_ids"])
    elif etype == "selection_made":
        add(
            p["family_id"],
            p["hypothesis_id"],
            p["selected_trial_id"],
            p["selected_run_id"],
            p["candidate_trial_ids"],
        )
    elif etype == "pivoted":
        add(p["from_hypothesis_id"], p["to_hypothesis_id"])
    else:
        for name in (
            "target_id",
            "family_id",
            "hypothesis_id",
            "parent_hypothesis_id",
            "revision_id",
            "derived_from_trial_id",
            "trial_id",
            "replay_of_run_id",
            "holdout_id",
            "run_id",
            "anchor_trial_id",
            "block_id",
            "rejection_id",
            "question_id",
        ):
            if name in p and not (name == ID_FIELD.get(etype)):
                add(p.get(name))
    return out


def params_digest(params: dict) -> str:
    return sha256_hex(canonical_bytes(params))


class State:
    """Effective state after replaying events in order."""

    def __init__(self):
        self.journal = None
        self.ents = {}
        self.norm = {}
        self.names = {}
        self.events = {}
        self.order = []
        self.refs = {}
        self.kind_index = {}
        self.trial_runs = {}
        self.last_seq = 0
        self.last_recorded = None
        self.last_line_sha256 = None

    # ---- lookups -------------------------------------------------------
    def get(self, ident, *kinds):
        ent = self.ents.get(ident)
        if ent is None or ent["retracted"]:
            return None
        if kinds and ent["kind"] not in kinds:
            return None
        return ent

    def exists_any(self, ident):
        return ident in self.ents

    def of_kind(self, kind):
        """Effective entities of a kind in declaration order."""
        return [e for e in self.kind_index.get(kind, {}).values() if not e["retracted"]]

    def resolve(self, name, *kinds):
        """Resolve an ID or a display name or alias to an effective entity ID."""
        ent = self.get(name, *kinds)
        if ent is not None:
            return ent["id"]
        key = norm_id(name)
        owner = self.norm.get(key)
        if owner and self.get(owner, *kinds):
            return owner
        hit = self.names.get(key)
        if hit is None:
            return None
        kind, ident = hit
        if kind == "alias":
            target = self.ents[ident]["payload"]["target_id"]
            return target if self.get(target, *kinds) else None
        return ident if self.get(ident, *kinds) else None

    def hypothesis_of_revision(self, rev_id):
        rev = self.ents.get(rev_id)
        return rev["payload"]["hypothesis_id"] if rev else None

    def family_of_hypothesis(self, hyp_id):
        hyp = self.ents.get(hyp_id)
        return hyp["payload"]["family_id"] if hyp else None

    def hypothesis_of_trial(self, trial_id):
        trial = self.ents.get(trial_id)
        return self.hypothesis_of_revision(trial["payload"]["revision_id"]) if trial else None

    def family_of_trial(self, trial_id):
        return self.family_of_hypothesis(self.hypothesis_of_trial(trial_id))

    def family_of(self, ident):
        """Family of any family-scoped entity, or None."""
        ent = self.ents.get(ident)
        if ent is None:
            return None
        kind, p = ent["kind"], ent["payload"]
        if kind == "family":
            return ident
        if kind in ("hypothesis",):
            return p["family_id"]
        if kind == "revision":
            return self.family_of_hypothesis(p["hypothesis_id"])
        if kind == "trial":
            return self.family_of_trial(ident)
        if kind == "run":
            return self.family_of_trial(p["trial_id"])
        if kind == "holdout" or kind == "block":
            return p["family_id"]
        return None

    def trials_of_family(self, fam_id):
        return [t for t in self.of_kind("trial") if self.family_of_trial(t["id"]) == fam_id]

    def hypotheses_of_family(self, fam_id):
        return [h for h in self.of_kind("hypothesis") if h["payload"]["family_id"] == fam_id]

    def runs_of_trial(self, trial_id):
        out = []
        for rid in self.trial_runs.get(trial_id, ()):
            ent = self.ents[rid]
            if not ent["retracted"]:
                out.append(ent)
        return out

    # ---- lineage -------------------------------------------------------
    def lineage_edges(self, override=None):
        """Map of node -> set(parent nodes) over the effective lineage graph."""
        edges = {}
        for kind, field in LINEAGE_FIELDS:
            for ent in self.of_kind(kind):
                parent = ent["payload"].get(field)
                edges[kind + ":" + ent["id"]] = {kind + ":" + parent} if parent else set()
        if override:
            edges.update(override)
        return edges

    @staticmethod
    def find_cycle(edges, start):
        """Iterative DFS with a visited set. Returns a node list on a cycle, else None."""
        stack = [(start, iter(sorted(edges.get(start, ()))))]
        path = [start]
        on_path = {start}
        seen = {start}
        while stack:
            node, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                stack.pop()
                on_path.discard(path.pop())
                continue
            if nxt in on_path:
                return path[path.index(nxt) :] + [nxt]
            if nxt in seen:
                continue
            seen.add(nxt)
            path.append(nxt)
            on_path.add(nxt)
            stack.append((nxt, iter(sorted(edges.get(nxt, ())))))
        return None

    def ancestors(self, hyp_id):
        """Hypotheses reached through parent links and pivot decision edges (visited set)."""
        pivots = {}
        for ent in self.of_kind("decision"):
            p = ent["payload"]
            if "from_hypothesis_id" in p:
                pivots.setdefault(p["to_hypothesis_id"], []).append(p["from_hypothesis_id"])
        seen = set()
        todo = [hyp_id]
        while todo:
            cur = todo.pop()
            hyp = self.get(cur, "hypothesis")
            if hyp is None:
                continue
            nxt = list(pivots.get(cur, []))
            if hyp["payload"].get("parent_hypothesis_id"):
                nxt.append(hyp["payload"]["parent_hypothesis_id"])
            for item in sorted(nxt):
                if item not in seen and item != hyp_id:
                    seen.add(item)
                    todo.append(item)
        return sorted(seen)

    # ---- commit --------------------------------------------------------
    def _register_names(self, ent):
        field = NAME_FIELDS.get(ent["kind"])
        if field and not ent["retracted"]:
            self.names[norm_id(ent["payload"][field])] = (ent["kind"], ent["id"])

    def _drop_names(self, ent):
        field = NAME_FIELDS.get(ent["kind"])
        if field:
            self.names.pop(norm_id(ent["payload"][field]), None)

    def _drop_refs(self, event_id):
        for target in list(self.refs):
            self.refs[target].discard(event_id)

    def _add_refs(self, event_id, etype, payload):
        for target in event_refs(etype, payload):
            self.refs.setdefault(target, set()).add(event_id)

    def dependents(self, ident):
        """Effective events referring to ``ident`` outside its own correction chain."""
        ent = self.ents.get(ident)
        own = {v["event_id"] for v in ent["versions"]} if ent else set()
        return sorted(e for e in self.refs.get(ident, ()) if e not in own)

    def commit(self, ev):
        """Apply one validated event with its writer fields."""
        etype = ev["type"]
        rec = {
            "seq": ev["seq"],
            "type": etype,
            "recorded_at": ev["recorded_at"],
            "occurred_at": ev["occurred_at"],
            "capture": ev["capture"],
            "content_sha256": ev["content_sha256"],
            "superseded_by": None,
            "entity": None,
        }
        if ev["supersedes"] is not None:
            self._commit_correction(ev, rec)
        else:
            self._commit_new(ev, rec)
        self.events[ev["event_id"]] = rec
        self.order.append(ev["event_id"])
        self.last_seq = ev["seq"]
        self.last_recorded = ev["recorded_at"]
        self.last_line_sha256 = ev.get("line_sha256", self.last_line_sha256)

    def _version(self, ev):
        return {
            "event_id": ev["event_id"],
            "seq": ev["seq"],
            "recorded_at": ev["recorded_at"],
            "occurred_at": ev["occurred_at"],
            "payload": ev["payload"],
            "correction_reason": ev["correction_reason"],
            "retraction": ev["type"] == "event_retracted",
        }

    def _commit_new(self, ev, rec):
        etype, p = ev["type"], ev["payload"]
        field = ID_FIELD[etype]
        ident = p[field] if field else ev["event_id"]
        ent = {
            "id": ident,
            "kind": KIND_OF[etype],
            "type": etype,
            "payload": p,
            "event_id": ev["event_id"],
            "seq": ev["seq"],
            "recorded_at": ev["recorded_at"],
            "occurred_at": ev["occurred_at"],
            "capture": ev["capture"],
            "actor": ev["actor"],
            "source": ev["source"],
            "versions": [self._version(ev)],
            "retracted": False,
        }
        rec["entity"] = ident
        self.ents[ident] = ent
        self.kind_index.setdefault(ent["kind"], {})[ident] = ent
        if etype == "run_recorded":
            self.trial_runs.setdefault(p["trial_id"], []).append(ident)
        self.norm[norm_id(ident)] = ident
        self._register_names(ent)
        self._add_refs(ev["event_id"], etype, p)
        if etype == "journal_initialized":
            self.journal = dict(p)

    def _commit_correction(self, ev, rec):
        orig = self.events[ev["supersedes"]]
        orig["superseded_by"] = ev["event_id"]
        ent = self.ents[orig["entity"]]
        rec["entity"] = ent["id"]
        self._drop_refs(ent["event_id"])
        self._drop_names(ent)
        ent["versions"].append(self._version(ev))
        ent["event_id"] = ev["event_id"]
        if ev["type"] == "event_retracted":
            ent["retracted"] = True
        else:
            ent["payload"] = ev["payload"]
            self._add_refs(ev["event_id"], ent["type"], ev["payload"])
            self._register_names(ent)


def fold(events, upto_seq=None):
    """Replay committed events (no rule checks) into a ``State``."""
    state = State()
    for ev in events:
        if upto_seq is not None and ev["seq"] > upto_seq:
            break
        state.commit(ev)
    return state


def prefix_for_as_of(events, as_of):
    """Largest ``seq`` whose ``recorded_at`` is <= ``as_of`` (0 for none)."""
    last = 0
    for ev in events:
        if ev["recorded_at"] <= as_of:
            last = ev["seq"]
        else:
            break
    return last
