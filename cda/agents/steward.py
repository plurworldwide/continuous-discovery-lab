"""Step 8, Tree Steward: code checks (part A) plus an AI review (part B).

Part A (cda/checks.py) already runs after every agent. Running this module adds
the judgement calls (conflicting evidence, priorities to revisit, kills to propose)
and writes a report the PM can read. It never edits the tree.
"""

from datetime import datetime
from pathlib import Path

from cda.agents.runner import run_agent
from cda.checks import run_checks
from cda.tools import steward_tools
from cda.tree import Tree

LABEL = {"flag": "FLAG", "conflict": "CONFLICT", "revisit": "REVISIT", "kill-proposal": "PROPOSE KILL"}


async def run(tree: Tree, reports: str | Path) -> None:
    flags = run_checks(tree)
    findings: list[dict] = []
    task = "Review the tree.\n\n=== CODE CHECKS ===\n" + ("\n".join(map(str, flags)) or "all clear")
    await run_agent("tree_steward", task, tree, steward_tools(tree, findings), refusals=[],
                    stage="learn", inputs=["tree", "code checks"])

    now = datetime.now()
    lines = [f"# Tree Steward report {now:%Y-%m-%d %H:%M}", "", "## Code checks"]
    lines += [f"- {f}" for f in flags] or ["- all clear"]
    lines += ["", "## Review"]
    for f in findings:
        tag = LABEL[f["kind"]]
        if f["kind"] == "flag":
            lines.append(f"- {tag} {f['node_id']}: {f['issue']}  \n  Suggestion: {f['suggestion']}")
        elif f["kind"] == "conflict":
            lines.append(f"- {tag} {', '.join(f['evidence_ids'])}: {f['explanation']}  \n"
                         f"  Affects: {', '.join(f['affected_nodes']) or '-'}")
        elif f["kind"] == "revisit":
            lines.append(f"- {tag} {f['node_id']}: {f['why']}")
        else:
            lines.append(f"- {tag} {f['node_id']}: {f['reason']}")
    if not findings:
        lines.append("- no issues found")

    reports = Path(reports)
    reports.mkdir(parents=True, exist_ok=True)
    path = reports / f"steward-{now:%Y-%m-%d-%H%M%S}.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nReport written to {path}")
