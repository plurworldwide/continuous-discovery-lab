"""The Learning Journal: one entry per coaching session, kept across workspaces.

Each entry records what was practised, what the learner decided, the coach's
feedback, competency scores (each tied to something the learner actually did, or
left unscored), recurring mistakes and the next objective. Later sessions read
the recent entries so exercises and coaching adapt to what the learner gets wrong.
"""

import json
from datetime import datetime

from cda import workspace
from cda.coach import COMPETENCIES


def _path():
    return workspace.DATA / "learning_journal.json"


def load() -> list[dict]:
    p = _path()
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


def add(entry: dict) -> dict:
    entries = load()
    entry = {"id": f"lj-{len(entries) + 1:03d}", "date": datetime.now().isoformat(timespec="seconds"), **entry}
    entries.append(entry)
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(entries, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)
    return entry


def recent_focus(n: int = 3) -> str:
    """Recurring mistakes and the next objective from the last n sessions, for prompts."""
    entries = load()[-n:]
    if not entries:
        return ""
    lines = []
    for e in entries:
        if e.get("recurring_mistakes"):
            lines.append(f"- {e['date'][:10]} recurring mistakes: " + "; ".join(e["recurring_mistakes"]))
        if e.get("next_objective"):
            lines.append(f"- {e['date'][:10]} next objective: {e['next_objective']}")
    return "\n".join(lines)


def progress() -> dict:
    """Per competency: every score over time (unscored sessions are skipped)."""
    out = {c: [] for c in COMPETENCIES}
    for e in load():
        for s in e.get("scores", []):
            if s.get("score") is not None and s["competency"] in out:
                out[s["competency"]].append({"date": e["date"][:10], "score": s["score"],
                                             "workspace": e.get("workspace", "")})
    return out
