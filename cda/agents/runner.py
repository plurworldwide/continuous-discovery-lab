"""The one place where an agent is configured and run.

Every agent = a prompt file + a list of tools + the same locked-down options.
After each run, the Steward's code checks run automatically: that is the
"any write to the tree triggers the Steward" event, without an event bus yet.

A run with a `stage` is a workflow step: the agent also gets report_step, and the
runner saves one Decision Journal entry that combines the agent's own account
(summary, rationale, alternatives, uncertainty, next action) with what code saw
(inputs, tools used, nodes created or changed). Explanations are inspectable
records, not a claim to show the model's hidden reasoning.

Two agents need more than tree tools:
  - the Builder gets file tools, fenced to its app folder by a permission callback
  - the Analyzer gets a browser (an external MCP server), behind an approval gate
Both pass `can_use_tool`: then every tool NOT listed in allowed_tools is checked
by that callback in code before it runs.
"""

from pathlib import Path

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKError,
    ResultMessage,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
    create_sdk_mcp_server,
    query,
)

from cda.checks import run_checks
from cda.config import MAX_BUDGET_USD, MODEL
from cda.tree import Tree, TreeError

PROMPTS = Path(__file__).parent / "prompts"

# Appended to every workflow step's prompt: the Decision Journal entry.
STEP_NOTE = """

When your work is done, call report_step exactly once, as your last action: what you
decided, why, the evidence ids that most informed it, the alternatives you rejected
and why, what remains uncertain (evidence gaps, weak sources), and the discovery
activity you recommend next. Be concise and specific; do not claim certainty you lack."""


class GateError(Exception):
    """A precondition is not met (e.g. the PM has not selected a target yet).

    Checked in code BEFORE the agent runs, so no tokens are spent on a refusal.
    """


def _sandbox() -> Path:
    folder = Path("data") / "agent-sandbox"
    folder.mkdir(parents=True, exist_ok=True)
    return folder.resolve()


def load_prompt(agent: str) -> str:
    return (PROMPTS / f"{agent}.md").read_text(encoding="utf-8")


def _summarize(tool_input: dict) -> str:
    """One readable line per tool call for the terminal."""
    for key in ("quote", "phrasing", "metric", "what", "issue", "reason", "observation",
                "element", "url", "file_path", "pattern", "summary", "explanation", "why"):
        if key in tool_input:
            return str(tool_input[key])[:160]
    for key in ("solutions", "assumptions", "ranking", "experiments", "potential_opportunities"):
        if key in tool_input:
            return f"{len(tool_input[key])} {key}"
    return str(tool_input)[:120]


def _short(name: str) -> str:
    return name.removeprefix("mcp__tree__").removeprefix("mcp__browser__")


