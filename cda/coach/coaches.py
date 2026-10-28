"""The step coaches, the experiment result reveal, and the end-of-session review.

Rules the PRD asks for, enforced in code rather than only in prompts:
  - feedback cites what the learner actually did: every quoted observation must be
    found in the learner's own words or nodes, or the feedback is refused
  - challenge before suggesting: a model answer is refused on the first coaching
    turn of a step unless the learner asked for a hint
  - ideation: no alternative solutions before the learner has tried, unless a hint is asked
  - scores are tied to observed performance, or left unscored (null)
  - simulated test results come only from the scenario's predefined results, never
    invented to favour the learner's solution
"""

from claude_agent_sdk import tool

from cda import coach, drills, scenario
from cda.agents.runner import GateError, load_prompt, run_agent
from cda.coach import COMPETENCIES, COMPETENCY_OF, RUBRIC, journal, simulator
from cda.config import COACH_BUDGET_USD, LEARNING_COACH_BUDGET_USD
from cda.text import normalize
from cda.tools import _refused, _reply
from cda.tree import Tree

LEARNER = "learner"                  # owner of every node the learner writes
HIDDEN_FOR = {"interview", "opportunities", "tree_review", "reflection"}   # may judge against hidden truths
MAX_NODE_COMMENTS = 10
INCONCLUSIVE = ("Inconclusive: this practice scenario has no recorded result for a test like this. "
                "Redesign it so that both success and failure would be clearly observable.")


# --- what the learner actually did --------------------------------------------

def learner_work(tree: Tree) -> str:
    """The text of every node the learner wrote personally."""
    parts = []
    for n in tree.nodes.values():
        if n.owner != LEARNER:
            continue
        d = n.model_dump()
        for key in ("metric", "measurement", "phrasing", "description", "statement", "quote",
                    "establishes", "participants", "success_signal", "failure_signal",
                    "addresses", "mechanism", "validation_approach", "rank_rationale"):
            if d.get(key):
                parts.append(f"[{n.id}] {d[key]}")
        if n.type == "outcome":
            c = n.causal_chain
            parts.append(f"[{n.id}] if {c.behavior} increases, {c.business_metric} moves, because {c.because}")
        parts += [f"[{n.id}] {q}" for q in getattr(n, "assumptions", [])]
    return "\n".join(parts)


def learner_material(ws, tree: Tree) -> str:
    """Everything a coach may quote as 'observed': the learner's nodes, messages and questions."""
    state = coach.load_state(ws)
    said = [m["text"] for s in state["steps"].values() for m in s["messages"] if m["role"] == "user"]
    asked = [t["text"] for iv in simulator.list_all(ws) for t in iv["turns"] if t["role"] == "interviewer"]
    decisions = [d.what_changed for d in tree.of_type("decision")]
    return "\n".join([learner_work(tree), *said, *asked, *decisions])


def observed_ok(text: str, material: str) -> bool:
    return len(text.strip()) >= 8 and normalize(text) in normalize(material)


# --- step coaching ------------------------------------------------------------

