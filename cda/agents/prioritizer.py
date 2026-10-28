"""Step 4, Prioritizer: recommends which sibling opportunity to explore first.

It ranks (an order, not a score), rates each lens in words, names what to defer and
what could change its mind. The PM accepts the recommendation or overrides it.
"""

from cda.agents.runner import GateError, run_agent
from cda.tools import prioritization_tools
from cda.tree import Tree


def default_parent(tree: Tree) -> str:
    outcomes = tree.of_type("outcome")
    if not outcomes:
        raise GateError("no outcome in the tree")
    return outcomes[0].id


async def run(tree: Tree, parent_id: str | None = None, comment: str = "") -> dict:
    parent_id = parent_id or default_parent(tree)
    siblings = [n for n in tree.children(parent_id) if n.type == "opportunity" and not n.archived]
    if len(siblings) < 2:
        raise GateError(f"{parent_id} has {len(siblings)} live opportunity child(ren); nothing to compare")

    refusals: list[dict] = []
    report: dict = {}
    task = f"Recommend which of the {len(siblings)} live sibling opportunities under {parent_id} to explore first."
    if comment:
        task += f"\n\nThe PM asked you to reconsider your previous recommendation:\n{comment}"
    await run_agent("opportunity_prioritizer", task, tree,
                    prioritization_tools(tree, parent_id, report, refusals), refusals,
                    stage="prioritize", inputs=["opportunities", "evidence"])
    if report:
        print(f"\nRecommended: {report['recommended']}")
        print(f"Criteria: {report['criteria']}")
        for d in report["deferred"]:
            print(f"Deferred {d['opportunity_id']}: {d['why']}")
        print("Could change the ranking:\n  " + "\n  ".join(report["uncertainties"]))
        if report.get("moves"):
            print("What moved:\n  " + "\n  ".join(report["moves"]))
    return report
