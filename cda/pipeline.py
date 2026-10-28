"""Agent 1's run control: the eight discovery stages, their state, and the PM gates.

State is computed from the tree every time, never stored separately, so the
pipeline can't drift from what is actually in the tree. A stage is:

  done      its output exists
  ready     it can run now
  waiting   a PM decision is needed first (approve, select, shortlist, log in)
  blocked   an earlier stage is not done yet

`autorun` runs ready stages one after another. At a gate it stops for the PM, or,
on autopilot, lets the AI decide (see autopilot.py). It also stops when the PM
presses Pause (checked between stages) or when a stage makes no progress.

A live product (URL) starts with research instead of a goal: desk research on
public sources, then a UX walkthrough, and only then outcome framing, from both.
"""

from cda import autopilot, pm
from cda.agents import (analyzer, assumption_mapper, desk_research, experiment_designer, opportunity_finder,
                        outcome_framer, prioritizer, solution_generator, steward, synthesizer)
from cda import browser
from cda.agents.runner import GateError
from cda.tree import Tree, TreeError

LATER = [
    ("opportunities", "Opportunity identification", "Opportunity Finder"),
    ("prioritize", "Prioritization", "Prioritizer"),
    ("solutions", "Solution exploration", "Solution Generator"),
    ("assumptions", "Assumption mapping", "Assumption Mapper"),
    ("experiments", "Experiment design", "Experiment Designer"),
    ("learn", "Learning and iteration", "Tree Steward"),
]
STAGES = [("frame", "Outcome framing", "Outcome Framer"),
          ("evidence", "Evidence collection", "Research Agent"), *LATER]
URL_STAGES = [("research", "Desk research", "Research Agent"),
              ("walkthrough", "UX walkthrough", "Analyzer"),
              ("frame", "Outcome framing", "Outcome Framer"), *LATER]
KEYS = list(dict.fromkeys(k for k, _, _ in URL_STAGES + STAGES))
MAX_AUTORUN_STEPS = 30


def stages_for(ws) -> list[tuple[str, str, str]]:
    return URL_STAGES if ws.kind == "url" else STAGES

# Which agents' nodes a restart archives, per stage.
OWNERS = {
    "research": {"research-agent"},
    "walkthrough": {"analyzer"},
    "evidence": {"interview-synthesizer", "document-synthesizer", "analyzer", "research-agent"},
    "opportunities": {"opportunity-finder"},
    "solutions": {"solution-generator"},
    "assumptions": {"assumption-mapper"},
    "experiments": {"experiment-designer"},
}


def background(ws) -> str:
    """What the Outcome Framer reads besides the request."""
    from cda.scenario import public_text
    if ws.kind == "document":
        return ws.document_text()
    if ws.kind == "url":
        parts = [("DESK RESEARCH (public sources)", ws.latest_report("research")),
                 ("UX WALKTHROUGH (expert observation)", ws.latest_report("analysis"))]
        return "\n\n".join(f"=== {title} ===\n{text}" for title, text in parts if text)
    return public_text(ws.public())


def _steps(tree: Tree, stage: str) -> list:
    return [d for d in tree.of_type("decision") if d.kind == "step" and d.stage == stage]


def pending_sources(ws, tree: Tree) -> list[str]:
    """Transcripts or documents no live evidence step has read yet."""
    done = {i for d in _steps(tree, "evidence") for i in d.inputs}
    folder = "docs" if ws.kind == "document" else "transcripts"
    return [s for s in ws.sources() if f"{folder}/{s}" not in done]


def _outcome(tree):
    outs = tree.of_type("outcome")
    return outs[0] if outs else None


def _target(tree):
    active = [o for o in tree.of_type("opportunity") if o.status == "active"]
    return active[0] if active else None


