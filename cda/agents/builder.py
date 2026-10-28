"""Builder: vibecodes the workspace's app from a chat message, optionally tied to a tree node.

Unlike the discovery agents it gets real file tools (Read, Write, Edit, Glob, Grep),
but only inside the workspace's app/ folder: a permission callback checks every
path in code before the tool runs. It cannot touch the tree or any other file.
"""

import json
from datetime import datetime
from pathlib import Path

from claude_agent_sdk import PermissionResultAllow, PermissionResultDeny

from cda.agents.runner import GateError, run_agent
from cda.config import BUILDER_BUDGET_USD

FILE_TOOLS = ["Read", "Write", "Edit", "Glob", "Grep"]
HISTORY = 6        # earlier exchanges sent along, so "make it blue" has context


def inside(base: Path, path: str | None) -> bool:
    """True when path (absolute or relative to base) resolves inside base."""
    if not path:
        return True                    # Glob/Grep without a path search the working folder
    p = Path(path)
    resolved = (p if p.is_absolute() else base / p).resolve()
    return resolved.is_relative_to(base.resolve())


def folder_gate(base: Path):
    async def gate(tool_name: str, tool_input: dict, _context):
        if tool_name not in FILE_TOOLS:
            return PermissionResultDeny(message=f"{tool_name} is not available to the Builder")
        path = tool_input.get("file_path") or tool_input.get("path")
        if not inside(base, path):
            return PermissionResultDeny(message=f"{path} is outside the app folder; work only in ./")
        return PermissionResultAllow()
    return gate


def node_context(ws, node_id: str) -> str:
    tree = ws.tree()
    node = tree.get(node_id)
    lines = [f"The PM linked this request to {node.id} ({node.type})."]
    if node.type == "solution":
        opp = tree.get(node.parent_id)
        lines += [f"Solution: {node.description}", f"It addresses: \"{opp.phrasing}\""]
        asms = sorted((a for a in tree.children(node.id) if a.type == "assumption" and not a.archived),
                      key=lambda a: -a.risk)
        if asms:
            lines.append("Its riskiest assumptions (a prototype should help test these):")
            lines += [f"  - {a.id} risk {a.risk} ({a.category}): {a.statement}" for a in asms[:5]]
    elif node.type == "assumption":
        lines += [f"Assumption to test: {node.statement} ({node.category}, risk {node.risk})",
                  f"Solution: {tree.get(node.parent_id).description}"]
    elif node.type == "opportunity":
        lines.append(f"Opportunity: \"{node.phrasing}\"")
    return "\n".join(lines)


def load_log(ws) -> list[dict]:
    return json.loads(ws.builder_log.read_text(encoding="utf-8")) if ws.builder_log.exists() else []


async def run(ws, message: str, node_id: str | None = None) -> None:
    if ws.kind == "url":
        raise GateError("a live-product workspace has no app to build; use the Analyzer")
    if len(message.strip()) < 3:
        raise GateError("tell the Builder what to change")
    log = load_log(ws)

    parts = []
    if log:
        parts.append("Earlier in this chat:\n" + "\n".join(
            f"PM: {e['message']}\nYou: {e['reply']}" for e in log[-HISTORY:]))
    if node_id:
        parts.append(node_context(ws, node_id))
    parts.append(f"PM's request now:\n{message}")

    reply = await run_agent("builder", "\n\n".join(parts), ws.tree(), tools=[], refusals=[],
                            builtin_tools=FILE_TOOLS, cwd=ws.app, can_use_tool=folder_gate(ws.app),
                            budget_usd=BUILDER_BUDGET_USD, max_turns=40,
                            check_tree=False, show_tree=False)

    log.append({"at": datetime.now().isoformat(timespec="seconds"), "message": message,
                "node_id": node_id, "reply": reply or "(no reply: see the console)"})
    ws.builder_log.write_text(json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")
