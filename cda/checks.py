"""Tree Steward, part A: rules simple enough to write as code.

These run after every write, cost nothing, and never change the tree. They only
report. Judgement calls (is this opportunity secretly a solution? do these two
quotes contradict each other?) are part B, the AI half in agents/steward.py.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from cda.models import CUSTOMER_CATEGORIES
from cda.text import normalize
from cda.tree import ALLOWED_PARENTS, Tree

STALE_AFTER = timedelta(weeks=4)

# What each strength level means, shown in the UI and to agents.
STRENGTH_LABEL = {
    "none": "no evidence: a hypothesis",
    "single-source": "one source: not a pattern yet",
    "unvalidated": "several sources, none from customers",
    "moderate": "customer evidence from 1-2 sources",
    "strong": "customer evidence from 3+ sources",
}


@dataclass
class Flag:
    node_id: str
    rule: str
    message: str
    severity: str = "warn"      # "error" = tree is wrong, "warn" = look at it, "info" = FYI

    def __str__(self) -> str:
        return f"[{self.severity}] {self.node_id} {self.rule}: {self.message}"


def evidence_strength(tree: Tree, node) -> dict:
    """How well a node's linked evidence supports it. Counted by source, not by quote:
    five quotes from one interview are one person's view, not consensus."""
    evs = [tree.nodes[e] for e in dict.fromkeys(node.evidence_ids)
           if e in tree.nodes and tree.nodes[e].type == "evidence" and not tree.nodes[e].archived]
    sources = {e.source for e in evs}
    customer_sources = {e.source for e in evs if e.category in CUSTOMER_CATEGORIES}
    if not evs:
        level = "none"
    elif len(sources) == 1:
        level = "single-source"
    elif not customer_sources:
        level = "unvalidated"
    elif len(customer_sources) >= 3:
        level = "strong"
    else:
        level = "moderate"
    return {"level": level, "label": STRENGTH_LABEL[level], "pieces": len(evs),
            "sources": len(sources), "customer_sources": len(customer_sources),
            "categories": sorted({e.category for e in evs})}


def run_checks(tree: Tree, now: datetime | None = None) -> list[Flag]:
    now = now or datetime.now(timezone.utc)
    flags: list[Flag] = []
    live = [n for n in tree.nodes.values() if not n.archived]

    for n in live:
        # Structure (tree.add prevents these, but the JSON can be edited by hand).
        if n.parent_id:
            parent = tree.nodes.get(n.parent_id)
            if parent is None:
                flags.append(Flag(n.id, "orphan", f"parent {n.parent_id} does not exist", "error"))
                continue
            if parent.type not in ALLOWED_PARENTS[n.type]:
                flags.append(Flag(n.id, "bad-parent", f"a {n.type} under a {parent.type}", "error"))
            if parent.archived:
                flags.append(Flag(n.id, "live-under-archived", f"parent {parent.id} is archived", "error"))

        if n.type == "opportunity":
            s = evidence_strength(tree, n)
            if s["level"] == "none":
                flags.append(Flag(n.id, "unsupported", "no evidence linked: treat it as a hypothesis"))
            elif s["level"] == "single-source":
                flags.append(Flag(n.id, "single-source",
                                  f"{s['pieces']} piece(s) from one source: one voice is not consensus"))
            elif s["level"] == "unvalidated":
                # Practice trees are synthetic by design: say so, but don't nag.
                flags.append(Flag(n.id, "needs-customer-validation",
                                  f"no customer evidence, only {', '.join(s['categories'])}; "
                                  "confirm with real customers before investing",
                                  "info" if s["categories"] == ["synthetic"] else "warn"))
            if s["pieces"] and n.status in ("candidate", "active"):
                newest = max(tree.nodes[e].created_at for e in n.evidence_ids
                             if e in tree.nodes and not tree.nodes[e].archived)
                if now - newest > STALE_AFTER:
                    flags.append(Flag(n.id, "stale-branch",
                                      f"no new evidence since {newest:%Y-%m-%d}; consider parking or killing"))

        if n.type == "assumption":
            exps = [c for c in tree.children(n.id) if c.type == "experiment" and not c.archived]
            # A refuted desirability assumption undermines the whole solution.
            if n.category == "desirability" and n.status == "refuted":
                flags.append(Flag(n.parent_id, "refuted-desirability",
                                  f"desirability assumption {n.id} refuted; propose killing this solution"))
            if n.status in ("supported", "refuted") and not any(
                    e.status == "completed" and e.result_kind == "real" for e in exps):
                flags.append(Flag(n.id, "unvalidated-conclusion",
                                  f"marked {n.status} without a completed real experiment", "error"))
            if n.risk >= 15 and n.status == "untested" and not exps:
                flags.append(Flag(n.id, "untested-leap-of-faith",
                                  f"risk {n.risk} and no experiment proposed yet", "info"))
            if any(e.result_kind == "synthetic" for e in exps):
                flags.append(Flag(n.id, "simulated-result-only",
                                  "has a simulated result: good practice, not validation", "info"))

        if n.type == "solution" and n.status == "committed":
            risky = [a.id for a in tree.children(n.id) if a.type == "assumption" and not a.archived
                     and a.risk >= 15 and a.status != "supported"]
            if risky:
                flags.append(Flag(n.id, "committed-before-testing",
                                  f"committed while high-risk assumptions are untested: {', '.join(risky)}"))

    # Duplicate evidence (e.g. the same transcript synthesized twice).
    seen: dict[str, str] = {}
    for ev in tree.of_type("evidence"):
        key = normalize(ev.quote)
        if key in seen:
            flags.append(Flag(ev.id, "duplicate-evidence", f"same quote as {seen[key]}"))
        else:
            seen[key] = ev.id

    # Evidence nobody uses yet.
    linked = {e for n in live for e in n.evidence_ids}
    unused = [ev.id for ev in tree.of_type("evidence") if ev.id not in linked]
    if unused:
        flags.append(Flag(", ".join(unused), "unlinked-evidence",
                          "not linked to any opportunity yet", "info"))

    # Focus: one target opportunity per cycle.
    active = [o.id for o in tree.of_type("opportunity") if o.status == "active"]
    if len(active) > 1:
        flags.append(Flag(", ".join(active), "multiple-targets",
                          "more than one active target opportunity this cycle"))

    for out in tree.of_type("outcome"):
        if out.status == "proposed":
            flags.append(Flag(out.id, "awaiting-pm", "outcome proposed; PM must approve it", "info"))
        if out.baseline is None:
            flags.append(Flag(out.id, "no-baseline", "baseline unknown: measure it before setting a target",
                              "info"))

    return flags
