"""Local web app: the Discovery Lab in the browser.

Run:  .\\.venv\\Scripts\\python.exe -m cda.web     then open http://127.0.0.1:8000

The browser never talks to Claude. It calls this server, which runs the same
agents as the command line.
  - Autonomous workspaces: one agent job runs at a time; its printed output is
    captured into a log the page polls every second. Pause is honoured between stages.
  - Coach workspaces: interview turns and coaching replies are short calls answered
    directly, so the conversation feels like a chat.

A second server on port 8001 serves only the vibecoded apps, for the preview frame.
Being a different origin, an app running there cannot call this server's API.
"""

import asyncio
import io
import itertools
import json
import mimetypes
import sys
from contextlib import redirect_stdout
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from cda import autopilot, browser, coach, drills, export, pipeline, pm, workspace
from cda.agents import (analyzer, assumption_mapper, builder, experiment_designer, opportunity_finder,
                        outcome_framer, prioritizer, research, scenario_engine, solution_generator,
                        steward, synthesizer)
from cda.agents.runner import GateError
from cda.checks import STRENGTH_LABEL, evidence_strength, run_checks
from cda.coach import coaches, journal, simulator
from cda.scenario import public_text
from cda.text import quote_in_transcript
from cda.tree import TreeError

PAGE = Path(__file__).parent / "static" / "index.html"
PORT, PREVIEW_PORT = 8000, 8001
APPROVAL_TIMEOUT = 600          # seconds the Analyzer waits for the PM before treating it as "no"

app = FastAPI(title="Continuous Discovery Lab")
preview = FastAPI(title="App preview")


# --- the one running job, and the Analyzer's approval queue -------------------

@dataclass
class Job:
    agent: str = ""
    workspace: str = ""
    lines: list[str] = field(default_factory=list)
    running: bool = False
    pause: bool = False          # the PM pressed Pause: autorun stops before the next stage


job = Job()
approvals: dict[int, dict] = {}         # id -> {"description", "future"}
_tasks: set[asyncio.Task] = set()
_ids = itertools.count(1)


class JobLog(io.TextIOBase):
    """A file-like object: everything an agent prints lands in job.lines."""

    def write(self, text: str) -> int:
        job.lines.append(text)
        return len(text)


async def web_approver(description: str) -> bool:
    """Called by the Analyzer's gate: wait until the PM clicks Allow or Deny."""
    aid = next(_ids)
    future = asyncio.get_running_loop().create_future()
    approvals[aid] = {"description": description, "future": future}
    try:
        return await asyncio.wait_for(future, APPROVAL_TIMEOUT)
    except asyncio.TimeoutError:
        return False
    finally:
        approvals.pop(aid, None)


async def _run(coro) -> None:
    try:
        with redirect_stdout(JobLog()):
            result = await coro
            if isinstance(result, str):
                print(f"\n{result}")
    except (GateError, TreeError, RuntimeError) as e:
        job.lines.append(f"\nREFUSED: {e}\n")
    except Exception as e:                      # show anything unexpected in the console
        job.lines.append(f"\nERROR: {type(e).__name__}: {e}\n")
    finally:
        job.running = False
        job.pause = False
        for a in list(approvals.values()):      # a finished run leaves no approval hanging
            if not a["future"].done():
                a["future"].set_result(False)


def _guard() -> None:
    if job.running:
        raise HTTPException(409, f"{job.agent} is still running")


def _start(name: str, ws, coro) -> dict:
    """Start an agent job. Must be called from an async endpoint: a plain `def` endpoint runs
    in a worker thread without an event loop. The task is created first, so a failed start
    can never leave the job marked as running."""
    task = asyncio.get_running_loop().create_task(_run(coro))
    _tasks.add(task)                            # asyncio keeps only a weak reference to tasks
    task.add_done_callback(_tasks.discard)
    job.agent, job.workspace, job.lines, job.running, job.pause = name, ws.slug, [], True, False
    return {"started": name}