def feedback_tool(material: str, competency: str | None, allow_model_answer: bool, why_not: str,
                  out: dict):
    @tool(
        "give_feedback",
        "Reply to the learner. Challenge first; cite what they actually did.",
        {
            "type": "object",
            "properties": {
                "reply": {"type": "string",
                          "description": "What you say to the learner: questions and challenges first, short"},
                "strengths": {"type": "array", "items": {
                    "type": "object", "properties": {
                        "observed": {"type": "string", "description": "The learner's EXACT words or node text"},
                        "why": {"type": "string"}},
                    "required": ["observed", "why"], "additionalProperties": False}},
                "issues": {"type": "array", "items": {
                    "type": "object", "properties": {
                        "observed": {"type": "string", "description": "The learner's EXACT words or node text"},
                        "issue": {"type": "string"},
                        "question": {"type": "string", "description": "A probing question that helps them see it"}},
                    "required": ["observed", "issue", "question"], "additionalProperties": False}},
                "model_answer": {"type": "string",
                                 "description": "Only when allowed: an example of a strong answer"},
                "score": {"type": "object", "properties": {
                    "competency": {"type": "string", "enum": list(COMPETENCIES)},
                    "score": {"type": ["integer", "null"], "minimum": 1, "maximum": 5},
                    "observed": {"type": "string"},
                    "rationale": {"type": "string"}},
                    "required": ["competency", "score", "observed", "rationale"], "additionalProperties": False},
            },
            "required": ["reply", "strengths", "issues"],
            "additionalProperties": False,
        },
    )
    async def give_feedback(args):
        for item in args["strengths"] + args["issues"]:
            if not observed_ok(item["observed"], material):
                return _refused(f"'{item['observed'][:80]}' is not something the learner wrote or did. "
                                "Quote their exact words or node text.")
        if args.get("model_answer") and not allow_model_answer:
            return _refused(f"no model answer yet: {why_not}. Challenge with questions instead.")
        score = args.get("score")
        if score:
            if score["competency"] != competency:
                return _refused(f"this step can only score {competency or 'nothing'}")
            if score["score"] is not None and not observed_ok(score["observed"], material):
                return _refused("a score must rest on something the learner did: quote it, or set score to null")
        out.update(args)
        return _reply("feedback delivered")

    return give_feedback


def _step_context(ws, tree: Tree, step: str, hint: bool) -> str:
    pub = ws.public()
    parts = []
    if pub:
        parts.append("=== SCENARIO BRIEF (fictional practice product) ===\n" + scenario.public_text(pub))
    elif ws.kind == "document":
        parts.append("=== PRODUCT CASE (excerpt) ===\n" + ws.document_text()[:20000])
    elif ws.kind == "url":
        parts.append(f"=== LIVE PRODUCT ===\n{ws.url}\n{ws.latest_report('analysis')[:8000]}")
    if ws.drill:
        parts.append(f"=== DRILL === {drills.DRILLS[ws.drill]['label']}: coach only this skill.")
    parts.append("=== THE LEARNER'S TREE (nodes owned by 'learner' are their own work; "
                 "'scenario-seed' nodes were given to them) ===\n" + tree.outline())
    if step == "interview":
        done = [iv for iv in simulator.list_all(ws) if iv["ended"]]
        if done:
            iv = done[-1]
            parts.append(f"=== LATEST INTERVIEW (the learner is the Interviewer; customer: "
                         f"{iv['persona_name']}, {iv['segment']}) ===\n{simulator.transcript_text(iv)}")
    if step in HIDDEN_FOR and ws.hidden():
        h = ws.hidden()
        parts.append("=== HIDDEN SCENARIO TRUTHS: NEVER reveal or hint at these directly. Use them only "
                     "to judge what the learner missed, and ask questions that lead them to look. ===\n"
                     + scenario.problems_text(h)
                     + ("\nConflicting evidence planted in the scenario:\n- " + "\n- ".join(h.conflicting_evidence)
                        if h.conflicting_evidence else ""))
    focus = journal.recent_focus()
    if focus:
        parts.append("=== THE LEARNER'S RECURRING MISTAKES FROM EARLIER SESSIONS (watch for these) ===\n" + focus)
    history = coach.messages(ws, step)[-12:]
    if history:
        parts.append("=== THIS STEP'S CONVERSATION SO FAR ===\n" + "\n".join(
            f"{'LEARNER' if m['role'] == 'user' else 'COACH'}: {m['text']}" for m in history))
    parts.append(f"Hint requested: {'yes' if hint else 'no'}")
    return "\n\n".join(parts)


