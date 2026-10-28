"""Continuous Discovery Lab rules: evidence strength, experiments, the Decision Journal,
the pipeline, coach workspaces, drills and the coaching guardrails. No API calls."""

import asyncio

import pytest

from cda import coach, export, pipeline, scenario, workspace
from cda.agents.runner import _journal
from cda.checks import evidence_strength, run_checks
from cda.coach import coaches, journal, simulator
from cda.tools import check_prioritization, public_feedback_tools
from cda.tree import Tree, TreeError
from tests.test_tree import OUTCOME, evidence


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(workspace, "DATA", tmp_path)
    monkeypatch.setattr(workspace, "ROOT", tmp_path / "workspaces")
    monkeypatch.setattr(workspace, "ACTIVE", tmp_path / "workspaces" / "active.txt")


@pytest.fixture
def tree(tmp_path):
    t = Tree(tmp_path / "t.json")
    t.add(OUTCOME, by="pm")
    return t


def rules(t):
    return {f.rule for f in run_checks(t)}


def call(tool_obj, args):
    return asyncio.run(tool_obj.handler(args))


# --- evidence strength: no minimum, but weakness stays visible -------------------

def test_opportunity_without_evidence_is_allowed_but_flagged(tree):
    tree.add(dict(type="opportunity", parent_id="out-001", phrasing="I never know where I stand",
                  opp_type="anxiety"), by="pm")
    assert evidence_strength(tree, tree.get("opp-001"))["level"] == "none"
    assert "unsupported" in rules(tree)


def test_many_quotes_from_one_interview_are_one_source(tree):
    for q in ["I forget my follow-ups", "My sheet is out of date", "I gave up on the tracker"]:
        tree.add(evidence(q), by="synth")
    tree.add(dict(type="opportunity", parent_id="out-001", phrasing="I lose track of follow-ups",
                  opp_type="friction", evidence_ids=["ev-001", "ev-002", "ev-003"]), by="finder")
    assert evidence_strength(tree, tree.get("opp-001"))["level"] == "single-source"
    assert "single-source" in rules(tree)


def test_strength_counts_customer_sources(tree):
    ids = []
    for i in range(3):
        ids.append(tree.add({**evidence(f"Real customer quote number {i}"), "category": "real_customer",
                             "source": f"interview-{i}"}, by="pm").id)
    tree.add(dict(type="opportunity", parent_id="out-001", phrasing="I lose track of follow-ups",
                  opp_type="friction", evidence_ids=ids[:2]), by="finder")
    tree.add(dict(type="opportunity", parent_id="out-001", phrasing="I never know where I stand",
                  opp_type="anxiety", evidence_ids=ids), by="finder")
    assert evidence_strength(tree, tree.get("opp-001"))["level"] == "moderate"
    assert evidence_strength(tree, tree.get("opp-002"))["level"] == "strong"


def test_outcome_baseline_is_optional(tmp_path):
    t = Tree(tmp_path / "t.json")
    data = {k: v for k, v in OUTCOME.items() if k not in ("baseline", "target")}
    t.add({**data, "open_questions": ["measure the weekly update rate"]}, by="pm")
    assert "no-baseline" in rules(t)


# --- experiments: proposed is not executed, simulated is not validated -------------

@pytest.fixture
def assumption(tree):
    tree.add(evidence("I forget my follow-ups"), by="synth")
    tree.add(evidence("My sheet is out of date"), by="synth")
    tree.add(dict(type="opportunity", parent_id="out-001", phrasing="I lose track of follow-ups",
                  opp_type="friction", evidence_ids=["ev-001", "ev-002"]), by="finder")
    tree.add(dict(type="solution", parent_id="opp-001", description="Weekly digest email",
                  sol_type="product"), by="gen")
    return tree.add(dict(type="assumption", parent_id="sol-001", category="desirability",
                         statement="Users will open a weekly digest", uncertainty=5, damage_if_wrong=4),
                    by="mapper")


def experiment(parent):
    return dict(type="experiment", parent_id=parent, method="fake_door",
                establishes="Do users want a weekly digest?", participants="200 active users",
                success_signal="10% click the button", failure_signal="under 2% click")


def test_experiment_cannot_be_created_with_a_result(tree, assumption):
    with pytest.raises(TreeError, match="only a completed experiment"):
        tree.add({**experiment(assumption.id), "result": "great success"}, by="designer")


def test_experiment_signals_must_differ(tree, assumption):
    with pytest.raises(TreeError, match="must differ"):
        tree.add({**experiment(assumption.id), "failure_signal": "10% click the button"}, by="designer")


