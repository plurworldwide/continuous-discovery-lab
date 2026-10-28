"""Step 3, Opportunity Finder: clusters evidence into opportunities under the outcome."""

from cda.agents.runner import GateError, run_agent
from cda.tools import opportunity_tools
from cda.tree import Tree


async def run(tree: Tree, solution: str = "", comment: str = "") -> None:
    outcomes = [o for o in tree.of_type("outcome") if o.status == "active"]
    if not outcomes:
        raise GateError("no active outcome: frame one and have the PM approve it first")
    if not tree.of_type("evidence"):
        raise GateError("no evidence yet: collect evidence first")
    refusals: list[dict] = []
    task = f"Find opportunities for outcome {outcomes[0].id} from the evidence in the tree."
    if solution:
        task += f"\n\nA stakeholder proposed this solution; reverse-engineer it:\n{solution}"
    if comment:
        task += f"\n\nThe PM asked you to reconsider the previous opportunities:\n{comment}"
    await run_agent("opportunity_finder", task, tree, opportunity_tools(tree, refusals), refusals,
                    stage="opportunities", inputs=["evidence"])
