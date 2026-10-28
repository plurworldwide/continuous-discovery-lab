"""Rules added with the six agents: batches, ranking, Steward code checks. No API calls."""

from datetime import datetime, timedelta, timezone

import pytest

from cda.checks import run_checks
from cda.tools import SOLUTION_PHRASING, check_assumption_batch, check_solution_batch
from cda.tree import Tree, TreeError
from tests.test_tree import OUTCOME, evidence


@pytest.fixture
def tree(tmp_path):
    t = Tree(tmp_path / "tree.json")
    t.add(OUTCOME, by="pm")
    for q in ["I forget which companies I followed up with",
              "My spreadsheet is always two weeks out of date",
              "I check my email five times a day"]:
        t.add(evidence(q), by="synth")
    for phrasing in ["I lose track of follow-ups", "I never know where I stand"]:
        t.add(dict(type="opportunity", parent_id="out-001", phrasing=phrasing,
                   opp_type="friction", evidence_ids=["ev-001", "ev-002"]), by="finder")
    return t


# --- batches are all or nothing -----------------------------------------------

def test_add_many_rolls_back_on_error(tree):
    good = dict(type="solution", parent_id="opp-001", description="Weekly follow-up digest",
                sol_type="product")
    bad = dict(type="solution", parent_id="out-001", description="Directly under the outcome",
               sol_type="product")
    with pytest.raises(TreeError):
        tree.add_many([good, bad], by="gen")
    assert not tree.of_type("solution")
    assert not Tree(tree.path).of_type("solution")


def sol(t, text):
    return dict(sol_type=t, description=text)


def test_solution_batch_needs_diversity():
    a, b, c = sol("product", "Auto-import"), sol("product", "Inbox scan"), sol("weird", "No tracker at all")
    assert "3 to 5" in check_solution_batch([a])
    assert "non-software" in check_solution_batch([a, b, c])
    assert check_solution_batch([a, b, sol("education", "A follow-up guide")]) is None
    assert "same" in check_solution_batch([a, sol("ops", "Coach call"), sol("ops", "coach   call")])


def test_solution_count_is_configurable():
    one = [sol("product", "Auto-import")]
    assert check_solution_batch(one, count=1) is None            # the PM asked for one
    assert "exactly 2" in check_solution_batch(one, count=2)


def test_assumption_batch_needs_every_category():
    a = [dict(solution_id="sol-001", category=c) for c in ("desirability", "usability", "feasibility")]
    assert "viability" in check_assumption_batch(["sol-001"], a, [])
    excuse = [dict(solution_id="sol-001", category="viability", reason="free internal process, no cost")]
    assert check_assumption_batch(["sol-001"], a, excuse) is None


def test_shared_assumption_counts_for_both_solutions():
    cats = ("desirability", "usability", "feasibility", "viability")
    a = [dict(solution_id="sol-001", also_applies_to=["sol-002"], category=c) for c in cats]
    assert check_assumption_batch(["sol-001", "sol-002"], a, []) is None


# --- ranking ------------------------------------------------------------------

def test_rank_must_cover_all_siblings_without_ties(tree):
    with pytest.raises(TreeError, match="missing"):
        tree.set_rank("out-001", [("opp-001", "strong")], set(), by="p")
    with pytest.raises(TreeError, match="ties"):
        tree.set_rank("out-001", [("opp-001", "a"), ("opp-001", "b")], set(), by="p")


def test_rerank_reports_what_moved(tree):
    tree.set_rank("out-001", [("opp-001", "a"), ("opp-002", "b")], set(), by="p")
    moves = tree.set_rank("out-001", [("opp-002", "new evidence"), ("opp-001", "b")], {"opp-001"}, by="p")
    assert moves == ["opp-002: 2 -> 1", "opp-001: 1 -> 2"]
    assert tree.get("opp-001").not_now


# --- phrasing guard -----------------------------------------------------------

@pytest.mark.parametrize("text", ["Users need a dashboard", "Our onboarding is weak",
                                  "Users want better reminders", "We should build an extension"])
def test_solution_phrasing_is_caught(text):
    assert SOLUTION_PHRASING.search(text)


def test_user_reality_phrasing_passes():
    assert not SOLUTION_PHRASING.search("I lose track of who I applied to")


# --- starting over ------------------------------------------------------------

def test_start_over_archives_instead_of_deleting(tree, tmp_path):
    from cda import pm
    reports, archive = tmp_path / "reports", tmp_path / "archive"
    reports.mkdir()
    (reports / "steward-2026-10-15.md").write_text("old report")

    with pytest.raises(TreeError, match="real reason"):
        pm.start_over(tree.path, reports, archive, "meh")

    pm.start_over(tree.path, reports, archive, "practice run finished, starting a real one")
    assert not tree.path.exists()
    [folder] = archive.iterdir()
    assert len(Tree(folder / tree.path.name).nodes) == len(tree.nodes)     # fully kept
    assert (folder / "steward-2026-10-15.md").exists()
    assert "practice run" in (folder / "reason.txt").read_text()
    assert not Tree(tree.path).nodes                                       # fresh, empty


# --- Steward code checks ------------------------------------------------------

def rules(tree, **kw):
    return {f.rule for f in run_checks(tree, **kw)}


def test_unlinked_evidence_is_reported(tree):
    assert "unlinked-evidence" in rules(tree)          # ev-003 is not linked


def test_duplicate_evidence_is_flagged(tree):
    tree.add(evidence("I check my email five times a day"), by="synth")
    assert "duplicate-evidence" in rules(tree)


def test_stale_branch_after_four_weeks(tree):
    assert "stale-branch" not in rules(tree)
    later = datetime.now(timezone.utc) + timedelta(weeks=5)
    assert "stale-branch" in rules(tree, now=later)


def test_two_active_targets_flagged(tree):
    tree.set_status("opp-001", "active", by="pm", reason="top ranked this cycle")
    tree.set_status("opp-002", "active", by="pm", reason="also want this one")
    assert "multiple-targets" in rules(tree)


def test_refuted_desirability_assumption_proposes_kill(tree):
    tree.set_status("opp-001", "active", by="pm", reason="target")
    s = tree.add(dict(type="solution", parent_id="opp-001", description="Weekly follow-up digest",
                      sol_type="product"), by="gen")
    asm = tree.add(dict(type="assumption", parent_id=s.id, category="value",      # old name upgrades
                        statement="Users will open a weekly digest", uncertainty=4,
                        damage_if_wrong=5), by="mapper")
    assert asm.category == "desirability"
    exp = tree.add(dict(type="experiment", parent_id=asm.id, method="fake_door",
                        establishes="Do users open a weekly digest?", participants="5 active users",
                        success_signal="3 of 5 open it", failure_signal="0 or 1 open it"), by="designer")
    tree.record_result(exp.id, "0 of 5 opened it in two weeks", "real", by="pm")
    tree.set_status(asm.id, "refuted", by="pm", reason="0 of 5 opened it in the test")
    assert "refuted-desirability" in rules(tree)
