"""Dispatch immutable batches and replay accepted history before any new suggestion."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from gs_common import digest, read_json, require, write_json
from gs_evaluate import annualized_sharpe, evaluate, make_request, make_result, score, verify
from gs_evolve import grammar, propose, rank
from gs_plan import build_plan
from gs_report import publish

ARMS = ("genetic", "random")


def _checkpoint(plan, receipts, validation_seen):
    record = {
        "schema": "genetic_search_checkpoint",
        "schema_version": "1.0",
        "plan_sha256": plan["plan_sha256"],
        "batches": receipts,
        "validation_seen": validation_seen,
    }
    return {**record, "checkpoint_sha256": digest(record)}


def initialize(path, root):
    plan = build_plan(path)
    require(not root.exists() and not root.is_symlink(), "use a new output directory")
    root.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=root.parent) as tmp:
        write_json(Path(tmp) / "search-plan.json", plan)
        write_json(Path(tmp) / "checkpoint.json", _checkpoint(plan, [], False))
        Path(tmp).rename(root)
    return {key: plan[key] for key in ("plan_sha256", "rule_count", "maximum_fold_runs")}


def _freeze(plan, history, generation):
    # Freeze both lists together before any validation requests are released.
    finalists = []
    for arm in ARMS:
        best = rank(p for p in history if p["arm"] == arm)
        for p in best[: plan["limits"]["finalists"]]:
            finalists.append(
                {
                    "arm": arm,
                    "rule": p["rule"],
                    "generation": generation,
                    "parents": [p["rule"]["rule_id"]],
                    "operation": "validate",
                    "development_trial_id": p["trial_id"],
                    "status": "accepted",
                    "reason": None,
                }
            )
    return finalists


@dataclass
class Batch:
    path: Path
    phase: str
    proposals: list
    tasks: list

    @property
    def requests(self):
        return [r for r, _, _ in self.tasks]

    def check(self):
        require(self.path.is_dir() and not self.path.is_symlink(), "missing or unsafe batch")
        for key, data in (("requests", self.requests), ("proposals", self.proposals)):
            require(
                digest(read_json(self.path / f"{key}.json")) == digest(data),
                f"{key}: changed or stale batch",
            )

    def issue(self):
        if self.path.exists() or self.path.is_symlink():
            self.check()
            return
        with TemporaryDirectory(dir=self.path.parent) as tmp:
            write_json(Path(tmp) / "proposals.json", self.proposals)
            write_json(Path(tmp) / "requests.json", self.requests)
            Path(tmp).rename(self.path)

    @property
    def local_digest(self):
        return self.path / "local-digest.json"

    def check_local(self, ordered):
        # External results may arrive in any order, but cannot replace a local attempt.
        if self.local_digest.exists() or self.local_digest.is_symlink():
            require(read_json(self.local_digest) == digest(ordered), "conflicting local results")
        else:
            require(
                not any(self.path.glob("attempt-*.json")),
                "resume interrupted local evaluation first",
            )

    def _evaluate_once(self, plan):
        paths = [self.path / f"attempt-{i:04}.json" for i in range(len(self.tasks))]
        saved = set(self.path.glob("attempt-*.json"))
        require(saved == set(paths[: len(saved)]), "unexpected or missing local attempt")
        sealed = self.local_digest.exists() or self.local_digest.is_symlink()
        require(not sealed or len(saved) == len(paths), "missing local results")
        results = []
        for path, task in zip(paths, self.tasks):
            if path in saved:
                result = read_json(path)
                verify(plan, *task, result)
            else:
                # Charge the fold before dispatch. If interrupted, this failure stands
                # unless the completed result was atomically saved in its place.
                write_json(path, make_result(task[0], {"error": "interrupted"}))
                result = evaluate(plan, *task)
                write_json(path, result)
            results.append(result)
        if sealed:
            self.check_local(results)
        else:
            write_json(self.local_digest, digest(results))
        write_json(self.path / "results.json", results)

    def clean_attempts(self):
        for i in range(len(self.tasks)):
            (self.path / f"attempt-{i:04}.json").unlink(missing_ok=True)

    def execute(self, plan):
        path = self.path / "results.json"
        if path.exists() or path.is_symlink():
            self.check_local(self.ordered(read_json(path)))
        else:
            self._evaluate_once(plan)
        self.clean_attempts()

    def ordered(self, results):
        require(
            isinstance(results, list) and len(results) == len(self.tasks),
            "need exactly one result per requested fold",
        )
        require(
            all(isinstance(r, dict) and isinstance(r.get("run_id"), str) for r in results),
            "invalid results",
        )
        items = {r["run_id"]: r for r in results}
        require(
            len(items) == len(results) and items.keys() == {r["run_id"] for r in self.requests},
            "duplicate, stale or unsolicited run",
        )
        return [items[r["run_id"]] for r in self.requests]


def _trial(plan, proposal, phase):
    arm, rule = proposal["arm"], proposal["rule"]
    seed = plan["seeds"][arm]
    identifier = digest([plan["plan_sha256"], arm, seed, phase, rule["rule_id"]])
    return {**proposal, "phase": phase, "seed": seed, "trial_id": "gst-" + identifier[:24]}


def _summarize(plan, batch, results):
    trials = {
        p["trial_id"]: {**p, "folds": []} for p in batch.proposals if p["status"] == "accepted"
    }
    rates = {key: [] for key in trials}
    for i, ((request, rule, fold), result) in enumerate(zip(batch.tasks, results)):
        summary = verify(plan, request, rule, fold, result)
        rates[request["trial_id"]].extend(row[1] for row in result["payload"].get("rows", []))
        trials[request["trial_id"]]["folds"].append(
            {
                **summary,
                "fold": fold["id"],
                "run_id": request["run_id"],
                "status": result["status"],
                "request_sha256": request["request_sha256"],
                "result_sha256": result["result_sha256"],
                "series_ref": f"{batch.path.name}/results.json#/{i}/payload/rows"
                if result["status"] == "completed"
                else None,
            }
        )
    for t in trials.values():
        t["score"] = score(t["folds"], plan["minimum_round_trips"])
        # A6 requires the annualized statistic of the observed net series.
        # Keep it independent of the median used for parent selection.
        t["pooled_sharpe"] = (
            annualized_sharpe(rates[t["trial_id"]], plan["annualization"]) if t["score"] else None
        )
    return trials


class Search:
    """History is derived from deterministic requests and verified, ordered result arrays."""

    def __init__(self, root):
        self.root = root
        require(root.is_dir() and not root.is_symlink(), "expected a local work directory")
        self.plan = read_json(root / "search-plan.json")
        p = self.plan
        require(
            isinstance(p, dict)
            and p.get("plan_sha256") == digest({k: v for k, v in p.items() if k != "plan_sha256"}),
            "search plan changed",
        )
        state = read_json(root / "checkpoint.json")
        require(
            isinstance(state, dict) and state.get("plan_sha256") == p["plan_sha256"],
            "stale checkpoint",
        )
        self.space = grammar(p, p["catalog"])
        self.history = []
        self.receipts = []
        self.validation = None
        self.runs = 0
        self._restore(state)

    def next_batch(self):
        if self.validation is not None:
            return None
        n = len(self.receipts) + 1
        p = self.plan
        # Selection receives the grammar and observed development evidence only.
        settings = {
            k: p[k]
            for k in (
                "limits",
                "seeds",
                "crossover_probability",
                "mutation_probability",
                "conditions",
                "holding_sessions",
                "max_conditions",
            )
        }
        proposals = propose(settings, self.space, self.history, n)
        phase = "development" if proposals else "validation"
        if phase == "validation":
            proposals = _freeze(p, self.history, n)
            if not proposals:
                return None
        folds = p["development"] if phase == "development" else [p["validation"]]
        tasks = []
        for i, item in enumerate(proposals):
            if item["status"] != "accepted":
                continue
            trial = _trial(p, item, phase)
            proposals[i] = trial
            for fold in folds:
                req = make_request(p, item["rule"], fold, trial["trial_id"], trial["seed"])
                tasks.append((req, item["rule"], fold))
        require(self.runs + len(tasks) <= p["limits"]["fold_runs"], "fold run budget exceeded")
        return Batch(self.root / f"batch-{n:03}", phase, proposals, tasks)

    def _accept(self, batch, results):
        trials = _summarize(self.plan, batch, results)
        if batch.phase == "development":
            self.history.extend(
                trials[p["trial_id"]] if "trial_id" in p else p for p in batch.proposals
            )
        else:
            self.validation = list(zip(trials.values(), results))
        receipt = digest([batch.proposals, batch.requests, results])
        self.receipts.append(receipt)
        self.runs += len(results)
        return receipt

    def _restore(self, state):
        saved = state.get("batches")
        require(
            isinstance(saved, list) and len(saved) <= self.plan["limits"]["generations"] + 1,
            "invalid checkpoint",
        )
        for expected in saved:
            batch = self.next_batch()
            require(batch is not None, "unexpected committed batch")
            batch.check()
            data = read_json(batch.path / "results.json")
            require(digest(data) == digest(batch.ordered(data)), "committed results reordered")
            receipt = self._accept(batch, data)
            require(receipt == expected, "checkpoint/result mismatch")
            marker = batch.path / "receipt.json"
            if marker.exists():
                require(read_json(marker) == receipt, "changed receipt")

        expected_paths = {f"batch-{i + 1:03}" for i in range(len(saved))}
        pending = self.next_batch()
        exposed = self.validation is not None
        if pending:
            if pending.phase == "validation" and (
                pending.path.exists() or state.get("validation_seen") is True
            ):
                exposed = True
            expected_paths.add(pending.path.name)
            require(
                not (pending.path / "receipt.json").exists()
                and not (self.root / "shortlist.json").exists(),
                "stale checkpoint",
            )
        require(
            digest(state) == digest(_checkpoint(self.plan, self.receipts, exposed)),
            "stale checkpoint",
        )
        require(
            all(path.name in expected_paths for path in self.root.glob("batch-*")),
            "unexpected batch or stale checkpoint",
        )

    def issue(self, batch):
        if batch.phase == "validation":
            # Mark access before publishing requests. An interruption here
            # can only resume with these same frozen candidates.
            write_json(self.root / "checkpoint.json", _checkpoint(self.plan, self.receipts, True))

        batch.issue()

    def ingest(self, batch, external):
        path = batch.path / "results.json"
        data = batch.ordered(read_json(external or path))
        batch.check_local(data)
        if external is not None and path.exists():
            require(
                digest(data) == digest(batch.ordered(read_json(path))),
                "conflicting results already present",
            )
        receipt = self._accept(batch, data)
        write_json(path, data)
        batch.clean_attempts()
        # The checkpoint is the commit point. A pending result file can be
        # ingested after a crash without rerunning the evaluator.
        write_json(
            self.root / "checkpoint.json",
            _checkpoint(self.plan, self.receipts, self.validation is not None),
        )
        write_json(batch.path / "receipt.json", receipt)
        batch.local_digest.unlink(missing_ok=True)


def dispatch(args):
    if args.command == "plan":
        return initialize(args.config, args.output_dir)
    search = Search(args.work_dir)
    batch = search.next_batch()
    automatic = args.command == "run"
    if not automatic:
        require(batch is not None, "search already complete")
    while batch:
        if automatic or args.command == "propose":
            search.issue(batch)
        else:
            batch.check()
        if automatic or args.command == "evaluate":
            batch.execute(search.plan)
        if args.command in ("propose", "evaluate"):
            return {"batch": batch.path.name, "phase": batch.phase, "requests": len(batch.tasks)}
        search.ingest(batch, getattr(args, "results", None))
        batch = search.next_batch()
        if batch and not automatic:
            return {
                "committed": len(search.receipts),
                "fold_runs": search.runs,
                "next": batch.phase,
            }
    return publish(search)