async def run_agent(agent: str, task: str, tree: Tree | None, tools: list, refusals: list[dict], *,
                    builtin_tools: list[str] | None = None, allow_builtin: bool = False,
                    cwd: str | Path | None = None, extra_mcp: dict | None = None, can_use_tool=None,
                    budget_usd: float = MAX_BUDGET_USD, max_turns: int = 30,
                    check_tree: bool = True, show_tree: bool = True,
                    stage: str | None = None, inputs: list[str] | None = None,
                    system_prompt: str | None = None, quiet: bool = False) -> str:
    """Run one agent on one task. Prints its tool calls, refusals and the Steward's flags.

    Returns the agent's final reply text.
    """
    say = (lambda *a, **k: None) if quiet else print
    step: dict = {}
    tools = list(tools)
    if stage and tree is not None:
        from cda.tools import step_tool          # local import: tools imports the tree, not the runner
        tools.append(step_tool(tree, step))

    mcp = dict(extra_mcp or {})
    if tools:
        mcp["tree"] = create_sdk_mcp_server(name="tree", tools=tools)
    allowed = [f"mcp__tree__{t.name}" for t in tools]
    if allow_builtin:
        allowed += builtin_tools or []          # e.g. WebSearch, allowed without a callback
    options = ClaudeAgentOptions(
        model=MODEL,
        system_prompt=(system_prompt or load_prompt(agent)) + (STEP_NOTE if stage else ""),
        tools=builtin_tools or [],                           # no built-in tools unless granted
        mcp_servers=mcp,
        allowed_tools=allowed,
        # Without a callback, anything not allowed is denied. With one, it decides.
        permission_mode="default" if can_use_tool else "dontAsk",
        can_use_tool=can_use_tool,
        # A neutral, empty working folder: Claude Code loads auto-memory and project notes
        # for the working directory, and agents must never see the developer's notes.
        cwd=str(cwd) if cwd else str(_sandbox()),
        env={"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"},
        setting_sources=[],
        max_turns=max_turns,
        max_budget_usd=budget_usd,
    )
    prompt = f"{task}\n\n=== CURRENT TREE ===\n{tree.outline()}" if show_tree and tree else task
    before = {nid: len(n.history) for nid, n in tree.nodes.items()} if tree else {}
    used: list[str] = []

    say(f"\n=== {agent} ===")
    final = ""
    try:
        async for message in query(prompt=prompt, options=options):
            if isinstance(message, AssistantMessage):
                for block in message.content:
                    if isinstance(block, ToolUseBlock):
                        name = _short(block.name)
                        if name not in used:
                            used.append(name)
                        say(f"  -> {name}: {_summarize(block.input)}")
                    elif isinstance(block, TextBlock):
                        say(f"\nAGENT: {block.text}")
            elif isinstance(message, UserMessage) and isinstance(message.content, list):
                for block in message.content:
                    if isinstance(block, ToolResultBlock) and block.is_error:
                        text = block.content if isinstance(block.content, str) else \
                            " ".join(c.get("text", "") for c in block.content or [])
                        say(f"     x {text[:300]}")
            elif isinstance(message, ResultMessage):
                final = message.result or ""
                say(f"\n[done: {message.num_turns} turns, cost ${message.total_cost_usd or 0:.4f}]")
    except ClaudeSDKError as e:
        # Every write so far went through tree.py and was validated, so a failed
        # run never leaves a half-written node behind.
        say(f"\nRUN FAILED: {e}")

    if refusals:
        say(f"\nRefused ({len(refusals)}):")
        for r in refusals:
            say(f"  - \"{r['what'].strip(chr(34))}\"  ({r['reason']})")

    if stage and tree is not None:
        artifacts = [nid for nid, n in tree.nodes.items()
                     if n.type != "decision" and len(n.history) != before.get(nid, -1)]
        _journal(tree, agent, stage, step, final, inputs or [], used, artifacts, refusals)

    if check_tree and tree is not None:
        flags = run_checks(tree)
        say(f"\nTree Steward checks: {len(flags) or 'all clear'}")
        for f in flags:
            say(f"  {f}")
    return final


def _journal(tree: Tree, agent: str, stage: str, step: dict, final: str, inputs: list[str],
             used: list[str], artifacts: list[str], refusals: list[dict]) -> None:
    """Save the step as a Decision Journal entry. If the agent never called report_step,
    its final reply stands in, and the entry says so."""
    summary = step.get("summary") or (final.strip()[:400] or f"{agent} ran without a summary")
    alternatives = list(step.get("alternatives", []))
    alternatives += [f"refused: {r['what']} ({r['reason']})" for r in refusals]
    evidence = [e for e in step.get("evidence_ids", [])
                if e in tree.nodes and tree.nodes[e].type == "evidence"]
    try:
        tree.add(dict(type="decision", kind="step", decided_by=agent, stage=stage,
                      what_changed=summary if len(summary) >= 5 else f"{agent}: {summary}",
                      rationale=step.get("rationale") or "(the agent did not report a rationale)",
                      alternatives=alternatives, uncertainty=step.get("uncertainty"),
                      next_action=step.get("next_action"), evidence_ids=evidence,
                      inputs=inputs, tools_used=[t for t in used if t != "report_step"],
                      artifacts=artifacts), by=agent)
    except TreeError as e:
        print(f"(could not write the journal entry: {e})")