async def coach_step(ws, step: str, message: str, hint: bool = False) -> dict:
    """The learner sends a message (or asks for review); the step's coach replies."""
    if step == "tree_review":
        return await review_tree(ws, message)
    if step not in COMPETENCY_OF or step in ("scenario", "reflection"):
        raise GateError(f"no coach for '{step}'")
    message = message.strip() or "Please review my work on this step."
    tree = Tree(ws.tree_path)
    coached_before = any(m["role"] == "coach" for m in coach.messages(ws, step))
    allow, why_not = True, ""
    if not (hint or coached_before):
        allow, why_not = False, "this is the first coaching turn on this step and no hint was asked"
    if step == "ideation" and not hint and not any(
            n.type == "solution" and n.owner == LEARNER and not n.archived for n in tree.nodes.values()):
        allow, why_not = False, "the learner has not written their own solutions yet"

    coach.add_message(ws, step, "user", message, hint=hint)
    material = learner_material(ws, tree)
    out: dict = {}
    system = load_prompt("coach_rules") + "\n\n" + load_prompt(f"coach_{step}")
    task = (_step_context(ws, tree, step, hint)
            + f"\n\n=== THE LEARNER NOW SAYS ===\n{message}"
            + f"\n\nModel answer allowed this turn: {'yes' if allow else 'no (' + why_not + ')'}")
    reply = await run_agent(f"coach_{step}", task, None,
                            [feedback_tool(material, COMPETENCY_OF[step], allow, why_not, out)], [],
                            system_prompt=system, budget_usd=COACH_BUDGET_USD, max_turns=6,
                            check_tree=False, show_tree=False, quiet=True)
    text = out.get("reply") or reply.strip() or "(the coach had no reply; try again)"
    return coach.add_message(ws, step, "coach", text, feedback=out or None)


# --- the whole tree: a review with comments pinned to nodes ------------------------

def node_text(n) -> str:
    """Everything written on one node, for checking that a comment quotes that node."""
    d = n.model_dump()
    parts = [str(d[k]) for k in ("metric", "measurement", "phrasing", "description", "statement", "establishes",
                                  "participants", "success_signal", "failure_signal", "addresses", "mechanism",
                                  "validation_approach", "segment") if d.get(k)]
    if n.type == "outcome":
        c = n.causal_chain
        parts.append(f"if {c.behavior} increases, {c.business_metric} moves, because {c.because}")
    return "\n".join(parts + list(getattr(n, "assumptions", [])))


def tree_review_tool(tree: Tree, material: str, out: dict):
    """Comments must be pinned to a real node and quote that node's own text."""
    @tool(
        "give_tree_review",
        "Review the learner's whole Opportunity Solution Tree. Pin specific comments to nodes.",
        {
            "type": "object",
            "properties": {
                "summary": {"type": "string",
                            "description": "What you tell the learner: the overall verdict and the one thing to fix first"},
                "strengths": {"type": "array", "items": {
                    "type": "object", "properties": {
                        "observed": {"type": "string", "description": "The learner's EXACT words from a node"},
                        "why": {"type": "string"}},
                    "required": ["observed", "why"], "additionalProperties": False}},
                "node_comments": {"type": "array", "maxItems": MAX_NODE_COMMENTS, "items": {
                    "type": "object", "properties": {
                        "node_id": {"type": "string"},
                        "observed": {"type": "string", "description": "EXACT words from that node"},
                        "kind": {"type": "string", "enum": ["issue", "strength", "question"]},
                        "comment": {"type": "string"},
                        "question": {"type": "string", "description": "A probing question that helps them fix it"}},
                    "required": ["node_id", "observed", "kind", "comment", "question"], "additionalProperties": False}},
                "gaps": {"type": "array", "items": {"type": "string"},
                         "description": "What is missing from the tree as a whole (levels, links, categories, evidence)"},
                "next_steps": {"type": "array", "items": {"type": "string"},
                               "description": "The 2-4 most valuable things to do next, in order"},
            },
            "required": ["summary", "strengths", "node_comments", "gaps", "next_steps"],
            "additionalProperties": False,
        },
    )
    async def give_tree_review(args):
        for s in args["strengths"]:
            if not observed_ok(s["observed"], material):
                return _refused(f"'{s['observed'][:80]}' is not in the learner's work. Quote their exact words.")
        for c in args["node_comments"]:
            n = tree.nodes.get(c["node_id"])
            if not n or n.archived or n.type in ("evidence", "decision"):
                return _refused(f"{c['node_id']} is not a live node of the tree")
            if normalize(c["observed"]) not in normalize(node_text(n)):
                return _refused(f"comment on {c['node_id']}: '{c['observed'][:60]}' is not written on that node. "
                                "Quote the node's own words.")
        out.update(args)
        return _reply("review delivered")

    return give_tree_review