def _bad(e: Exception) -> HTTPException:
    return HTTPException(400, str(e))


# --- reading ------------------------------------------------------------------

@app.get("/")
def page():
    return FileResponse(PAGE)


@app.get("/api/state")
def state():
    ws = workspace.active()
    tree = ws.tree()
    pub = ws.public()
    out = {
        "workspace": ws.summary(),
        "workspaces": [w.summary() for w in workspace.list_all()],
        "nodes": [n.model_dump(mode="json") for n in tree.nodes.values()],
        "strength": {o.id: evidence_strength(tree, o) for o in tree.of_type("opportunity", include_archived=True)},
        "strength_labels": STRENGTH_LABEL,
        "flags": [vars(f) for f in run_checks(tree)],
        "sources": ws.sources(),
        "scenario": pub.model_dump() if pub else None,
        "scenario_text": public_text(pub),
        "report": ws.latest_report("steward"),
        "analysis": ws.latest_report("analysis"),
        "research": ws.latest_report("research"),
        "browser_open": browser.is_running() if ws.kind == "url" else False,
        "approvals": [{"id": i, "description": a["description"]} for i, a in approvals.items()],
        "drills": {k: v["label"] for k, v in drills.DRILLS.items()},
        "job": {"agent": job.agent, "running": job.running, "log": "".join(job.lines),
                "workspace": job.workspace, "pause": job.pause},
    }
    if ws.mode == "autonomous":
        out["pipeline"] = pipeline.status(ws)
        out["builder"] = builder.load_log(ws)[-20:]
        out["preview"] = f"http://127.0.0.1:{PREVIEW_PORT}/{ws.slug}/index.html" if ws.app.exists() else ""
    else:
        cs = coach.load_state(ws)
        out["coach"] = {"session": cs["session"], "steps": coach.STEPS,
                        "messages": {k: coach.messages(ws, k) for k in coach.STEP_KEYS},
                        "competencies": coach.COMPETENCIES}
        out["personas"] = simulator.personas(ws)
        out["interviews"] = simulator.list_all(ws)
        out["journal"] = journal.load()[-10:]
        out["progress"] = journal.progress()
    return out


# --- workspaces ---------------------------------------------------------------

@app.post("/api/workspaces")
async def create_workspace(name: str = Form(...), kind: str = Form(...), url: str = Form(""),
                           mode: str = Form("autonomous"), drill: str = Form(""),
                           generate: bool = Form(False), brief: str = Form(""),
                           file: UploadFile | None = File(None)):
    _guard()
    data = await file.read(workspace.MAX_UPLOAD + 1) if file else b""
    try:
        ws = workspace.create(name, kind, url=url, filename=file.filename if file else "", data=data,
                              mode=mode, drill=drill, generate=generate, brief=brief)
    except TreeError as e:
        raise _bad(e)
    if generate:
        _start("scenario", ws, scenario_engine.run(ws, journal.recent_focus()))
    return ws.summary()


class Slug(BaseModel):
    slug: str


class DeleteCase(BaseModel):
    slug: str


@app.post("/api/workspaces/delete")
def delete_workspace(d: DeleteCase):
    _guard()
    try:
        return {"message": workspace.delete(d.slug)}
    except TreeError as e:
        raise _bad(e)


@app.post("/api/workspaces/active")
def switch_workspace(s: Slug):
    _guard()
    try:
        return workspace.set_active(s.slug).summary()
    except TreeError as e:
        raise HTTPException(404, str(e))


# --- running single agents ----------------------------------------------------

class RunRequest(BaseModel):
    request: str = ""
    context: str = ""
    source: str = ""
    solution: str = ""
    parent_id: str | None = None
    opportunity_id: str | None = None
    solution_ids: list[str] = []
    message: str = ""
    node_id: str | None = None
    focus: str = ""
    count: int | None = None


