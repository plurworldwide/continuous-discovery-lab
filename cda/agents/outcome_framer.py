"""Step 1, Outcome Framer: turns a business challenge into one product outcome (PM approves)."""

from cda.agents.runner import GateError, run_agent
from cda.tools import outcome_tools
from cda.tree import Tree


async def run(tree: Tree, request: str, context: str = "", background: str = "",
              comment: str = "") -> None:
    """background = the scenario brief, the uploaded document or the Analyzer's report.
    comment = the PM's reason when asking the Framer to reconsider."""
    if tree.of_type("outcome"):
        raise GateError("this tree already has an outcome; one tree per outcome")
    refusals: list[dict] = []
    task = (f"Request as stated:\n{request or '(none: propose the most valuable outcome from the background)'}"
            f"\n\nBusiness goal and current metrics:\n{context or '(none given)'}")
    if comment:
        task += f"\n\nThe PM rejected an earlier proposal and asked you to reconsider:\n{comment}"
    if background:
        task += f"\n\n=== BACKGROUND MATERIAL ===\n{background[:60000]}"
    await run_agent("outcome_framer", task, tree, outcome_tools(tree, refusals), refusals,
                    stage="frame", inputs=["request", "background"] if background else ["request"])
