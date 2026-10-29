"""Workspaces, the Builder's folder fence and the Analyzer's safety gate. No API calls."""

import asyncio

import pytest

from cda import workspace
from cda.agents.analyzer import classify
from cda.agents.builder import folder_gate, inside
from cda.checks import run_checks
from cda.tree import TreeError
from tests.test_tree import OUTCOME


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Every test gets its own data folder."""
    monkeypatch.setattr(workspace, "DATA", tmp_path)
    monkeypatch.setattr(workspace, "ROOT", tmp_path / "workspaces")
    monkeypatch.setattr(workspace, "ACTIVE", tmp_path / "workspaces" / "active.txt")


# --- workspaces ---------------------------------------------------------------

def test_first_run_creates_the_practice_workspace():
    ws = workspace.active()
    assert ws.kind == "scenario"
    assert ws.sources() == ["01.md", "02.md", "03.md"]
    assert ws.mode == "autonomous" and ws.public().product_name == "Pipeline"
    assert (ws.app / "index.html").exists()


def test_markdown_document_workspace():
    ws = workspace.create("Acme case", "document", filename="case.md",
                          data=b"# Case\nChurn is 8% a month.")
    assert workspace.active().slug == ws.slug
    assert ws.sources() == ["case.md"]
    assert "Churn is 8%" in ws.document_text()


def test_bad_inputs_are_refused():
    with pytest.raises(TreeError, match="http"):
        workspace.create("Live", "url", url="example.com")
    with pytest.raises(TreeError, match="upload"):
        workspace.create("Doc", "document")
    with pytest.raises(TreeError, match="only"):
        workspace.create("Doc", "document", filename="case.exe", data=b"x")


def test_same_name_gets_a_new_slug():
    a = workspace.create("Live", "url", url="https://example.com")
    b = workspace.create("Live", "url", url="https://example.com")
    assert a.slug != b.slug


def test_observation_only_opportunity_needs_validation():
    ws = workspace.create("Live", "url", url="https://example.com")
    tree = ws.tree()
    tree.add(OUTCOME, by="pm")
    for i, q in enumerate(["[Home] (friction) Signup asks for 11 fields", "[Home] (friction) No progress bar"]):
        tree.add(dict(type="evidence", source=f"analysis-{i}", source_ref="Home",
                      date="2026-10-16", segment="new user", category="expert_observation",
                      verbatim=False, quote=q, confidence="medium"), by="analyzer")
    tree.add(dict(type="opportunity", parent_id="out-001", phrasing="Signing up takes too long",
                  opp_type="friction", evidence_ids=["ev-001", "ev-002"]), by="finder")
    flag = next(f for f in run_checks(tree) if f.rule == "needs-customer-validation")
    assert flag.severity == "warn"


# --- Builder: only inside the app folder --------------------------------------

def test_builder_paths_stay_inside_the_app(tmp_path):
    app = tmp_path / "app"
    app.mkdir()
    assert inside(app, "index.html")
    assert inside(app, str(app / "js" / "app.js"))
    assert inside(app, None)
    assert not inside(app, "../tree.json")
    assert not inside(app, str(tmp_path / ".env"))


def test_builder_gate_denies_other_tools_and_paths(tmp_path):
    gate = folder_gate(tmp_path)
    run = lambda name, args: asyncio.run(gate(name, args, None)).behavior
    assert run("Write", {"file_path": "index.html"}) == "allow"
    assert run("Read", {"file_path": "../../.env"}) == "deny"
    assert run("Bash", {"command": "dir"}) == "deny"


# --- Analyzer: look freely, ask before changes, never run scripts --------------

@pytest.mark.parametrize("tool,args,expected", [
    ("browser_snapshot", {}, "allow"),
    ("browser_click", {"element": "Settings menu"}, "allow"),
    ("browser_click", {"element": "Save changes button"}, "ask"),
    ("browser_click", {"element": "Delete project"}, "ask"),
    ("browser_type", {"element": "Search box", "text": "invoice"}, "allow"),
    ("browser_type", {"element": "Search box", "text": "invoice", "submit": True}, "ask"),
    ("browser_press_key", {"key": "Enter"}, "ask"),
    ("browser_press_key", {"key": "Escape"}, "allow"),
    ("browser_navigate", {"url": "https://app.example.com/settings"}, "allow"),
    ("browser_navigate", {"url": "https://other-site.com"}, "ask"),
    ("browser_navigate", {"url": "https://example.com/logout"}, "ask"),
    ("browser_evaluate", {"function": "() => 1"}, "deny"),
    ("browser_run_code_unsafe", {"code": "x"}, "deny"),
    ("browser_file_upload", {"paths": ["x"]}, "deny"),
    ("browser_find", {"text": "Pricing"}, "allow"),
    ("browser_click", {"target": "e23"}, "missing-description"),
    ("browser_type", {"target": "e8", "text": "Buy milk", "submit": True}, "missing-description"),
    ("browser_drag", {"startElement": "Card A", "endElement": "Done column"}, "allow"),
    ("browser_drag", {"startElement": "Card A", "endElement": "Delete zone"}, "ask"),
    ("browser_something_new", {}, "ask"),
])
def test_analyzer_classifies_browser_actions(tool, args, expected):
    assert classify("mcp__browser__" + tool, args, "example.com")[0] == expected


def test_synthetic_only_opportunity_is_info_not_warning(tmp_path):
    from cda.tree import Tree
    from tests.test_tree import evidence
    tree = Tree(tmp_path / "tree.json")
    tree.add(OUTCOME, by="pm")
    tree.add(evidence("I forget which companies I already followed up with"), by="synth")
    tree.add({**evidence("My spreadsheet is always two weeks out of date"), "source": "interview-02"}, by="synth")
    tree.add(dict(type="opportunity", parent_id="out-001", phrasing="I lose track of follow-ups",
                  opp_type="friction", evidence_ids=["ev-001", "ev-002"]), by="finder")
    flag = next(f for f in run_checks(tree) if f.rule == "needs-customer-validation")
    assert flag.severity == "info" and "synthetic" in flag.message


def test_delete_moves_the_case_to_trash():
    a = workspace.create("Keep me", "scenario")
    b = workspace.create("Delete me", "url", url="https://example.com")
    msg = workspace.delete(b.slug)
    assert "trash" in msg and not b.root.exists()
    assert any((workspace.DATA / "trash").iterdir())
    assert workspace.active().slug == a.slug          # the active case moves to one that still exists