@app.post("/api/run/{agent}")
async def run(agent: str, body: RunRequest):
    _guard()
    ws = workspace.active()
    tree = ws.tree()
    try:
        if agent == "frame":
            coro = outcome_framer.run(tree, body.request, body.context, pipeline.background(ws))
        elif agent == "synthesize":
            mode = "document" if ws.kind == "document" else "interview"
            coro = synthesizer.run(tree, ws.source_path(body.source), mode)
        elif agent == "research":
            coro = research.run(tree, body.request or (ws.public().product_name if ws.public() else ws.name),
                                body.focus)
        elif agent == "find":
            coro = opportunity_finder.run(tree, body.solution)
        elif agent == "rank":
            coro = prioritizer.run(tree, body.parent_id)
        elif agent == "generate":
            coro = solution_generator.run(tree, body.opportunity_id, body.count)
        elif agent == "map":
            coro = assumption_mapper.run(tree, body.solution_ids or None)
        elif agent == "experiments":
            coro = experiment_designer.run(tree)
        elif agent == "steward":
            coro = steward.run(tree, ws.reports)
        elif agent == "build":
            coro = builder.run(ws, body.message, body.node_id)
        elif agent == "analyze":
            coro = analyzer.run(ws, web_approver, body.focus)
        elif agent == "scenario":
            coro = scenario_engine.run(ws, journal.recent_focus())
        else:
            raise HTTPException(404, f"no agent '{agent}'")
    except TreeError as e:
        raise _bad(e)
    return _start(agent, ws, coro)


# --- Agent 1: the pipeline ----------------------------------------------------

class StageRequest(BaseModel):
    stage: str = ""
    comment: str = ""
    reason: str = ""
    count: int | None = None


def _autonomous():
    ws = workspace.active()
    if ws.mode != "autonomous":
        raise HTTPException(400, "this is a coach workspace: you do the discovery here")
    return ws


@app.post("/api/pipeline/stage")
async def run_stage(r: StageRequest):
    _guard()
    ws = _autonomous()
    nxt = pipeline.next_stage(ws)
    if not r.stage and not nxt:
        raise HTTPException(400, "the cycle is complete")
    if not r.stage and nxt["state"] == "waiting" and ws.autopilot:      # "next step" at a gate
        return _start(f"autopilot: {nxt['key']}", ws, autopilot.decide(ws, nxt))
    stage = r.stage or nxt["key"]
    return _start(f"stage: {stage}", ws, pipeline.run_stage(ws, stage, count=r.count, approver=web_approver))


@app.post("/api/pipeline/auto")
async def autorun():
    _guard()
    ws = _autonomous()
    return _start("autorun", ws, pipeline.autorun(ws, lambda: job.pause, approver=web_approver))


class Toggle(BaseModel):
    on: bool


@app.post("/api/pipeline/autopilot")
def set_autopilot(t: Toggle):
    _guard()
    ws = _autonomous()
    ws.set_autopilot(t.on)
    return {"autopilot": ws.autopilot}


@app.post("/api/pipeline/pause")
def pause():
    if not job.running:
        raise HTTPException(400, "nothing is running")
    job.pause = True
    return {"pausing": True}


@app.post("/api/pipeline/restart")
def restart(r: StageRequest):
    _guard()
    try:
        return {"message": pipeline.restart(_autonomous(), r.stage, r.reason)}
    except TreeError as e:
        raise _bad(e)


@app.post("/api/pipeline/reconsider")
async def reconsider(r: StageRequest):
    _guard()
    ws = _autonomous()
    if len(r.comment.strip()) < 10:
        raise HTTPException(400, "tell the agent what to reconsider (10+ characters)")
    return _start(f"reconsider: {r.stage}", ws, pipeline.reconsider(ws, r.stage, r.comment))


@app.post("/api/browser/open")
def open_browser():
    ws = workspace.active()
    if ws.kind != "url":
        raise HTTPException(400, "this workspace has no product URL")
    try:
        browser.open_window(ws.url)
    except RuntimeError as e:
        raise HTTPException(500, str(e))
    return {"opened": ws.url}


