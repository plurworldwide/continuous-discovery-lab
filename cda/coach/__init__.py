"""Agent 2, the Discovery Practice Coach: the learner does discovery, the AI coaches.

The learner writes every node personally (outcome, evidence, opportunities,
solutions, assumptions, experiments). Coaches read that work and respond:
challenge first, suggest later. They have no tool that writes to the tree.

  simulator.py   Customer Simulator: role-plays a scenario persona in an interview
  coaches.py     one coach per step, the experiment result reveal, the session review
  journal.py     the Learning Journal: competency scores and recurring mistakes over time

State per workspace lives in coach.json; the journal is shared across workspaces.
"""

import json
from datetime import datetime

# (key, label, coach, competency it exercises or None)
STEPS = [
    ("scenario", "Scenario", "Scenario Engine", None),
    ("outcome", "Outcome framing", "Outcome Coach", "outcome_reasoning"),
    ("interview", "Customer interviews", "Interview Coach", "interview_technique"),
    ("opportunities", "Opportunities", "Opportunity Coach", "opportunity_identification"),
    ("prioritization", "Prioritization", "Prioritization Coach", "prioritization"),
    ("ideation", "Solution ideation", "Ideation Coach", None),
    ("assumptions", "Assumptions", "Assumption Coach", "assumption_testing"),
    ("experiments", "Experiment design", "Experiment Coach", "assumption_testing"),
    ("tree_review", "Tree review", "Tree Coach", None),
    ("reflection", "Reflection", "Learning Coach", "learning_adaptation"),
]
STEP_KEYS = [k for k, *_ in STEPS]
COMPETENCY_OF = {k: c for k, _, _, c in STEPS}

COMPETENCIES = {
    "outcome_reasoning": "Outcome reasoning: measurable outcomes, behavioral focus, causal hypotheses",
    "interview_technique": "Interview technique: neutral questions, past behavior, contextual exploration",
    "opportunity_identification": "Opportunity identification: problem framing, synthesis, evidence quality",
    "prioritization": "Prioritization: trade-offs, strategic relevance, uncertainty",
    "assumption_testing": "Assumption testing: risk identification, falsifiability, experiment quality",
    "learning_adaptation": "Learning and adaptation: reflection, belief revision, evidence integration",
}

RUBRIC = """Scores, 1-5, only when the session shows enough to judge (otherwise null):
1 = not yet: the skill is missing or reversed (e.g. asks only leading questions)
2 = emerging: tries, but the basics break often
3 = competent: the basics hold; depth or consistency is missing
4 = strong: consistent, with good judgement in harder moments
5 = exemplary: would teach this to others; handles ambiguity and contradiction well"""


def load_state(ws) -> dict:
    if ws.coach_file.exists():
        return json.loads(ws.coach_file.read_text(encoding="utf-8"))
    return {"session": 1, "session_started": _now(), "steps": {}}


def save_state(ws, state: dict) -> None:
    tmp = ws.coach_file.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(ws.coach_file)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def add_message(ws, step: str, role: str, text: str, **extra) -> dict:
    state = load_state(ws)
    msg = {"role": role, "text": text, "at": _now(), "session": state["session"], **extra}
    state["steps"].setdefault(step, {"messages": []})["messages"].append(msg)
    save_state(ws, state)
    return msg


def messages(ws, step: str, session_only: bool = True) -> list[dict]:
    state = load_state(ws)
    msgs = state["steps"].get(step, {}).get("messages", [])
    return [m for m in msgs if m.get("session") == state["session"]] if session_only else msgs