def test_completed_only_through_a_recorded_result(tree, assumption):
    exp = tree.add(experiment(assumption.id), by="designer")
    with pytest.raises(TreeError, match="record the experiment's result"):
        tree.set_status(exp.id, "completed", by="pm", reason="it went well")
    done = tree.record_result(exp.id, "14 of 200 clicked (7%)", "real", by="pm")
    assert done.status == "completed" and done.result_kind == "real"
    with pytest.raises(TreeError, match="already has a result"):
        tree.record_result(exp.id, "again", "real", by="pm")


def test_simulated_result_never_validates_an_assumption(tree, assumption):
    exp = tree.add(experiment(assumption.id), by="designer")
    with pytest.raises(TreeError, match="real result"):
        tree.set_status(assumption.id, "supported", by="pm", reason="the interviews loved it")
    tree.record_result(exp.id, "fictional: 14% clicked", "synthetic", by="scenario")
    with pytest.raises(TreeError, match="Simulated results"):
        tree.set_status(assumption.id, "supported", by="pm", reason="the simulation says so")
    assert "simulated-result-only" in rules(tree)


def test_untested_leap_of_faith_is_reported(tree, assumption):
    assert "untested-leap-of-faith" in rules(tree)       # risk 20, no experiment


# --- edits keep every version ---------------------------------------------------------

def test_edit_keeps_the_previous_version(tree, assumption):
    tree.edit("opp-001", {"phrasing": "I lose track of who I followed up with"}, by="pm", reason="sharper")
    last = tree.get("opp-001").history[-1]
    assert last.previous == {"phrasing": "I lose track of follow-ups"}
    with pytest.raises(TreeError, match="cannot edit"):
        tree.edit("opp-001", {"status": "active"}, by="pm", reason="sneaky")


# --- prioritization: a recommendation, not false precision ------------------------------

def test_prioritization_rules():
    ranking = [{"opportunity_id": "opp-001"}, {"opportunity_id": "opp-002"}]
    base = dict(ranking=ranking, recommended="opp-001", deferred=[], uncertainties=["few sources"])
    assert check_prioritization(base) is None
    assert "first" in check_prioritization({**base, "recommended": "opp-002"})
    assert "uncertainty" in check_prioritization({**base, "uncertainties": []})
    assert "defer" in check_prioritization({**base, "deferred": [{"opportunity_id": "opp-001", "why": "x"}]})


# --- the Decision Journal ---------------------------------------------------------------

def test_step_journal_entry_combines_agent_and_code(tree, assumption):
    step = dict(summary="Proposed one outcome", rationale="It is a behavior", alternatives=["revenue: lagging"],
                uncertainty="baseline unverified", next_action="interview 3 users", evidence_ids=["ev-001", "nope"])
    _journal(tree, "outcome-framer", "frame", step, "", ["request"], ["propose_outcome", "report_step"],
             ["out-001"], [dict(what="launch X", reason="feature")])
    d = tree.of_type("decision")[-1]
    assert d.kind == "step" and d.stage == "frame" and d.evidence_ids == ["ev-001"]
    assert d.tools_used == ["propose_outcome"] and d.artifacts == ["out-001"]
    assert any("refused: launch X" in a for a in d.alternatives)


# --- the pipeline -----------------------------------------------------------------------

def test_pipeline_gates_follow_the_tree():
    ws = workspace.create("Auto", "scenario")
    states = {s["key"]: s["state"] for s in pipeline.status(ws)}
    assert states["frame"] == "ready" and states["evidence"] == "blocked"
    tree = ws.tree()
    tree.add({**OUTCOME, "status": "proposed"}, by="outcome-framer")
    assert pipeline.next_stage(ws)["state"] == "waiting"
    tree.set_status("out-001", "active", by="pm", reason="baseline verified")
    nxt = pipeline.next_stage(ws)
    assert nxt["key"] == "evidence" and "3 source(s)" in nxt["detail"]


def test_restart_archives_a_stages_output():
    ws = workspace.create("Auto", "scenario")
    tree = ws.tree()
    tree.add(OUTCOME, by="pm")
    tree.add(evidence("I forget my follow-ups"), by="interview-synthesizer")
    _journal(tree, "interview_synthesizer", "evidence", {}, "read 01", ["transcripts/01.md"], [], [], [])
    assert pipeline.pending_sources(ws, ws.tree()) == ["02.md", "03.md"]
    pipeline.restart(ws, "evidence", "the synthesis missed the follow-up theme")
    fresh = ws.tree()
    assert not fresh.of_type("evidence") and len(fresh.nodes) > 2             # archived, not deleted
    assert pipeline.pending_sources(ws, fresh) == ["01.md", "02.md", "03.md"]


# --- coach workspaces, scenarios and drills -------------------------------------------

def test_coach_workspace_has_a_scenario_but_no_ready_made_interviews():
    ws = workspace.create("Practice", "scenario", mode="coach")
    assert ws.public().product_name == "Pipeline"
    assert ws.sources() == [] and not ws.app.exists()
    assert {p["id"] for p in simulator.personas(ws)} == {"dana", "marcus", "priya"}
    assert "hidden_information" not in str(simulator.personas(ws))          # learner never sees the card


