"""PM decision rights. Every action here is logged as a Decision node.

Shared by the command line and the web app, so both record decisions the same way.
"""

import shutil
from datetime import datetime
from pathlib import Path

from cda.tree import Tree, TreeError


def log_decision(tree: Tree, what: str, evidence_ids: list[str]) -> str:
    evidence = [e for e in evidence_ids if e in tree.nodes and tree.nodes[e].type == "evidence"]
    d = tree.add(dict(type="decision", what_changed=what, evidence_ids=evidence), by="pm")
    return f"logged {d.id}: {what}"


def set_status(tree: Tree, node_id: str, new_status: str, reason: str) -> str:
    node = tree.get(node_id)
    old = node.status
    tree.set_status(node_id, new_status, by="pm", reason=reason)
    return log_decision(tree, f"{node_id} {old} -> {new_status}: {reason}", node.evidence_ids)


def archive(tree: Tree, node_id: str, reason: str) -> str:
    node = tree.get(node_id)
    branch = tree.archive(node_id, by="pm", reason=reason)
    return log_decision(tree, f"archived {', '.join(branch)}: {reason}", node.evidence_ids)


def edit(tree: Tree, node_id: str, fields: dict, reason: str) -> str:
    tree.edit(node_id, fields, by="pm", reason=reason)
    return log_decision(tree, f"edited {node_id} ({', '.join(fields)}): {reason}", [])


def record_result(tree: Tree, experiment_id: str, result: str, result_kind: str) -> str:
    """The PM reports what a test showed. Real results come only from the PM, never from an agent."""
    exp = tree.record_result(experiment_id, result, result_kind, by="pm")
    return log_decision(tree, f"{experiment_id} completed ({result_kind}): {result}", exp.evidence_ids)


def add_node(tree: Tree, data: dict, by: str = "pm") -> str:
    """A node the PM or learner writes personally (the coach mode's main way of working)."""
    if data.get("type") in ("decision", None):
        raise TreeError("decisions are logged by actions, not added directly")
    if data.get("type") == "experiment" and data.get("status", "proposed") not in ("proposed", "running"):
        raise TreeError("add the experiment first, then record its result")
    node = tree.add(data, by=by)
    log_decision(tree, f"added {node.id} ({node.type})", node.evidence_ids)
    return node.id


def start_over(tree_path: str | Path, reports: str | Path, archive: str | Path, reason: str) -> str:
    """Archive the whole tree (and its reports) and start an empty one.

    Nothing is deleted: everything moves to <archive>/<timestamp>/ with a
    reason.txt, so an abandoned tree can still be read or restored.
    """
    tree_path, reports = Path(tree_path), Path(reports)
    if len(reason.strip()) < 10:
        raise TreeError("starting over needs a real reason (10+ characters)")
    if not tree_path.exists():
        raise TreeError("the tree is already empty")

    folder = Path(archive) / f"{tree_path.stem}-{datetime.now():%Y%m%d-%H%M%S}"
    folder.mkdir(parents=True)
    shutil.move(str(tree_path), folder / tree_path.name)
    if reports.exists():
        for report in reports.glob("*.md"):
            shutil.move(str(report), folder / report.name)
    (folder / "reason.txt").write_text(f"{datetime.now():%Y-%m-%d %H:%M} by pm\n{reason}\n",
                                       encoding="utf-8")
    return f"tree archived to {folder.as_posix()}; starting from an empty tree"