async def review_tree(ws, message: str = "") -> dict:
    """The Tree Coach reviews the whole tree: structure, evidence, logic between levels, gaps."""
    tree = Tree(ws.tree_path)
    if not tree.of_type("outcome") or not tree.of_type("opportunity"):
        raise GateError("build at least an outcome and one opportunity before asking for a tree review")
    message = message.strip() or "Please review my whole tree."
    coach.add_message(ws, "tree_review", "user", message)
    out: dict = {}
    system = load_prompt("coach_rules") + "\n\n" + load_prompt("coach_tree_review")
    task = (_step_context(ws, tree, "tree_review", hint=False)
            + f"\n\n=== THE LEARNER NOW SAYS ===\n{message}")
    reply = await run_agent("coach_tree_review", task, None, [tree_review_tool(tree, learner_material(ws, tree), out)],
                            [], system_prompt=system, budget_usd=COACH_BUDGET_USD, max_turns=6,
                            check_tree=False, show_tree=False, quiet=True)
    text = out.get("summary") or reply.strip() or "(the coach had no reply; try again)"
    return coach.add_message(ws, "tree_review", "coach", text, feedback=out or None)


# --- experiment results in a simulation ---------------------------------------

async def reveal_result(ws, experiment_id: str) -> str:
    """Reveal the scenario's predefined result for the learner's experiment.
    The agent only chooses WHICH predefined result fits; code writes the text."""
    hidden = ws.hidden()
    if not hidden:
        raise GateError("only practice scenarios have predefined results; record real results yourself")
    tree = Tree(ws.tree_path)
    exp = tree.get(experiment_id)
    if exp.type != "experiment" or exp.archived or exp.status not in ("proposed", "running"):
        raise GateError(f"{experiment_id} is not an open experiment")
    assumption = tree.get(exp.parent_id)
    options = {r.id: r for r in hidden.experiment_results}
    picked: dict = {}

    @tool("pick_result", "Choose the predefined result that matches this experiment, or 'none'.",
          {"type": "object",
           "properties": {"result_id": {"type": "string", "enum": [*options, "none"]},
                          "fit": {"type": "string", "description": "Why it matches (or why none does)"}},
           "required": ["result_id", "fit"], "additionalProperties": False})
    async def pick_result(args):
        picked.update(args)
        return _reply("noted")

    task = (f"Assumption ({assumption.category}): {assumption.statement}\n"
            f"Experiment {exp.id}: method {exp.method}; establishes: {exp.establishes}; participants: "
            f"{exp.participants}; success: {exp.success_signal}; failure: {exp.failure_signal}\n\n"
            "Predefined results:\n" + "\n".join(
                f"- {r.id}: theme '{r.assumption_theme}', fits methods {', '.join(r.fits_methods)}"
                for r in options.values()))
    await run_agent("result_revealer", task, None, [pick_result], [], budget_usd=COACH_BUDGET_USD,
                    max_turns=3, check_tree=False, show_tree=False, quiet=True)
    chosen = options.get(picked.get("result_id", "none"))
    result = f"{chosen.result} (fictional result from the practice scenario)" if chosen else INCONCLUSIVE
    tree.record_result(experiment_id, result, "synthetic", by="scenario")
    coach.add_message(ws, "experiments", "coach",
                      f"Result for {experiment_id}: {result}\n\nWhat does this tell you about the assumption? "
                      "What would you decide next, and how confident are you?",
                      revealed=chosen.id if chosen else "none")
    return result


# --- end of session: the Learning Coach -------------------------------------------

