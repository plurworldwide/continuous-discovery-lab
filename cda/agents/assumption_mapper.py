"""Step 6, Assumption Mapper: turns the PM's shortlisted solutions into risky beliefs."""

from cda.agents.runner import GateError, run_agent
from cda.tools import assumption_tools
from cda.tree import Tree


def shortlisted(tree: Tree) -> list[str]:
    """Solutions the PM shortlisted (status in_test) that have no assumptions yet."""
    return [s.id for s in tree.of_type("solution") if s.status == "in_test"
            and not any(c.type == "assumption" and not c.archived for c in tree.children(s.id))]


async def run(tree: Tree, shortlist: list[str] | None = None, comment: str = "") -> None:
    shortlist = shortlist or shortlisted(tree)
    if not shortlist:
        raise GateError("no shortlisted solutions without assumptions: the PM shortlists solutions first")
    for sid in shortlist:
        node = tree.get(sid)
        if node.type != "solution" or node.archived:
            raise GateError(f"{sid} is not a live solution")
    refusals: list[dict] = []
    before = set(tree.nodes)
    task = f"The PM shortlisted these solutions: {', '.join(shortlist)}. Map their assumptions."
    if comment:
        task += f"\n\nThe PM asked you to reconsider the earlier assumption map:\n{comment}"
    await run_agent("assumption_mapper", task, tree, assumption_tools(tree, shortlist, refusals), refusals,
                    stage="assumptions", inputs=shortlist)

    # The leap-of-faith list is computed by code, not by the model: risk = uncertainty x damage.
    new = [n for nid, n in tree.nodes.items() if nid not in before and n.type == "assumption"]
    if new:
        print("\nLeap-of-faith list (riskiest first; desirability wins ties):")
        for a in sorted(new, key=lambda a: (-a.risk, a.category != "desirability")):
            shared = f"  [shared with {', '.join(a.also_applies_to)}]" if a.also_applies_to else ""
            print(f"  risk {a.risk:>2}  {a.id} ({a.parent_id}, {a.category}) {a.statement}{shared}")
