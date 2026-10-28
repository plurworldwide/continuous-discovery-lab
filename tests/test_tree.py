"""Hard rules of the tree. Run:  .\\.venv\\Scripts\\python.exe -m pytest -q"""

import pytest

from cda.tree import Tree, TreeError

OUTCOME = dict(
    type="outcome", metric="% users updating their pipeline weekly", metric_kind="product",
    baseline=0.22, target=0.35, window="Q1 2027",
    causal_chain=dict(behavior="weekly pipeline updates", business_metric="paid retention",
                      because="users who keep their pipeline current get value and renew"),
)


def evidence(quote):
    return dict(type="evidence", source="interview-01", source_ref="transcripts/01.md",
                date="2026-10-15", segment="career switcher", category="synthetic",
                verbatim=True, quote=quote, confidence="medium")


@pytest.fixture
def tree(tmp_path):
    t = Tree(tmp_path / "tree.json")
    out = t.add(OUTCOME, by="pm")
    e1 = t.add(evidence("I forget which companies I already followed up with"), by="synthesizer")
    e2 = t.add(evidence("My spreadsheet is always two weeks out of date"), by="synthesizer")
    t.add(dict(type="opportunity", parent_id=out.id, phrasing="Users lose track of follow-ups",
               opp_type="friction", evidence_ids=[e1.id, e2.id]), by="finder")
    return t


def test_saves_and_reloads(tree):
    reloaded = Tree(tree.path)
    assert set(reloaded.nodes) == {"out-001", "ev-001", "ev-002", "opp-001"}
    assert reloaded.get("opp-001").history[0].reason == "created"


def test_only_one_outcome_per_tree(tree):
    with pytest.raises(TreeError, match="one tree per outcome"):
        tree.add(OUTCOME, by="pm")


def test_solution_cannot_hang_under_outcome(tree):
    with pytest.raises(TreeError, match="cannot hang under a outcome"):
        tree.add(dict(type="solution", parent_id="out-001",
                      description="Weekly reminder email", sol_type="product"), by="gen")


def test_evidence_links_must_be_evidence(tree):
    with pytest.raises(TreeError, match="not an evidence node"):
        tree.add(dict(type="opportunity", parent_id="out-001", phrasing="Users feel anxious waiting",
                      opp_type="anxiety", evidence_ids=["ev-001", "out-001"]), by="finder")


def test_illegal_status_is_rejected(tree):
    with pytest.raises(TreeError):
        tree.set_status("opp-001", "shipped", by="pm", reason="trying an invalid status")


def test_status_change_is_recorded(tree):
    tree.set_status("opp-001", "active", by="pm", reason="strongest evidence this cycle")
    assert [h.to_status for h in tree.get("opp-001").history] == ["candidate", "active"]


def test_archive_keeps_the_branch(tree):
    archived = tree.archive("out-001", by="pm", reason="outcome replaced after quarterly review")
    assert set(archived) == {"out-001", "opp-001"}
    reloaded = Tree(tree.path)
    assert len(reloaded.nodes) == 4                     # nothing deleted
    assert reloaded.get("opp-001").archived_reason.startswith("outcome replaced")


def test_cannot_add_under_archived_parent(tree):
    tree.archive("opp-001", by="pm", reason="no new evidence in six weeks")
    with pytest.raises(TreeError, match="archived"):
        tree.add(dict(type="solution", parent_id="opp-001",
                      description="Follow-up reminder", sol_type="product"), by="gen")


# --- Evidence categories ------------------------------------------------------

def test_old_trees_upgrade_on_load(tmp_path):
    """Evidence saved before categories existed still loads, and is never promoted."""
    import json
    old = [dict(id="ev-001", owner="synth", type="evidence", source="01", date="2026-10-15",
                segment="s", signal_kind="verbatim", quote="I forget my follow-ups",
                confidence="high", synthetic=True),
           dict(id="ev-002", owner="synth", type="evidence", source="case", date="2026-10-15",
                segment="s", signal_kind="verbatim", quote="Customers say it is slow",
                confidence="high", synthetic=False)]
    (tmp_path / "tree.json").write_text(json.dumps({"nodes": old}), encoding="utf-8")
    t = Tree(tmp_path / "tree.json")
    assert t.get("ev-001").category == "synthetic" and t.get("ev-001").verbatim
    assert t.get("ev-002").category == "expert_observation"
    assert t.get("ev-002").source_ref == "case"


def test_inference_cannot_be_a_quote(tree):
    with pytest.raises(TreeError, match="no source to quote"):
        tree.add({**evidence("Users probably churn because of price"), "category": "inference"},
                 by="pm")


def test_unknown_category_is_rejected(tree):
    with pytest.raises(TreeError):
        tree.add({**evidence("I check the tracker every Monday"), "category": "gut_feeling"},
                 by="pm")
