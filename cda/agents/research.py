"""Research Agent, part 2: public customer feedback (app-store reviews, forums).

It searches the web with the built-in WebSearch tool, reads pages through fetch_page,
and may only record words that really appear on a page it fetched. Those become
public_feedback evidence: customers speaking, but self-selected and unverified.
"""

from cda.agents.runner import GateError, run_agent
from cda.tools import public_feedback_tools
from cda.tree import Tree


async def run(tree: Tree, product: str, focus: str = "") -> None:
    if len(product.strip()) < 3:
        raise GateError("name the product (or its category) to search reviews for")
    refusals: list[dict] = []
    task = (f"Find public customer feedback about: {product}\n"
            f"{('Focus on: ' + focus) if focus else ''}\n"
            "Record 5 to 12 pieces from at least two different sites.")
    await run_agent("research_agent", task, tree, public_feedback_tools(tree, refusals), refusals,
                    builtin_tools=["WebSearch"], allow_builtin=True, max_turns=40,
                    stage="evidence", inputs=[f"public web: {product}"])
