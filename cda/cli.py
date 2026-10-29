"""Command line: run agents, make PM decisions, practise with the coach. Works on the active workspace.

Workspaces
  python -m cda workspaces                        list workspaces (* = active)
  python -m cda use <slug>                        switch the active workspace
  python -m cda delete <slug>                     delete a case (moved to data/trash/)
  python -m cda new "Name" --kind scenario|document|url [--mode autonomous|coach]
                [--file case.pdf] [--url https://...] [--generate "brief"] [--drill prioritization]

Agent 1, Autonomous Discovery (AI does, you decide at the gates)
  python -m cda show                              the tree + Steward checks
  python -m cda pipeline                          stage states and what's next
  python -m cda auto                              run end to end (autopilot) or until a decision is needed
  python -m cda autopilot on|off                  let the AI decide at the gates too (default on)
  python -m cda stage <stage> [--count 4]         run one stage: research walkthrough (live products) frame
                                                  evidence opportunities prioritize solutions assumptions
                                                  experiments learn
  python -m cda restart <stage> --reason "..."    archive a stage's output so it can run again
  python -m cda reconsider <stage> "comment"      ask a stage's agent to redo its work
  python -m cda frame "grow paid users" --context "..."
  python -m cda synthesize 01.md                  Research Agent: one transcript or document
  python -m cda research "Huntr job tracker"      Research Agent: public reviews (web search)
  python -m cda build "add a follow-up date" [--node sol-002]   Builder (vibecoding)
  python -m cda browser / analyze [--focus "onboarding"]        Analyzer (live product)

Agent 2, Practice Coach (you do, AI coaches)
  python -m cda interview <persona-id>            interview a simulated customer in the terminal
  python -m cda coach <step> "message" [--hint]   ask a step's coach (outcome interview opportunities
                                                  prioritization ideation assumptions experiments)
  python -m cda reveal exp-001                    reveal a simulated experiment result
  python -m cda end-session                       session review + Learning Journal entry
  python -m cda journal                           your Learning Journal and competency progress

Decisions and edits (each one is logged in the Decision Journal)
  python -m cda status <id> <new-status> --reason "..."
  python -m cda archive <id> --reason "..."
  python -m cda edit <id> field=value [field=value ...] --reason "..."
  python -m cda result exp-001 "what happened" [--synthetic]
  python -m cda decide "what changed" --evidence ev-001 ev-002
  python -m cda export [--md]                     write the tree (JSON) or the report (Markdown)
  python -m cda reset --reason "..."              archive the whole tree and start empty
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

from cda import browser, drills, export, pipeline, pm, workspace
from cda.agents import analyzer, builder, outcome_framer, research, scenario_engine, synthesizer
from cda.agents.runner import GateError
from cda.checks import run_checks
from cda.tree import Tree, TreeError


def show(tree: Tree) -> None:
    print(tree.outline())
    flags = run_checks(tree)
    print(f"\nTree Steward checks: {len(flags) or 'all clear'}")
    for f in flags:
        print(f"  {f}")


async def console_approver(description: str) -> bool:
    try:
        answer = await asyncio.to_thread(input, f"\nAnalyzer wants to: {description}\nAllow? [y/N] ")
    except EOFError:                 # no keyboard (e.g. run from a script): the answer is no
        return False
    return answer.strip().lower() == "y"


async def interview(ws, persona_id: str) -> None:
    from cda.coach import coaches, simulator
    iv = simulator.start(ws, persona_id)
    print(f"Interviewing {iv['persona_name']} ({iv['segment']}). Type your questions; an empty line ends.\n")
    while True:
        q = (await asyncio.to_thread(input, "You: ")).strip()
        if not q:
            break
        iv = await simulator.ask(ws, q)
        print(f"{iv['persona_name']}: {iv['turns'][-1]['text']}\n")
    iv = simulator.end(ws)
    print(f"Saved {iv['transcript']}. Interview Coach:\n")
    msg = await coaches.coach_step(ws, "interview", f"I finished my interview with {iv['persona_name']}.")
    print(msg["text"])


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv()

    p = argparse.ArgumentParser(prog="python -m cda", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--workspace", help="workspace slug (default: the active one)")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("workspaces")
    s = sub.add_parser("use"); s.add_argument("slug")
    s = sub.add_parser("delete"); s.add_argument("slug")
    s = sub.add_parser("new"); s.add_argument("name")
    s.add_argument("--kind", required=True, choices=workspace.KINDS)
    s.add_argument("--mode", default="autonomous", choices=workspace.MODES)
    s.add_argument("--file"); s.add_argument("--url", default="")
    s.add_argument("--generate", default="", metavar="BRIEF")
    s.add_argument("--drill", default="", choices=["", *drills.DRILLS])
    sub.add_parser("show")
    sub.add_parser("pipeline")
    sub.add_parser("auto")
    s = sub.add_parser("autopilot"); s.add_argument("state", choices=["on", "off"])
    s = sub.add_parser("stage"); s.add_argument("stage", choices=pipeline.KEYS); s.add_argument("--count", type=int)
    s = sub.add_parser("restart"); s.add_argument("stage", choices=pipeline.KEYS)
    s.add_argument("--reason", required=True)
    s = sub.add_parser("reconsider"); s.add_argument("stage", choices=pipeline.KEYS); s.add_argument("comment")
    s = sub.add_parser("frame"); s.add_argument("request", nargs="?", default="")
    s.add_argument("--context", default="")
    s = sub.add_parser("synthesize"); s.add_argument("source")
    s = sub.add_parser("research"); s.add_argument("product"); s.add_argument("--focus", default="")
    s = sub.add_parser("build"); s.add_argument("message"); s.add_argument("--node")
    sub.add_parser("browser")
    s = sub.add_parser("analyze"); s.add_argument("--focus", default="")
    s = sub.add_parser("interview"); s.add_argument("persona_id")
    s = sub.add_parser("coach"); s.add_argument("step"); s.add_argument("message", nargs="?", default="")
    s.add_argument("--hint", action="store_true")
    s = sub.add_parser("reveal"); s.add_argument("experiment_id")
    sub.add_parser("end-session")
    sub.add_parser("journal")
    s = sub.add_parser("status"); s.add_argument("node_id"); s.add_argument("new_status")
    s.add_argument("--reason", required=True)
    s = sub.add_parser("archive"); s.add_argument("node_id"); s.add_argument("--reason", required=True)
    s = sub.add_parser("edit"); s.add_argument("node_id"); s.add_argument("fields", nargs="+")
    s.add_argument("--reason", required=True)
    s = sub.add_parser("result"); s.add_argument("experiment_id"); s.add_argument("result")
    s.add_argument("--synthetic", action="store_true")
    s = sub.add_parser("decide"); s.add_argument("what")
    s.add_argument("--evidence", nargs="*", default=[])
    s = sub.add_parser("export"); s.add_argument("--md", action="store_true")
    s = sub.add_parser("reset"); s.add_argument("--reason", required=True)

    a = p.parse_args()
    try:
        if a.cmd == "workspaces":
            current = workspace.active().slug
            for w in workspace.list_all():
                tag = f"{w.mode}{' drill ' + w.drill if w.drill else ''}"
                print(f"{'*' if w.slug == current else ' '} {w.slug:28} {w.kind:9} {tag:24} {w.name}")
            return
        if a.cmd == "delete":
            print(workspace.delete(a.slug))
            return
        if a.cmd == "use":
            print(f"active workspace: {workspace.set_active(a.slug).name}")
            return
        if a.cmd == "new":
            data = Path(a.file).read_bytes() if a.file else b""
            ws = workspace.create(a.name, a.kind, url=a.url, filename=a.file or "", data=data, mode=a.mode,
                                  drill=a.drill, generate=bool(a.generate), brief=a.generate)
            print(f"created and switched to {ws.slug}")
            if a.generate:
                from cda.coach import journal
                asyncio.run(scenario_engine.run(ws, journal.recent_focus()))
            return
        if a.cmd == "journal":
            from cda.coach import journal
            for e in journal.load()[-5:]:
                print(f"\n{e['id']} {e['date'][:10]} {e.get('product_case')}: {e.get('summary')}")
                for s_ in e.get("scores", []):
                    print(f"  {s_['competency']:28} {s_['score'] if s_['score'] is not None else 'unscored'}")
            return

        ws = workspace.Workspace(a.workspace) if a.workspace else workspace.active()
        tree = ws.tree()
        if a.cmd == "show":
            print(f"Workspace: {ws.name} ({ws.kind}, {ws.mode})\n")
            show(tree)
        elif a.cmd == "pipeline":
            for st in pipeline.status(ws):
                print(f"  {st['state']:8} {st['label']:28} {st['detail']}")
        elif a.cmd == "auto":
            try:
                print(asyncio.run(pipeline.autorun(ws, lambda: False, approver=console_approver)))
            except KeyboardInterrupt:
                print("\npaused")
        elif a.cmd == "autopilot":
            ws.set_autopilot(a.state == "on")
            print(f"autopilot {'on' if ws.autopilot else 'off'} for {ws.slug}")
        elif a.cmd == "stage":
            asyncio.run(pipeline.run_stage(ws, a.stage, count=a.count, approver=console_approver))
        elif a.cmd == "restart":
            print(pipeline.restart(ws, a.stage, a.reason))
        elif a.cmd == "reconsider":
            asyncio.run(pipeline.reconsider(ws, a.stage, a.comment))
        elif a.cmd == "frame":
            asyncio.run(outcome_framer.run(tree, a.request, a.context, pipeline.background(ws)))
        elif a.cmd == "synthesize":
            mode = "document" if ws.kind == "document" else "interview"
            asyncio.run(synthesizer.run(tree, ws.source_path(a.source), mode))
        elif a.cmd == "research":
            asyncio.run(research.run(tree, a.product, a.focus))
        elif a.cmd == "build":
            asyncio.run(builder.run(ws, a.message, a.node))
        elif a.cmd == "browser":
            browser.open_window(ws.url or "about:blank")
            print("Chrome opened. Log in to the product there, then run: python -m cda analyze")
        elif a.cmd == "analyze":
            asyncio.run(analyzer.run(ws, console_approver, a.focus))
        elif a.cmd == "interview":
            asyncio.run(interview(ws, a.persona_id))
        elif a.cmd == "coach":
            from cda.coach import coaches
            print(asyncio.run(coaches.coach_step(ws, a.step, a.message, a.hint))["text"])
        elif a.cmd == "reveal":
            from cda.coach import coaches
            print(asyncio.run(coaches.reveal_result(ws, a.experiment_id)))
        elif a.cmd == "end-session":
            from cda.coach import coaches
            print(asyncio.run(coaches.end_session(ws))["summary"])
        elif a.cmd == "status":
            print(pm.set_status(tree, a.node_id, a.new_status, a.reason))
        elif a.cmd == "archive":
            print(pm.archive(tree, a.node_id, a.reason))
        elif a.cmd == "edit":
            fields = {}
            for f in a.fields:
                key, _, value = f.partition("=")
                try:
                    fields[key] = json.loads(value)          # numbers and lists
                except json.JSONDecodeError:
                    fields[key] = value
            print(pm.edit(tree, a.node_id, fields, a.reason))
        elif a.cmd == "result":
            kind = "synthetic" if a.synthetic else "real"
            if ws.kind == "scenario" and kind == "real":
                raise TreeError("a practice scenario has no real customers: use --synthetic or `reveal`")
            print(pm.record_result(tree, a.experiment_id, a.result, kind))
        elif a.cmd == "decide":
            print(pm.log_decision(tree, a.what, a.evidence))
        elif a.cmd == "export":
            out = Path(f"{ws.slug}-{'report.md' if a.md else 'tree.json'}")
            out.write_text(export.to_markdown(ws) if a.md else json.dumps(export.to_json(ws), indent=2,
                                                                          ensure_ascii=False), encoding="utf-8")
            print(f"wrote {out}")
        elif a.cmd == "reset":
            print(pm.start_over(ws.tree_path, ws.reports, ws.archive, a.reason))
    except (GateError, TreeError, RuntimeError) as e:
        print(f"REFUSED: {e}")
        sys.exit(1)
