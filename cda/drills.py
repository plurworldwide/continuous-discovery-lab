"""Focused discovery drills: practise one skill in 15-30 minutes.

A drill is a coach workspace on the starter scenario whose tree is pre-built up to
the point the skill needs. Example: the prioritization drill starts with an outcome,
evidence and four opportunities, so the learner only has to prioritize.
"""

import shutil

from cda import scenario
from cda.tree import Tree

LEVELS = ["none", "transcripts", "evidence", "opportunities", "target", "solutions", "assumptions"]

DRILLS = {
    "outcome_framing": {"label": "Outcome framing", "step": "outcome", "seed": "none"},
    "interview": {"label": "Customer interview technique", "step": "interview", "seed": "none"},
    "customer_needs": {"label": "Identifying customer needs", "step": "opportunities", "seed": "transcripts"},
    "opportunity_mapping": {"label": "Opportunity mapping", "step": "opportunities", "seed": "evidence"},
    "prioritization": {"label": "Prioritization", "step": "prioritization", "seed": "opportunities"},
    "ideation": {"label": "Solution ideation", "step": "ideation", "seed": "target"},
    "assumptions": {"label": "Assumption identification", "step": "assumptions", "seed": "solutions"},
    "experiment_design": {"label": "Experiment design", "step": "experiments", "seed": "assumptions"},
    "contradictory_evidence": {"label": "Interpreting contradictory evidence", "step": "opportunities",
                               "seed": "evidence"},
}


def seed(ws, drill: str) -> None:
    """Build the drill's starting tree from the starter scenario's seed."""
    level = LEVELS.index(DRILLS[drill]["seed"])
    if level == 0:
        return
    from cda.workspace import STARTER               # local import: workspace imports this module
    data = scenario.starter().hidden.seed
    for t in (STARTER / "transcripts").glob("*.md"):
        shutil.copy(t, ws.transcripts / t.name)

    tree = Tree(ws.tree_path)
    by = "scenario-seed"
    out = tree.add(dict(type="outcome", status="active", **data.outcome), by=by)
    if level < LEVELS.index("evidence"):
        return
    ev = {}
    for e in data.evidence:
        node = tree.add(dict(type="evidence", category="synthetic", verbatim=True, quote=e["quote"],
                             source=e["source"], source_ref=f"transcripts/{e['source']}.md",
                             segment=e["segment"], confidence=e["confidence"],
                             limitations="simulated customer (practice scenario)"), by=by)
        ev[e["key"]] = node.id
    if level < LEVELS.index("opportunities"):
        return
    opp = {}
    for o in data.opportunities:
        node = tree.add(dict(type="opportunity", parent_id=out.id, phrasing=o["phrasing"],
                             opp_type=o["opp_type"], segment=o["segment"],
                             evidence_ids=[ev[k] for k in o["evidence"]]), by=by)
        opp[o["key"]] = node.id
    if level < LEVELS.index("target"):
        return
    target = data.solutions[0]["opportunity"] if data.solutions else data.opportunities[0]["key"]
    tree.set_status(opp[target], "active", by=by, reason="drill starts with this target selected")
    if level < LEVELS.index("solutions"):
        return
    sol = {}
    for s in data.solutions:
        node = tree.add(dict(type="solution", parent_id=opp[s["opportunity"]],
                             description=s["description"], sol_type=s["sol_type"]), by=by)
        sol[s["key"]] = node.id
    first = next(iter(sol.values()))
    tree.set_status(first, "in_test", by=by, reason="drill starts with this solution shortlisted")
    if level < LEVELS.index("assumptions"):
        return
    for a in data.assumptions:
        tree.add(dict(type="assumption", parent_id=sol[a["solution"]], category=a["category"],
                      statement=a["statement"], uncertainty=a["uncertainty"],
                      damage_if_wrong=a["damage_if_wrong"]), by=by)
