"""Export a workspace: the tree as structured JSON, or a Markdown discovery report.

The report follows the PRD's final outputs: outcome and causal hypothesis, evidence
repository, the tree, prioritization, solutions, assumption map, experiments and
results, the Decision Journal, and the recommended next activities. Every claim
keeps its evidence ids, and every piece of evidence keeps its category.
"""

from datetime import datetime

from cda.checks import evidence_strength, run_checks
from cda.scenario import public_text
from cda.tree import Tree

CATEGORY_LABEL = {
    "real_customer": "real customer", "public_feedback": "public feedback",
    "expert_observation": "expert observation", "synthetic": "SYNTHETIC (practice)",
    "inference": "inference / hypothesis",
}


def to_json(ws) -> dict:
    tree = Tree(ws.tree_path)
    return {
        "exported_at": datetime.now().isoformat(timespec="seconds"),
        "workspace": ws.summary(),
        "scenario": ws.public().model_dump() if ws.public() else None,
        "nodes": [n.model_dump(mode="json") for n in tree.nodes.values()],
        "evidence_strength": {o.id: evidence_strength(tree, o) for o in tree.of_type("opportunity")},
        "flags": [vars(f) for f in run_checks(tree)],
    }


def to_markdown(ws) -> str:
    tree = Tree(ws.tree_path)
    live = lambda t: tree.of_type(t)                       # noqa: E731
    ev = {e.id: e for e in tree.of_type("evidence", include_archived=True)}
    L = [f"# Discovery report: {ws.name}", "",
         f"Exported {datetime.now():%Y-%m-%d %H:%M}. Mode: {ws.mode}. Source: {ws.kind}.", ""]
    if any(e.category == "synthetic" for e in ev.values()):
        L += ["> This workspace contains **synthetic** evidence from simulated customers. It is practice "
              "material and validates nothing about real users.", ""]
    pub = ws.public()
    if pub:
        L += ["## Scenario", "", public_text(pub), ""]

    L += ["## Outcome and causal hypothesis", ""]
    for o in live("outcome"):
        c = o.causal_chain
        target = (f"{o.baseline} → {o.target} by {o.window}" if o.baseline is not None
                  else "baseline and target unknown")
        L += [f"**{o.metric}** ({o.id}, {o.status}, confidence {o.confidence})", "",
              f"- Measurement: {o.measurement or 'not defined'}", f"- Target: {target}",
              f"- Hypothesis: if **{c.behavior}** increases, **{c.business_metric}** moves, because {c.because}"]
        L += [f"- Open question: {q}" for q in o.open_questions]
        L.append("")
    if not live("outcome"):
        L += ["_No outcome yet._", ""]

    L += ["## Opportunity Solution Tree", ""]

    def walk(node, depth):
        pad = "  " * depth
        if node.type == "opportunity":
            s = evidence_strength(tree, node)
            rank = f" #{node.rank}" if node.rank else ""
            L.append(f"{pad}- **Opportunity{rank}** {node.id} [{node.status}] \"{node.phrasing}\" "
                     f"— evidence: {', '.join(node.evidence_ids) or 'none'} ({s['label']})")
        elif node.type == "solution":
            L.append(f"{pad}- **Solution** {node.id} [{node.status}, {node.sol_type}] {node.description}")
        elif node.type == "assumption":
            L.append(f"{pad}- **Assumption** {node.id} [{node.status}] {node.category}, risk {node.risk} "
                     f"({node.risk_priority}): {node.statement}")
        elif node.type == "experiment":
            res = f" → **{node.result_kind} result:** {node.result}" if node.result else ""
            L.append(f"{pad}- **Experiment** {node.id} [{node.status}] {node.method}: {node.establishes}{res}")
        for ch in tree.children(node.id):
            if not ch.archived:
                walk(ch, depth + 1)

    for o in live("outcome"):
        for ch in tree.children(o.id):
            if not ch.archived:
                walk(ch, 0)
    L.append("")

    opps = [o for o in live("opportunity") if o.rank]
    if opps:
        L += ["## Prioritization", "", "| Rank | Opportunity | Impact | Severity | Frequency | Evidence | Strategic | Rationale |",
              "| --- | --- | --- | --- | --- | --- | --- | --- |"]
        for o in sorted(opps, key=lambda o: o.rank):
            a = o.assessment
            cells = [a.impact, a.severity, a.frequency, a.evidence_quality, a.strategic_relevance] if a else ["-"] * 5
            L.append(f"| {o.rank}{' (not now)' if o.not_now else ''} | {o.phrasing} | " + " | ".join(cells)
                     + f" | {o.rank_rationale or ''} |")
        L.append("")

    sols = live("solution")
    if sols:
        L += ["## Solution alternatives", ""]
        for s in sols:
            L += [f"### {s.id}: {s.description}", f"- Type: {s.sol_type}; status: {s.status}"]
            for label, val in (("Addresses", s.addresses), ("Mechanism", s.mechanism),
                               ("Implementation", s.implementation), ("Drawbacks", s.drawbacks)):
                if val:
                    L.append(f"- {label}: {val}")
            L += [f"- Assumes: {a}" for a in s.main_assumptions]
            L.append("")

    asms = sorted(live("assumption"), key=lambda a: -a.risk)
    if asms:
        L += ["## Assumption map (riskiest first)", "", "| Risk | Category | Assumption | Status | How to test |",
              "| --- | --- | --- | --- | --- |"]
        for a in asms:
            L.append(f"| {a.risk} ({a.risk_priority}) | {a.category} | {a.statement} | {a.status} | "
                     f"{a.validation_approach or '-'} |")
        L.append("")

    exps = live("experiment")
    if exps:
        L += ["## Experiments", ""]
        for e in exps:
            L += [f"### {e.id} ({e.status}) for {e.parent_id}: {e.method}",
                  f"- Establishes: {e.establishes}", f"- Participants: {e.participants}",
                  f"- Success: {e.success_signal}", f"- Failure: {e.failure_signal}",
                  f"- Cost: {e.cost}; limitations: {e.limitations or '-'}"]
            if e.result:
                L.append(f"- **Result ({e.result_kind}):** {e.result}")
            else:
                L.append("- Not run yet: a proposal, not evidence.")
            L.append("")

    L += ["## Evidence repository", "", "| Id | Category | Source | Quote / observation | Limitations |",
          "| --- | --- | --- | --- | --- |"]
    for e in ev.values():
        if e.archived:
            continue
        quote = e.quote.replace("|", "/")
        L.append(f"| {e.id} | {CATEGORY_LABEL[e.category]} | {e.source_ref} | "
                 f"{'“' + quote + '”' if e.verbatim else quote} | {e.limitations or '-'} |")
    L.append("")

    decisions = tree.of_type("decision", include_archived=True)
    if decisions:
        L += ["## Decision Journal", ""]
        for d in decisions:
            arch = " _(archived: stage restarted)_" if d.archived else ""
            L.append(f"- **{d.created_at:%Y-%m-%d %H:%M} {d.kind} by {d.decided_by}"
                     f"{' [' + d.stage + ']' if d.stage else ''}**{arch}: {d.what_changed}")
            if d.kind == "step":
                if d.rationale:
                    L.append(f"  - Why: {d.rationale}")
                L += [f"  - Alternative: {a}" for a in d.alternatives]
                if d.uncertainty:
                    L.append(f"  - Uncertain: {d.uncertainty}")
                if d.evidence_ids:
                    L.append(f"  - Evidence: {', '.join(d.evidence_ids)}")
                if d.tools_used:
                    L.append(f"  - Tools: {', '.join(d.tools_used)}; artifacts: {', '.join(d.artifacts) or '-'}")
        L.append("")
        nexts = [d.next_action for d in decisions if d.kind == "step" and d.next_action and not d.archived]
        if nexts:
            L += ["## Recommended next discovery activities", "", f"- {nexts[-1]}", ""]

    flags = run_checks(tree)
    if flags:
        L += ["## Open integrity flags", ""] + [f"- {f}" for f in flags] + [""]
    return "\n".join(L)