def _stage_state(ws, tree: Tree, key: str) -> tuple[str, str]:
    """(state, detail) for one stage, ignoring earlier stages."""
    out = _outcome(tree)
    if key == "research":
        return ("done", "company brief written") if _steps(tree, "research") else \
               ("ready", "research the product, company, blog, socials and reviews")
    if key == "walkthrough":
        if _steps(tree, "walkthrough"):
            return "done", "walkthrough recorded"
        if ws.autopilot:
            return "ready", "explore the public pages in the Analyzer's Chrome window"
        if browser.is_running():
            return "ready", "explore the product in the open Chrome window"
        return "waiting", "open the browser and log in (or turn on autopilot to explore public pages)"

    if key == "frame":
        if not out:
            return "ready", "frame the business challenge as one product outcome"
        if out.status == "proposed":
            return "waiting", f"approve or reject the proposed outcome {out.id}"
        return "done", f"{out.id}: {out.metric}"

    if key == "evidence":
        pending = pending_sources(ws, tree)
        evidence = tree.of_type("evidence")
        if pending:
            return "ready", f"{len(pending)} source(s) not read yet: {', '.join(pending)}"
        if not evidence:
            if ws.kind == "url":
                return "waiting", "open the browser, log in to the product, then run the Analyzer"
            return "waiting", "no sources: add transcripts or a document"
        return "done", f"{len(evidence)} pieces of evidence"

    opps = [o for o in tree.of_type("opportunity") if out and o.parent_id == out.id]
    if key == "opportunities":
        return ("done", f"{len(opps)} top-level opportunities") if opps else \
               ("ready", "cluster the evidence into opportunities")

    target = _target(tree)
    if key == "prioritize":
        if len(opps) >= 2 and any(o.rank is None for o in opps):
            return "ready", f"compare {len(opps)} opportunities"
        if not target:
            top = min(opps, key=lambda o: o.rank or 99) if opps else None
            return "waiting", (f"accept the recommendation ({top.id}) or select another target"
                               if top else "no opportunities")
        return "done", f"target: {target.id}"

    if key == "solutions":
        sols = [s for s in tree.children(target.id) if s.type == "solution" and not s.archived] if target else []
        if not sols:
            return "ready", f"explore solutions for {target.id}"
        if not any(s.status in ("in_test", "committed") for s in sols):
            return "waiting", "shortlist the solutions worth testing"
        return "done", f"{len(sols)} solutions, {sum(s.status == 'in_test' for s in sols)} shortlisted"

    if key == "assumptions":
        todo = assumption_mapper.shortlisted(tree)
        return ("ready", f"map assumptions for {', '.join(todo)}") if todo else \
               ("done", f"{len(tree.of_type('assumption'))} assumptions")

    if key == "experiments":
        todo = experiment_designer.critical(tree)
        return ("ready", f"design tests for {', '.join(todo)}") if todo else \
               ("done", f"{len(tree.of_type('experiment'))} experiments")

    # learn: the Steward reviews whenever anything changed since its last review
    reviews = _steps(tree, "learn")
    last_review = max((d.created_at for d in reviews), default=None)
    last_change = max((n.history[-1].at for n in tree.nodes.values()
                       if n.type != "decision" and n.history), default=None)
    if last_review and (not last_change or last_change <= last_review):
        return "done", "tree reviewed since the last change"
    return "ready", "review the tree for conflicts, weak spots and what to revisit"


def status(ws) -> list[dict]:
    tree = ws.tree()
    out, blocked = [], False
    for key, label, agent in stages_for(ws):
        if blocked:
            out.append(dict(key=key, label=label, agent=agent, state="blocked", detail=""))
            continue
        state, detail = _stage_state(ws, tree, key)
        out.append(dict(key=key, label=label, agent=agent, state=state, detail=detail))
        if state != "done" and key != "learn":
            blocked = True
    return out


def next_stage(ws) -> dict | None:
    """The first stage that is not done, or None when the cycle is complete."""
    return next((s for s in status(ws) if s["state"] != "done"), None)


