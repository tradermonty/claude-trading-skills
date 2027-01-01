"""Fold an event log into the effective journal state.

``State`` is built by replaying events in ``seq`` order. An as-of view is the prefix
``seq <= k``, because ``recorded_at`` never decreases. Corrections replace an entity's
payload but keep every earlier version, so a snapshot taken before a correction shows
the original values and reasons.
"""

from __future__ import annotations

from journal_io import StoreError, canonical_bytes, sha256_hex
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


def pivot_edges(ent):
    """(from, to) hypothesis pairs of a pivot decision across every version of it."""
    out = set()
    for ver in ent["versions"]:
        p = ver["payload"]
        if "from_hypothesis_id" in p and "to_hypothesis_id" in p:
            out.add((p["from_hypothesis_id"], p["to_hypothesis_id"]))
    return out


def parent_links(hyp):
    """Parent hypothesis IDs of a hypothesis across every version of it."""
    return {
        ver["payload"]["parent_hypothesis_id"]
        for ver in hyp["versions"]
        if ver["payload"].get("parent_hypothesis_id")
    }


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

    def recorded_reference(self, version, field, kind):
        """Resolve a stored reference, retaining subsequently retracted history."""
        ent = self.ents.get(version["payload"][field])
        if ent is None or ent["kind"] != kind:
            raise StoreError(
                "validation_failed",
                f"line {version['seq']}: {field} does not resolve to a {kind}",
            )
        return ent

    def exists_any(self, ident):
        return ident in self.ents

    def of_kind(self, kind):
        """Effective entities of a kind in declaration order."""
        return [e for e in self.kind_index.get(kind, {}).values() if not e["retracted"]]

    @staticmethod
    def ranking_version(ent, deciding):
        """Version of ``ent`` at which its current deciding value was last set.

        ``deciding(payload)`` returns the fields that decide a selection (for a scope:
        family, completeness and ``covers_since``). The result is the earliest version in
        the trailing run of versions whose deciding value equals the current one: the
        original record when no correction changed it. A correction that only rewords
        other fields therefore keeps the record's rank. Retraction markers carry no
        payload and never rank.
        """
        versions = [v for v in ent["versions"] if not v["retraction"]]
        best = versions[-1]
        current = deciding(best["payload"])
        for ver in reversed(versions[:-1]):
            if deciding(ver["payload"]) != current:
                break
            best = ver
        return best

    def latest_effective(self, kind, deciding, match=None):
        """Effective entity of ``kind`` whose ranking version has the highest seq.

        Declaration order is not the latest effective record: a correction that changes
        an entity's deciding value sets that value at the correction's sequence number.
        """
        best = best_seq = None
        for ent in self.of_kind(kind):
            if match is not None and not match(ent):
                continue
            seq = self.ranking_version(ent, deciding)["seq"]
            if best is None or seq > best_seq:
                best, best_seq = ent, seq
        return best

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

    # ---- membership over every version (seen periods are monotonic) ----------
    # Superseded versions count: an entity that was ever a member keeps contributing what
    # was seen through it. Current membership above still drives counts and lists.

    def _ever(self, ent, key):
        if ent is None:
            return set()
        return {v["payload"][key] for v in ent["versions"] if v["payload"].get(key)}

    def hypotheses_ever_of_revision(self, rev_id):
        return self._ever(self.ents.get(rev_id), "hypothesis_id")

    def hypotheses_ever_of_trial(self, trial_id):
        out = set()
        for rev_id in self._ever(self.ents.get(trial_id), "revision_id"):
            out |= self.hypotheses_ever_of_revision(rev_id)
        return out

    def families_ever_of_hypothesis(self, hyp_id):
        return self._ever(self.ents.get(hyp_id), "family_id")

    def hypotheses_ever_of_family(self, fam_id):
        """Hypotheses that belong or ever belonged to the family, retracted ones included."""
        return [
            h
            for h in self.kind_index.get("hypothesis", {}).values()
            if fam_id in self._ever(h, "family_id")
        ]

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

    def families_of(self, ident, _seen=frozenset()):
        """Every family an entity relates to (empty when none). The one shared relation helper.

        Direct family-scoped entities resolve through ``family_of``. Entities that point at
        others (selections, views, rejections, decisions, questions, notes, aliases and the
        records that answer them) inherit the families of what they point at; a rejection or
        a pivot may relate to several. ``_seen`` guards against reference loops.
        """
        ent = self.ents.get(ident)
        if ent is None or ident in _seen:
            return set()
        seen = _seen | {ident}
        kind, p = ent["kind"], ent["payload"]
        direct = self.family_of(ident)
        if direct is not None:
            return {direct}
        if kind in ("scope", "estimate", "selection"):
            return {p["family_id"]}
        if kind == "view":
            return {self.family_of_hypothesis(p["hypothesis_id"])} - {None}
        if kind == "rejection":
            return self._union(p["target_ids"], seen)
        if kind == "reopen":
            return self.families_of(p["rejection_id"], seen)
        if kind == "unblock":
            return self.families_of(p["block_id"], seen)
        if kind == "resolution":
            return self.families_of(p["question_id"], seen)
        if kind == "decision":
            names = ("target_id", "revision_id", "from_hypothesis_id", "to_hypothesis_id")
            return self._union([p.get(name) for name in names], seen)
        if kind in ("alias", "question", "note"):
            return self._union([p.get("target_id")], seen)
        return set()

    def _union(self, idents, seen):
        out = set()
        for ident in idents:
            if ident:
                out |= self.families_of(ident, seen)
        return out

    def in_scope(self, ident, families):
        """Whether an entity belongs in a view of ``families``. One with no family always does."""
        related = self.families_of(ident)
        return not related or bool(related & families)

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
        # A retracted or corrected pivot still carries what was seen: no later write unsees
        # data, so every version's edge counts.
        for ent in self.kind_index.get("decision", {}).values():
            for frm, to in pivot_edges(ent):
                pivots.setdefault(to, []).append(frm)
        seen = set()
        todo = [hyp_id]
        while todo:
            cur = todo.pop()
            hyp = self.kind_index.get("hypothesis", {}).get(cur)
            if hyp is None:
                continue
            nxt = list(pivots.get(cur, []))
            nxt.extend(parent_links(hyp))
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
            "batch": (ev.get("batch") or {}).get("id"),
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
            "batch": (ev.get("batch") or {}).get("id"),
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
            # The occurrence date follows the effective payload. Keep the original
            # capture, sequence and batch for deciding when a run was imported.
            ent["occurred_at"] = ev["occurred_at"]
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