class Approval(BaseModel):
    id: int
    allow: bool


@app.post("/api/approval")
async def approve(a: Approval):                 # async: the future belongs to the event loop
    pending = approvals.get(a.id)
    if not pending or pending["future"].done():
        raise HTTPException(404, "that request is no longer waiting")
    pending["future"].set_result(a.allow)
    return {"ok": True}


# --- PM / learner decisions and edits ---------------------------------------------

class Decision(BaseModel):
    node_id: str
    reason: str
    status: str = ""


def _decide(action) -> dict:
    _guard()
    try:
        return {"message": action(workspace.active())}
    except (TreeError, GateError) as e:
        raise _bad(e)


@app.post("/api/status")
def set_status(d: Decision):
    return _decide(lambda ws: pm.set_status(ws.tree(), d.node_id, d.status, d.reason))


@app.post("/api/archive")
def archive(d: Decision):
    return _decide(lambda ws: pm.archive(ws.tree(), d.node_id, d.reason))


class NewNode(BaseModel):
    data: dict


@app.post("/api/nodes")
def add_node(n: NewNode):
    def action(ws):
        if n.data.get("type") == "evidence":
            raise TreeError("record evidence through the evidence form, so its source can be checked")
        by = coaches.LEARNER if ws.mode == "coach" else "pm"
        return pm.add_node(ws.tree(), n.data, by=by)
    return _decide(action)


class Edit(BaseModel):
    node_id: str
    fields: dict
    reason: str


@app.post("/api/nodes/edit")
def edit_node(e: Edit):
    return _decide(lambda ws: pm.edit(ws.tree(), e.node_id, e.fields, e.reason))


class NewEvidence(BaseModel):
    source: str = ""                 # a transcript or document file name
    quote: str
    verbatim: bool = True
    category: str = ""
    segment: str
    confidence: str = "medium"
    context: str | None = None
    limitations: str | None = None


@app.post("/api/evidence")
def add_evidence(e: NewEvidence):
    """Evidence the PM or learner records personally. The category follows the source,
    and verbatim quotes are checked against it, exactly as for the agents."""
    def action(ws):
        by = coaches.LEARNER if ws.mode == "coach" else "pm"
        data = dict(type="evidence", quote=e.quote.strip(), segment=e.segment, confidence=e.confidence,
                    context=e.context or None, limitations=e.limitations or None)
        if e.category == "inference":
            data.update(category="inference", verbatim=False, source="learner" if by != "pm" else "pm",
                        source_ref="hypothesis")
        elif ws.kind == "url":
            data.update(category="expert_observation", verbatim=False, source=f"walkthrough:{by}",
                        source_ref=ws.url)
        else:
            text = ws.source_path(e.source).read_text(encoding="utf-8")
            folder = "docs" if ws.kind == "document" else "transcripts"
            if ws.kind == "document":
                if e.category not in ("real_customer", "expert_observation"):
                    raise TreeError("a document gives real_customer quotes or expert_observation")
                data.update(category=e.category, verbatim=True)
            else:
                data.update(category="synthetic", verbatim=e.verbatim)
            if data["verbatim"] and not quote_in_transcript(e.quote, text):
                raise TreeError("that quote is not in the source word for word; copy the exact words "
                                "or untick 'exact quote'")
            data.update(source=Path(e.source).stem, source_ref=f"{folder}/{e.source}")
        node = ws.tree().add(data, by=by)
        return f"saved {node.id}"
    return _decide(action)


class Result(BaseModel):
    experiment_id: str
    result: str
    result_kind: str = "real"


@app.post("/api/experiment/result")
def record_result(r: Result):
    def action(ws):
        if r.result_kind not in ("real", "synthetic"):
            raise TreeError("result_kind is real or synthetic")
        if ws.kind == "scenario" and r.result_kind == "real":
            raise TreeError("a practice scenario has no real customers: reveal the simulated result instead")
        return pm.record_result(ws.tree(), r.experiment_id, r.result, r.result_kind)
    return _decide(action)


