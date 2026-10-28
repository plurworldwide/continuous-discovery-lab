"""The tree: the single source of truth that every agent reads and writes.

Agents never edit the JSON file. They call these functions, which enforce the
rules that need more than one node: parents must exist and be the right type,
evidence links must point at real Evidence, and nothing is ever deleted.
Swap the storage later (git, a graph DB) by changing only this file.
"""

import json
import os
from pathlib import Path

from pydantic import ValidationError

from cda.models import Assessment, Node, StatusChange, node_adapter


class TreeError(ValueError):
    """A write that breaks a tree rule. The message says which rule."""


ID_PREFIX = {
    "outcome": "out", "evidence": "ev", "opportunity": "opp",
    "solution": "sol", "assumption": "asm", "experiment": "exp", "decision": "dec",
}

# Which node type may hang under which. None = no parent allowed.
ALLOWED_PARENTS = {
    "outcome": {None},
    "evidence": {None},                 # evidence is linked, not parented
    "opportunity": {"outcome", "opportunity"},
    "solution": {"opportunity"},        # never directly under an outcome
    "assumption": {"solution"},
    "experiment": {"assumption"},       # level 4: tests of an assumption
    "decision": {None},
}

# Fields the PM may edit after creation. Everything else changes through its own
# action (status, rank, result) so that each change keeps its meaning in the history.
EDITABLE = {
    "outcome": {"metric", "measurement", "baseline", "target", "window", "open_questions"},
    "evidence": {"context", "limitations", "segment"},
    "opportunity": {"phrasing", "segment", "assumptions", "reach_estimate", "evidence_ids"},
    "solution": {"description", "addresses", "mechanism", "implementation", "drawbacks", "evidence_ids"},
    "assumption": {"statement", "uncertainty", "damage_if_wrong", "validation_approach", "evidence_ids"},
    "experiment": {"establishes", "participants", "success_signal", "failure_signal",
                   "limitations", "decision_if_success", "decision_if_failure", "cost"},
}