async def run_stage(ws, key: str, comment: str = "", request: str = "", context: str = "",
                    count: int | None = None, approver=None) -> None:
    """Run one stage's agent. Gates are checked by each agent before any tokens are spent.
    approver = how the Analyzer asks the PM (not used on autopilot)."""
    tree = ws.tree()
    if key == "research":
        await desk_research.run(ws)
    elif key == "walkthrough":
        await analyzer.run(ws, approver or analyzer.autopilot_denies, autopilot=ws.autopilot)
    elif key == "frame":
        pub = ws.public()
        if pub and not request:
            request = pub.challenge
            context = context or "; ".join(pub.objectives + pub.known_metrics)
        await outcome_framer.run(tree, request, context, background(ws), comment=comment)
    elif key == "evidence":
        pending = pending_sources(ws, tree)
        if not pending:
            raise GateError("every source has been read; add a transcript or run the Analyzer")
        mode = "document" if ws.kind == "document" else "interview"
        await synthesizer.run(tree, ws.source_path(pending[0]), mode)
    elif key == "opportunities":
        await opportunity_finder.run(tree, comment=comment)
    elif key == "prioritize":
        await prioritizer.run(tree, comment=comment)
    elif key == "solutions":
        await solution_generator.run(tree, count=count, comment=comment)
    elif key == "assumptions":
        await assumption_mapper.run(tree, comment=comment)
    elif key == "experiments":
        await experiment_designer.run(tree, comment=comment)
    elif key == "learn":
        await steward.run(tree, ws.reports)
    else:
        raise GateError(f"no stage '{key}'")


async def autorun(ws, should_pause, approver=None) -> str:
    """Run until a PM decision is needed (none on autopilot), the PM pauses, or the cycle is complete."""
    last = None
    for _ in range(MAX_AUTORUN_STEPS):
        if should_pause():
            return "paused by the PM between stages"
        stage = next_stage(ws)
        if stage is None:
            return "cycle complete: add evidence or record experiment results to continue"
        if (stage["key"], stage["state"], stage["detail"]) == last:
            return f"stopped: {stage['label']} made no progress (see the console)"
        last = (stage["key"], stage["state"], stage["detail"])
        if stage["state"] == "waiting":
            if not ws.autopilot:
                return f"waiting for you: {stage['detail']}"
            print(f"\n>>> Gate: {stage['detail']} (autopilot decides)")
            print(f"    {await autopilot.decide(ws, stage)}")
            continue
        print(f"\n>>> Stage: {stage['label']} ({stage['agent']}): {stage['detail']}")
        await run_stage(ws, stage["key"], approver=approver)
    return "stopped after the maximum number of steps; press Run again to continue"


def restart(ws, key: str, reason: str) -> str:
    """Undo a stage's output by archiving it (never deleting), so the stage can run again."""
    if len(reason.strip()) < 10:
        raise TreeError("restarting a stage needs a real reason (10+ characters)")
    tree = ws.tree()
    archived: list[str] = []
    if key == "frame":
        out = _outcome(tree)
        if not out:
            raise TreeError("there is no outcome to restart")
        archived = tree.archive(out.id, by="pm", reason=f"restart framing: {reason}")
    elif key == "prioritize":
        out = _outcome(tree)
        if not out:
            raise TreeError("there is no outcome")
        tree.clear_ranks(out.id, by="pm", reason=reason)
    elif key in OWNERS:
        for n in list(tree.nodes.values()):
            if n.archived or n.owner not in OWNERS[key]:
                continue
            if n.type == "experiment" and n.status == "completed":
                continue                        # a recorded result is evidence; keep it
            archived += tree.archive(n.id, by="pm", reason=f"restart {key}: {reason}")
    elif key != "learn":
        raise TreeError(f"no stage '{key}'")
    for d in _steps(tree, key):                 # the old journal entries stay readable, marked archived
        if not d.archived:
            tree.archive(d.id, by="pm", reason=f"stage restarted: {reason}")
    what = f"restarted stage '{key}'" + (f", archived {len(set(archived))} node(s)" if archived else "")
    return pm.log_decision(tree, f"{what}: {reason}", [])


async def reconsider(ws, key: str, comment: str) -> None:
    """Ask a stage's agent to redo its work in light of the PM's comment."""
    if len(comment.strip()) < 10:
        raise GateError("tell the agent what to reconsider (10+ characters)")
    if key in ("research", "walkthrough", "evidence", "learn"):
        raise GateError(f"'{key}' has nothing to reconsider; restart it or add sources instead")
    restart(ws, key, f"reconsider: {comment}")
    await run_stage(ws, key, comment=comment)
