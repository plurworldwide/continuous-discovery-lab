"""Autopilot: the AI also takes the decisions at the gates, so a cycle runs end to end.

Without autopilot the pipeline stops at every gate for the PM. With it:
  - outcome proposed      -> accepted as proposed (its open questions are logged as uncertainty)
  - target opportunity    -> the Prioritizer's recommendation (rank 1)
  - shortlist solutions   -> the Discovery Lead agent picks 1-3 and says why
  - UX walkthrough        -> the Analyzer explores public pages on its own (see analyzer.py)

Every autopilot decision is a Decision Journal entry with decided_by "autopilot" or
"discovery-lead": rationale, alternatives and uncertainty, like any agent step. It
can still never validate anything: only real experiment results can, and it has none.
"""

from claude_agent_sdk import tool

from cda.agents.runner import GateError, run_agent
from cda.config import LEAD_BUDGET_USD
from cda.tools import _refused, _reply
from cda.tree import Tree


def _log(tree: Tree, by: str, stage: str, what: str, rationale: str, alternatives: list[str],
         uncertainty: str, evidence: list[str] | None = None) -> None:
    tree.add(dict(type="decision", kind="decision", decided_by=by, stage=stage, what_changed=what,
                  rationale=rationale, alternatives=alternatives, uncertainty=uncertainty or None,
                  evidence_ids=[e for e in evidence or [] if e in tree.nodes and tree.nodes[e].type == "evidence"]),
             by=by)


def _last_step(tree: Tree, stage: str):
    steps = [d for d in tree.of_type("decision") if d.kind == "step" and d.stage == stage]
    return steps[-1] if steps else None


def approve_outcome(tree: Tree) -> str:
    out = next(o for o in tree.of_type("outcome") if o.status == "proposed")
    tree.set_status(out.id, "active", by="autopilot", reason="autopilot accepted the proposed outcome")
    step = _last_step(tree, "frame")
    _log(tree, "autopilot", "frame", f"approved outcome {out.id}: {out.metric}",
         f"Accepted the Outcome Framer's proposal (confidence {out.confidence}). A PM would verify the "
         "baseline and the causal chain with real data before committing.",
         step.alternatives if step else [], "; ".join(out.open_questions))
    return f"autopilot approved {out.id}"


def select_target(tree: Tree) -> str:
    out = tree.of_type("outcome")[0]
    opps = [o for o in tree.children(out.id) if o.type == "opportunity" and not o.archived]
    if not opps:
        raise GateError("no opportunities to choose from")
    top = min(opps, key=lambda o: (o.rank or 99, o.id))
    tree.set_status(top.id, "active", by="autopilot", reason="autopilot accepted the Prioritizer's recommendation")
    step = _last_step(tree, "prioritize")
    others = [f"{o.id} (#{o.rank}): {o.rank_rationale or o.phrasing}" for o in opps if o.id != top.id]
    _log(tree, "autopilot", "prioritize", f"selected target {top.id}: {top.phrasing}",
         top.rank_rationale or "the only opportunity", others,
         step.uncertainty if step else "", top.evidence_ids)
    return f"autopilot selected {top.id}"


async def shortlist(tree: Tree) -> str:
    """The Discovery Lead chooses which solutions are worth testing first."""
    target = next(o for o in tree.of_type("opportunity") if o.status == "active")
    sols = [s for s in tree.children(target.id) if s.type == "solution" and not s.archived and s.status == "proposed"]
    if not sols:
        raise GateError("no proposed solutions to shortlist")
    ids = [s.id for s in sols]
    picked: dict = {}

    @tool(
        "shortlist",
        "Choose the 1 to 3 solutions worth mapping assumptions for and testing first.",
        {"type": "object",
         "properties": {
             "solution_ids": {"type": "array", "items": {"type": "string", "enum": ids}, "minItems": 1, "maxItems": 3},
             "rationale": {"type": "string", "description": "Why these, in terms of the opportunity and the outcome"},
             "rejected": {"type": "array", "items": {"type": "object",
                          "properties": {"solution_id": {"type": "string", "enum": ids}, "why": {"type": "string"}},
                          "required": ["solution_id", "why"], "additionalProperties": False}},
             "uncertainty": {"type": "string", "description": "What could make this the wrong shortlist"}},
         "required": ["solution_ids", "rationale", "rejected", "uncertainty"], "additionalProperties": False})
    async def shortlist_tool(args):
        if len(set(args["solution_ids"])) != len(args["solution_ids"]):
            return _refused("each solution once")
        picked.update(args)
        return _reply("shortlist recorded")

    task = (f"Target opportunity {target.id}: \"{target.phrasing}\". Choose which of its solutions "
            f"({', '.join(ids)}) to shortlist for assumption mapping and testing.")
    await run_agent("discovery_lead", task, tree, [shortlist_tool], [], budget_usd=LEAD_BUDGET_USD,
                    max_turns=4, check_tree=False)
    if not picked:
        raise GateError("the Discovery Lead did not choose a shortlist; shortlist solutions yourself")
    for sid in picked["solution_ids"]:
        tree.set_status(sid, "in_test", by="discovery-lead", reason=f"shortlisted: {picked['rationale'][:200]}")
    _log(tree, "discovery-lead", "solutions", f"shortlisted {', '.join(picked['solution_ids'])}",
         picked["rationale"], [f"{r['solution_id']}: {r['why']}" for r in picked["rejected"]], picked["uncertainty"])
    return f"Discovery Lead shortlisted {', '.join(picked['solution_ids'])}"


async def decide(ws, stage: dict) -> str:
    """Take the decision a waiting stage needs, or explain why autopilot cannot."""
    tree = ws.tree()
    if stage["key"] == "frame":
        return approve_outcome(tree)
    if stage["key"] == "prioritize":
        return select_target(tree)
    if stage["key"] == "solutions":
        return await shortlist(tree)
    raise GateError(f"autopilot cannot decide this one: {stage['detail']}")
