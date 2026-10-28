"""Step 5, Solution Generator: widens the option set for the PM's target opportunity."""

from cda.agents.runner import GateError, run_agent
from cda.tools import solution_tools
from cda.tree import Tree


def target(tree: Tree) -> str:
    active = [o for o in tree.of_type("opportunity") if o.status == "active"]
    if not active:
        raise GateError("no target opportunity: the PM selects one first")
    return active[0].id


async def run(tree: Tree, opportunity_id: str | None = None, count: int | None = None,
              comment: str = "") -> None:
    """count = how many solutions the PM wants (default: 3 to 5)."""
    opportunity_id = opportunity_id or target(tree)
    opp = tree.get(opportunity_id)
    if opp.type != "opportunity" or opp.archived:
        raise GateError(f"{opportunity_id} is not a live opportunity")
    if opp.status != "active":
        raise GateError(f"{opportunity_id} is '{opp.status}'. The PM selects the target first:\n"
                        f"  python -m cda status {opportunity_id} active --reason \"...\"")
    if count is not None and not 1 <= count <= 7:
        raise GateError("ask for 1 to 7 solutions")
    refusals: list[dict] = []
    task = (f"Target opportunity {opportunity_id}: \"{opp.phrasing}\" ({opp.opp_type}).\n"
            f"Its evidence ids: {', '.join(opp.evidence_ids) or 'none'} (quotes are in the tree below).\n"
            f"Number of solutions: {count if count else '3 to 5'}.")
    if comment:
        task += f"\n\nThe PM asked you to reconsider the earlier solutions:\n{comment}"
    await run_agent("solution_generator", task, tree,
                    solution_tools(tree, opportunity_id, refusals, count), refusals,
                    stage="solutions", inputs=[opportunity_id])