class Tree:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.nodes: dict[str, Node] = {}
        if self.path.exists():
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            for item in raw["nodes"]:
                node = node_adapter.validate_python(item)
                self.nodes[node.id] = node

    # --- reading --------------------------------------------------------------

    def get(self, node_id: str) -> Node:
        if node_id not in self.nodes:
            raise TreeError(f"no node with id '{node_id}'")
        return self.nodes[node_id]

    def of_type(self, node_type: str, include_archived: bool = False) -> list[Node]:
        return [n for n in self.nodes.values()
                if n.type == node_type and (include_archived or not n.archived)]

    def children(self, node_id: str) -> list[Node]:
        return [n for n in self.nodes.values() if n.parent_id == node_id]

    # --- writing --------------------------------------------------------------

    def add(self, data: dict, by: str) -> Node:
        """Validate and add a new node. The tree assigns the id."""
        node = self._add(data, by)
        self._save()
        return node

    def add_many(self, items: list[dict], by: str) -> list[Node]:
        """All or nothing: if any item breaks a rule, none of them are added."""
        backup = dict(self.nodes)
        try:
            added = [self._add(item, by) for item in items]
        except TreeError:
            self.nodes = backup
            raise
        self._save()
        return added

    def set_rank(self, parent_id: str, ranking: list[tuple[str, str]],
                 not_now: set[str], by: str, assessments: dict[str, dict] | None = None) -> list[str]:
        """Force-rank ALL live sibling opportunities under one parent.

        ranking is an ordered list of (opportunity_id, rationale); position 1 first.
        Returns human-readable lines describing what moved since the last rank.
        """
        siblings = {n.id for n in self.children(parent_id)
                    if n.type == "opportunity" and not n.archived}
        ids = [oid for oid, _ in ranking]
        if len(ids) != len(set(ids)):
            raise TreeError("an opportunity appears twice: ties are not allowed")
        if set(ids) != siblings:
            missing, extra = siblings - set(ids), set(ids) - siblings
            raise TreeError(f"rank exactly the live siblings of {parent_id}. "
                            f"missing: {sorted(missing)}, not siblings: {sorted(extra)}")
        if not not_now <= siblings:
            raise TreeError("not_now may only contain ranked sibling ids")

        moves = []
        for position, (oid, rationale) in enumerate(ranking, start=1):
            node = self.nodes[oid]
            if node.rank != position:
                moves.append(f"{oid}: {node.rank or 'unranked'} -> {position}")
            node.rank, node.rank_rationale, node.not_now = position, rationale, oid in not_now
            if assessments and oid in assessments:
                node.assessment = Assessment(**assessments[oid])
            node.history.append(StatusChange(by=by, from_status=node.status, to_status=node.status,
                                             reason=f"ranked #{position}: {rationale}"))
        self._save()
        return moves

    def clear_ranks(self, parent_id: str, by: str, reason: str) -> None:
        """Forget a ranking (restarting the prioritization stage). History keeps it."""
        for n in self.children(parent_id):
            if n.type == "opportunity" and n.rank is not None:
                n.history.append(StatusChange(by=by, from_status=n.status, to_status=n.status,
                                              reason=f"rank #{n.rank} cleared: {reason}"))
                n.rank, n.rank_rationale, n.assessment, n.not_now = None, None, None, False
        self._save()

    def edit(self, node_id: str, fields: dict, by: str, reason: str) -> Node:
        """Change descriptive fields. The old values go into the history: every version is kept."""
        old = self.get(node_id)
        if old.archived:
            raise TreeError(f"'{node_id}' is archived; it cannot be edited")
        allowed = EDITABLE.get(old.type, set())
        bad = set(fields) - allowed
        if bad:
            raise TreeError(f"cannot edit {sorted(bad)} on a {old.type}; editable: {sorted(allowed)}")
        for ev_id in fields.get("evidence_ids", []):
            if self.get(ev_id).type != "evidence":
                raise TreeError(f"'{ev_id}' is not an evidence node")
        data = old.model_dump()
        previous = {k: data[k] for k in fields}
        if previous == fields:
            raise TreeError("nothing changed")
        data.update(fields)
        data["history"].append(dict(by=by, from_status=old.status, to_status=old.status,
                                    reason=f"edited: {reason}", previous=previous))
        try:
            new = node_adapter.validate_python(data)
        except ValidationError as e:
            raise TreeError(f"invalid edit: {e.errors()[0]['msg']}") from e
        self.nodes[node_id] = new
        self._save()
        return new

    def record_result(self, experiment_id: str, result: str, result_kind: str, by: str) -> Node:
        """Complete an experiment with its result. Real or synthetic is stated, never implied."""
        exp = self.get(experiment_id)
        if exp.type != "experiment":
            raise TreeError(f"'{experiment_id}' is not an experiment")
        if exp.archived:
            raise TreeError(f"'{experiment_id}' is archived")
        if exp.status == "completed":
            raise TreeError(f"'{experiment_id}' already has a result; propose a new experiment instead")
        if len(result.strip()) < 10:
            raise TreeError("describe the result (10+ characters)")
        data = exp.model_dump()
        data.update(status="completed", result=result.strip(), result_kind=result_kind)
        data["history"].append(dict(by=by, from_status=exp.status, to_status="completed",
                                    reason=f"{result_kind} result recorded"))
        try:
            new = node_adapter.validate_python(data)
        except ValidationError as e:
            raise TreeError(f"invalid result: {e.errors()[0]['msg']}") from e
        self.nodes[experiment_id] = new
        self._save()
        return new

    def outline(self) -> str:
        """The live tree as indented text: what agents and the PM read."""
        lines: list[str] = []

        def walk(node, depth):
            pad = "  " * depth
            if node.type == "outcome":
                c = node.causal_chain
                target = (f"{node.baseline} -> {node.target} by {node.window}"
                          if node.baseline is not None else "baseline unknown")
                lines.append(f"{pad}OUTCOME {node.id} [{node.status}] {node.metric}: {target}")
                lines.append(f"{pad}  causal chain: if {c.behavior} increases, "
                             f"{c.business_metric} moves, because {c.because}")
            elif node.type == "opportunity":
                rank = f" rank {node.rank}{' (not now)' if node.not_now else ''}" if node.rank else ""
                seg = f" segment: {node.segment};" if node.segment else ""
                lines.append(f"{pad}OPPORTUNITY {node.id} [{node.status}{rank}] ({node.opp_type}) "
                             f"\"{node.phrasing}\"{seg} evidence: {', '.join(node.evidence_ids) or 'NONE'}")
            elif node.type == "solution":
                dup = f" duplicate of {node.duplicate_of}" if node.duplicate_of else ""
                lines.append(f"{pad}SOLUTION {node.id} [{node.status}] ({node.sol_type}{dup}) {node.description}")
            elif node.type == "assumption":
                also = f" also: {', '.join(node.also_applies_to)}" if node.also_applies_to else ""
                lines.append(f"{pad}ASSUMPTION {node.id} [{node.status}] {node.category} "
                             f"u{node.uncertainty} d{node.damage_if_wrong} risk {node.risk}{also}: "
                             f"{node.statement}")
            elif node.type == "experiment":
                result = f" RESULT ({node.result_kind}): {node.result}" if node.result else ""
                lines.append(f"{pad}EXPERIMENT {node.id} [{node.status}] {node.method}: "
                             f"{node.establishes} | success: {node.success_signal} | "
                             f"failure: {node.failure_signal}{result}")
            for child in self.children(node.id):
                if not child.archived:
                    walk(child, depth + 1)

        for root in self.of_type("outcome"):
            walk(root, 0)
        evidence = self.of_type("evidence")
        if evidence:
            lines.append("EVIDENCE")
            for ev in evidence:
                form = "quote" if ev.verbatim else "described"
                lines.append(f"  {ev.id} [{ev.category}, {form}, {ev.confidence}, {ev.segment}, "
                             f"{ev.source_ref}] \"{ev.quote}\"")
        decisions = self.of_type("decision")
        if decisions:
            lines.append("DECISIONS")
            for d in decisions:
                stage = f" [{d.stage}]" if d.stage else ""
                lines.append(f"  {d.id} {d.created_at:%Y-%m-%d} {d.kind} by {d.decided_by}{stage}: "
                             f"{d.what_changed}")
        return "\n".join(lines) or "(empty tree)"

    def _add(self, data: dict, by: str) -> Node:
        node_type = data.get("type")
        if node_type not in ID_PREFIX:
            raise TreeError(f"unknown node type '{node_type}'")

        data = {**data, "id": self._next_id(node_type), "owner": by}
        try:
            node = node_adapter.validate_python(data)      # single-node rules (models.py)
        except ValidationError as e:
            raise TreeError(f"invalid {node_type}: {e.errors()[0]['msg']}") from e

        self._check_structure(node)                          # cross-node rules (here)
        node.history.append(StatusChange(by=by, from_status=None,
                                         to_status=node.status, reason="created"))
        self.nodes[node.id] = node
        return node

    def set_status(self, node_id: str, to_status: str, by: str, reason: str) -> Node:
        """Change status and record why. Re-validates, so illegal statuses fail."""
        old = self.get(node_id)
        if old.archived:
            raise TreeError(f"'{node_id}' is archived; it cannot change status")
        if old.type == "assumption" and to_status in ("supported", "refuted"):
            real = [c for c in self.children(node_id) if c.type == "experiment"
                    and c.status == "completed" and c.result_kind == "real" and not c.archived]
            if not real:
                raise TreeError(f"'{node_id}' can only be {to_status} by a completed experiment with a "
                                "real result. Simulated results and opinions never validate an assumption.")
        if old.type == "experiment" and to_status == "completed":
            raise TreeError("record the experiment's result to complete it")
        data = old.model_dump()
        data["status"] = to_status
        data["history"].append(dict(by=by, from_status=old.status,
                                    to_status=to_status, reason=reason))
        try:
            new = node_adapter.validate_python(data)
        except ValidationError as e:
            raise TreeError(f"cannot set '{node_id}' to '{to_status}': {e.errors()[0]['msg']}") from e
        self.nodes[node_id] = new
        self._save()
        return new

    def archive(self, node_id: str, by: str, reason: str) -> list[str]:
        """Archive a node and its whole branch. Returns the archived ids."""
        if len(reason.strip()) < 10:
            raise TreeError("archiving needs a real reason (10+ characters)")
        branch = self._branch(node_id)
        for nid in branch:
            node = self.nodes[nid]
            node.archived = True
            node.archived_reason = reason
            node.history.append(StatusChange(by=by, from_status=node.status,
                                             to_status=node.status, reason=f"archived: {reason}"))
        self._save()
        return branch

    # There is deliberately no delete(). Sunk-cost bias feeds on amnesia.

    # --- internals ------------------------------------------------------------

    def _check_structure(self, node: Node) -> None:
        if node.type == "outcome" and self.of_type("outcome"):
            raise TreeError("one tree per outcome: this tree already has one")

        allowed = ALLOWED_PARENTS[node.type]
        if node.parent_id is None:
            if None not in allowed:
                raise TreeError(f"a {node.type} needs a parent")
        else:
            parent = self.get(node.parent_id)
            if parent.type not in allowed:
                raise TreeError(f"a {node.type} cannot hang under a {parent.type}")
            if parent.archived:
                raise TreeError(f"parent '{parent.id}' is archived")

        for ev_id in node.evidence_ids:
            if self.get(ev_id).type != "evidence":
                raise TreeError(f"'{ev_id}' is not an evidence node")

        for sol_id in getattr(node, "also_applies_to", []):
            if self.get(sol_id).type != "solution":
                raise TreeError(f"'{sol_id}' is not a solution")

    def _branch(self, node_id: str) -> list[str]:
        self.get(node_id)
        out, stack = [], [node_id]
        while stack:
            nid = stack.pop()
            out.append(nid)
            stack.extend(c.id for c in self.children(nid))
        return out

    def _next_id(self, node_type: str) -> str:
        prefix = ID_PREFIX[node_type]
        nums = [int(i.split("-")[1]) for i in self.nodes if i.startswith(prefix + "-")]
        return f"{prefix}-{max(nums, default=0) + 1:03d}"

    def _save(self) -> None:
        """Write to a temp file, then swap it in: a crash never leaves half a tree."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"nodes": [n.model_dump(mode="json") for n in self.nodes.values()]}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)