def journal_tool(material: str, out: dict):
    score_item = {"type": "object", "properties": {
        "competency": {"type": "string", "enum": list(COMPETENCIES)},
        "score": {"type": ["integer", "null"], "minimum": 1, "maximum": 5},
        "observed": {"type": "string", "description": "EXACT learner words/node text it rests on ('' if null)"},
        "rationale": {"type": "string"}},
        "required": ["competency", "score", "observed", "rationale"], "additionalProperties": False}

    @tool(
        "write_journal_entry",
        "Write the session's Learning Journal entry.",
        {
            "type": "object",
            "properties": {
                "practiced_skills": {"type": "array", "items": {"type": "string"}},
                "decisions": {"type": "array", "items": {"type": "string"},
                              "description": "The learner's key decisions this session"},
                "strengths": {"type": "array", "items": {"type": "string"}},
                "weaknesses": {"type": "array", "items": {"type": "string"}},
                "recurring_mistakes": {"type": "array", "items": {"type": "string"},
                                       "description": "Reasoning errors seen more than once (here or in past sessions)"},
                "scores": {"type": "array", "items": score_item,
                           "description": "One per competency, all six; null when not enough to judge"},
                "recommendations": {"type": "array", "items": {"type": "string"}},
                "next_objective": {"type": "string"},
                "next_exercise": {"type": "string", "enum": [*drills.DRILLS, "full_simulation"]},
                "summary": {"type": "string", "description": "What you tell the learner, in a few sentences"},
            },
            "required": ["practiced_skills", "decisions", "strengths", "weaknesses", "recurring_mistakes",
                         "scores", "recommendations", "next_objective", "next_exercise", "summary"],
            "additionalProperties": False,
        },
    )
    async def write_journal_entry(args):
        comps = [s["competency"] for s in args["scores"]]
        if sorted(comps) != sorted(COMPETENCIES):
            return _refused(f"score each of the six competencies exactly once: {list(COMPETENCIES)}")
        for s in args["scores"]:
            if s["score"] is not None and not observed_ok(s["observed"], material):
                return _refused(f"{s['competency']}: quote what the learner actually did, or set score to null")
        out.update(args)
        return _reply("journal entry written")

    return write_journal_entry


async def end_session(ws) -> dict:
    """Review the session, write the Learning Journal entry, and start a new session."""
    state = coach.load_state(ws)
    session = state["session"]
    convo = [(step, m) for step, s in state["steps"].items() for m in s["messages"] if m.get("session") == session]
    tree = Tree(ws.tree_path)
    if not convo and not learner_work(tree):
        raise GateError("nothing to review yet: do some discovery work first")
    material = learner_material(ws, tree)
    out: dict = {}
    past = journal.load()[-5:]
    task = "\n\n".join([
        _step_context(ws, tree, "reflection", hint=False),
        "=== THIS SESSION, ALL STEPS ===\n" + "\n".join(
            f"[{step}] {'LEARNER' if m['role'] == 'user' else 'COACH'}: {m['text']}" for step, m in convo),
        "=== INTERVIEWS ===\n" + "\n\n".join(
            f"{iv['persona_name']}:\n{simulator.transcript_text(iv)}" for iv in simulator.list_all(ws)),
        "=== EARLIER JOURNAL ENTRIES ===\n" + "\n".join(
            f"- {e['date'][:10]}: weaknesses {e.get('weaknesses')}; recurring {e.get('recurring_mistakes')}; "
            f"next {e.get('next_objective')}" for e in past) if past else "=== EARLIER JOURNAL ENTRIES === none",
        RUBRIC,
    ])
    await run_agent("learning_coach", task, None, [journal_tool(material, out)], [],
                    system_prompt=load_prompt("coach_rules") + "\n\n" + load_prompt("learning_coach"),
                    budget_usd=LEARNING_COACH_BUDGET_USD, max_turns=6, check_tree=False,
                    show_tree=False, quiet=True)
    if not out:
        raise GateError("the Learning Coach did not write an entry; try again")
    pub = ws.public()
    entry = journal.add({"workspace": ws.slug, "product_case": pub.product_name if pub else ws.name,
                         "mode": f"drill: {ws.drill}" if ws.drill else ws.kind, "session": session, **out})
    coach.add_message(ws, "reflection", "coach", out["summary"], journal_id=entry["id"])
    state = coach.load_state(ws)
    state["session"] = session + 1
    state["session_started"] = coach._now()
    coach.save_state(ws, state)
    return entry