class Reset(BaseModel):
    reason: str


@app.post("/api/reset")
def reset(r: Reset):
    def action(ws):
        msg = pm.start_over(ws.tree_path, ws.reports, ws.archive, r.reason)
        job.agent, job.lines = "", []           # clear the console for the new tree
        return msg
    return _decide(action)


# --- export -------------------------------------------------------------------

@app.get("/api/export.json")
def export_json():
    ws = workspace.active()
    return Response(json.dumps(export.to_json(ws), indent=2, ensure_ascii=False), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{ws.slug}-tree.json"'})


@app.get("/api/export.md")
def export_md():
    ws = workspace.active()
    return Response(export.to_markdown(ws), media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{ws.slug}-report.md"'})


# --- Agent 2: the Practice Coach -----------------------------------------------

def _coach_ws():
    ws = workspace.active()
    if ws.mode != "coach":
        raise HTTPException(400, "this is an autonomous workspace; create a Practice Coach workspace")
    return ws


async def _coach_call(coro):
    try:
        return await coro
    except (GateError, TreeError) as e:
        raise _bad(e)


class Persona(BaseModel):
    persona_id: str


class Question(BaseModel):
    question: str


@app.post("/api/interview/start")
def interview_start(p: Persona):
    try:
        return simulator.start(_coach_ws(), p.persona_id)
    except (GateError, TreeError) as e:
        raise _bad(e)


@app.post("/api/interview/ask")
async def interview_ask(q: Question):
    return await _coach_call(simulator.ask(_coach_ws(), q.question))


@app.post("/api/interview/end")
async def interview_end():
    ws = _coach_ws()
    try:
        iv = simulator.end(ws)
    except (GateError, TreeError) as e:
        raise _bad(e)
    msg = await _coach_call(coaches.coach_step(
        ws, "interview", f"I finished my interview with {iv['persona_name']}. Please review it."))
    return {"interview": iv, "feedback": msg}


class CoachMessage(BaseModel):
    step: str
    message: str = ""
    hint: bool = False


@app.post("/api/coach/message")
async def coach_message(m: CoachMessage):
    return await _coach_call(coaches.coach_step(_coach_ws(), m.step, m.message, m.hint))


class ReviewRequest(BaseModel):
    message: str = ""


@app.post("/api/coach/review-tree")
async def coach_review_tree(r: ReviewRequest):
    return await _coach_call(coaches.review_tree(_coach_ws(), r.message))


class Reveal(BaseModel):
    experiment_id: str


@app.post("/api/coach/reveal")
async def coach_reveal(r: Reveal):
    # Any practice-scenario workspace, autonomous or coach: the PM triggers it, the agent never does.
    return {"result": await _coach_call(coaches.reveal_result(workspace.active(), r.experiment_id))}


@app.post("/api/coach/end-session")
async def coach_end_session():
    return await _coach_call(coaches.end_session(_coach_ws()))


# --- the preview server (port 8001): static files from each workspace's app/ ---

@preview.get("/{slug}/{path:path}")
def serve_app(slug: str, path: str):
    try:
        ws = workspace.Workspace(slug)
    except TreeError:
        raise HTTPException(404)
    target = (ws.app / (path or "index.html")).resolve()
    if not target.is_relative_to(ws.app.resolve()) or not target.is_file():
        raise HTTPException(404)
    media = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    return Response(target.read_bytes(), media_type=media, headers={"Cache-Control": "no-store"})


def main() -> None:
    import uvicorn
    sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv()
    workspace.ensure_default()
    print(f"Open http://127.0.0.1:{PORT}   (Ctrl+C to stop)")

    async def serve():
        servers = [uvicorn.Server(uvicorn.Config(a, host="127.0.0.1", port=p, log_level="warning"))
                   for a, p in ((app, PORT), (preview, PREVIEW_PORT))]
        await asyncio.gather(*(s.serve() for s in servers))

    asyncio.run(serve())


if __name__ == "__main__":
    main()
