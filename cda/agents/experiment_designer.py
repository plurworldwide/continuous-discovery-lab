"""Step 7, Experiment Designer: proposes cheap tests for the riskiest assumptions.

It only proposes. Running a test and recording its result are separate steps,
so a proposed test can never be mistaken for evidence.
"""

from cda.agents.runner import GateError, run_agent
from cda.tools import experiment_tools
from cda.tree import Tree

CRITICAL_RISK = 12      # uncertainty x damage at or above this is worth testing first
MAX_PER_RUN = 4


def critical(tree: Tree) -> list[str]:
    """Untested assumptions without an experiment, riskiest first. Code picks them, not the model."""
    candidates = [a for a in tree.of_type("assumption") if a.status in ("untested", "testing")
                  and not any(c.type == "experiment" and not c.archived for c in tree.children(a.id))]
    candidates.sort(key=lambda a: (-a.risk, a.category != "desirability"))
    risky = [a for a in candidates if a.risk >= CRITICAL_RISK]
    return [a.id for a in (risky or candidates[:2])][:MAX_PER_RUN]


async def run(tree: Tree, assumption_ids: list[str] | None = None, comment: str = "") -> None:
    assumption_ids = assumption_ids or critical(tree)
    if not assumption_ids:
        raise GateError("no untested assumptions without an experiment: map assumptions first")
    for aid in assumption_ids:
        if tree.get(aid).type != "assumption":
            raise GateError(f"{aid} is not an assumption")
    refusals: list[dict] = []
    task = (f"Design the cheapest useful test for each of these critical assumptions: "
            f"{', '.join(assumption_ids)}. Riskiest first.")
    if comment:
        task += f"\n\nThe PM asked you to reconsider the earlier experiments:\n{comment}"
    await run_agent("experiment_designer", task, tree, experiment_tools(tree, assumption_ids, refusals),
                    refusals, stage="experiments", inputs=assumption_ids)