def test_public_brief_never_contains_hidden_truths():
    sc = scenario.starter()
    brief = scenario.public_text(sc.public)
    for p in sc.hidden.personas:
        for secret in p.hidden_information:
            assert secret not in brief


def test_drills_start_from_a_partial_tree():
    ws = workspace.create("Drill", "scenario", mode="coach", drill="prioritization")
    t = ws.tree()
    assert len(t.of_type("opportunity")) == 4 and not t.of_type("solution")
    ws2 = workspace.create("Drill 2", "scenario", mode="coach", drill="experiment_design")
    assert len(ws2.tree().of_type("assumption")) == 4
    with pytest.raises(TreeError, match="Practice Coach"):
        workspace.create("Bad", "scenario", mode="autonomous", drill="ideation")


def test_interview_saves_a_synthetic_transcript():
    ws = workspace.create("Practice", "scenario", mode="coach")
    iv = simulator.start(ws, "dana")
    with pytest.raises(Exception, match="finish the interview"):
        simulator.start(ws, "marcus")
    iv["turns"] = [{"role": "interviewer", "text": "Tell me about last Sunday."},
                   {"role": "customer", "text": "I planned my week and panicked."}] * 2
    simulator._save(ws, iv)
    done = simulator.end(ws)
    text = (ws.root / done["transcript"]).read_text(encoding="utf-8")
    assert "synthetic persona" in text and "**Interviewer:** Tell me about last Sunday." in text
    assert ws.sources() == ["01-interview-dana.md"]


# --- coaching guardrails ---------------------------------------------------------------

def test_feedback_must_quote_the_learner_and_wait_before_model_answers():
    material = "Would you pay for a Chrome extension?"
    out: dict = {}
    t = coaches.feedback_tool(material, "interview_technique", False, "first turn", out)
    ok = {"reply": "What did Dana do last time?", "strengths": [],
          "issues": [{"observed": "Would you pay for a Chrome extension", "issue": "hypothetical",
                      "question": "What did she do instead?"}]}
    assert not call(t, ok).get("is_error")
    invented = {**ok, "issues": [{**ok["issues"][0], "observed": "asked great follow-ups"}]}
    assert call(t, invented).get("is_error")
    assert "no model answer yet" in call(t, {**ok, "model_answer": "Ask: tell me about..."})["content"][0]["text"]
    unscored = {**ok, "score": {"competency": "interview_technique", "score": 2,
                                "observed": "never asked anything", "rationale": "x"}}
    assert call(t, unscored).get("is_error")
    null_score = {**ok, "score": {"competency": "interview_technique", "score": None, "observed": "",
                                  "rationale": "one question is not enough"}}
    assert not call(t, null_score).get("is_error")


def test_journal_entry_scores_all_six_competencies():
    out: dict = {}
    t = coaches.journal_tool("I picked follow-up anxiety because three sources mention it", out)
    base = dict(practiced_skills=["prioritization"], decisions=[], strengths=[], weaknesses=[],
                recurring_mistakes=[], recommendations=[], next_objective="x", next_exercise="ideation",
                summary="Good start.")
    nulls = [{"competency": c, "score": None, "observed": "", "rationale": "not exercised"}
             for c in coach.COMPETENCIES]
    assert call(t, {**base, "scores": nulls[:5]}).get("is_error")
    scored = [{**nulls[3], "score": 4, "observed": "three sources mention it"}] + nulls[:3] + nulls[4:]
    assert not call(t, {**base, "scores": scored}).get("is_error")
    journal.add({"workspace": "w", **out})
    assert journal.progress()["prioritization"][0]["score"] == 4


# --- public feedback can only quote what was fetched -------------------------------------

def test_public_feedback_quotes_must_be_on_the_page(tree):
    tools = {t.name: t for t in public_feedback_tools(tree, [], fetch=lambda url: "I lost track of 30 jobs. Awful.")}
    args = dict(url="https://reviews.example.com/app", quote="I lost track of 30 jobs", segment="job seekers",
                confidence="medium", limitations="self-selected reviewer")
    assert call(tools["add_public_feedback"], dict(args)).get("is_error")            # not fetched yet
    call(tools["fetch_page"], {"url": args["url"]})
    assert call(tools["add_public_feedback"], {**args, "quote": "I loved it"}).get("is_error")
    assert not call(tools["add_public_feedback"], dict(args)).get("is_error")
    assert tree.of_type("evidence")[-1].category == "public_feedback"


# --- export ------------------------------------------------------------------------------

def test_markdown_report_labels_synthetic_evidence():
    from cda import pm
    ws = workspace.create("Drill", "scenario", mode="coach", drill="experiment_design")
    pm.log_decision(ws.tree(), "picked asm-001 to test first", [])
    md = export.to_markdown(ws)
    for section in ("## Outcome and causal hypothesis", "## Opportunity Solution Tree", "## Assumption map",
                    "## Evidence repository", "## Decision Journal"):
        assert section in md
    assert "SYNTHETIC" in md and "validates nothing" in md
    assert export.to_json(ws)["nodes"]


# --- live products: research first, then walkthrough, then the goal ------------------

def test_url_workspace_researches_before_framing():
    ws = workspace.create("Live", "url", url="https://app.example.com")
    states = [(s["key"], s["state"]) for s in pipeline.status(ws)]
    assert states[:3] == [("research", "ready"), ("walkthrough", "blocked"), ("frame", "blocked")]
    tree = ws.tree()
    _journal(tree, "desk_researcher", "research", {}, "brief", [ws.url], [], [], [])
    assert pipeline.next_stage(ws)["key"] == "walkthrough"
    assert pipeline.next_stage(ws)["state"] == "ready"           # autopilot is on by default
    ws.set_autopilot(False)
    assert pipeline.next_stage(ws)["state"] == "waiting"         # without autopilot: log in first


def test_company_pages_are_never_customer_feedback(tree):
    from cda.tools import desk_research_tools
    pages = {"https://blog.example.com/post": "Customers love us: 'It saved me hours every week.'",
             "https://www.g2.com/products/x": "It saved me hours every week, but exports break."}
    tools = {t.name: t for t in desk_research_tools(tree, "https://app.example.com", {}, [],
                                                    fetch=lambda url: pages[url])}
    for url in pages:
        call(tools["fetch_page"], {"url": url})
    args = dict(quote="It saved me hours every week", kind="customer_voice", segment="users",
                confidence="medium", limitations="testimonial")
    assert call(tools["record_finding"], {**args, "url": "https://blog.example.com/post"}).get("is_error")
    assert not call(tools["record_finding"], {**args, "url": "https://blog.example.com/post", "kind": "company_claim"}).get("is_error")
    assert not call(tools["record_finding"], {**args, "url": "https://www.g2.com/products/x"}).get("is_error")
    cats = [e.category for e in tree.of_type("evidence")]
    assert cats == ["expert_observation", "public_feedback"]


def test_autopilot_decides_the_simple_gates_and_logs_why():
    from cda import autopilot
    ws = workspace.create("Auto", "scenario")
    tree = ws.tree()
    tree.add({**OUTCOME, "status": "proposed", "open_questions": ["verify the baseline"]}, by="outcome-framer")
    autopilot.approve_outcome(tree)
    assert tree.get("out-001").status == "active"
    for i, q in enumerate(["I forget my follow-ups", "My sheet is out of date"]):
        tree.add({**evidence(q), "source": f"i-{i}"}, by="synth")
    for p in ("I lose track of follow-ups", "I never know where I stand"):
        tree.add(dict(type="opportunity", parent_id="out-001", phrasing=p, opp_type="friction",
                      evidence_ids=["ev-001", "ev-002"]), by="finder")
    tree.set_rank("out-001", [("opp-002", "more severe"), ("opp-001", "less severe")], set(), by="prioritizer")
    autopilot.select_target(tree)
    assert tree.get("opp-002").status == "active"
    auto = [d for d in tree.of_type("decision") if d.decided_by == "autopilot"]
    assert len(auto) == 2 and auto[0].uncertainty == "verify the baseline"
    assert any("opp-001" in a for a in auto[1].alternatives)


def test_tree_review_comments_must_quote_their_node():
    from cda.tree import Tree as T
    ws = workspace.create("Review", "scenario", mode="coach")
    t = T(ws.tree_path)
    t.add({**OUTCOME}, by="learner")
    t.add(dict(type="opportunity", parent_id="out-001", phrasing="It takes too much effort to keep my applications updated",
               opp_type="friction"), by="learner")
    out: dict = {}
    tool_ = coaches.tree_review_tool(t, coaches.learner_material(ws, t), out)
    base = dict(summary="Good start; link evidence first.", strengths=[], gaps=["no solutions yet"], next_steps=["link evidence"])
    pinned = {"node_id": "opp-001", "observed": "too much effort", "kind": "issue",
              "comment": "No evidence is linked.", "question": "Which quotes show this?"}
    assert not call(tool_, {**base, "node_comments": [pinned]}).get("is_error")
    assert call(tool_, {**base, "node_comments": [{**pinned, "node_id": "out-001"}]}).get("is_error")   # not that node's words
    assert call(tool_, {**base, "node_comments": [{**pinned, "node_id": "opp-999"}]}).get("is_error")  # no such node
    assert "tree_review" in coach.STEP_KEYS
