"""The seven node types of the Opportunity Solution Tree.

A model checks ONE node in isolation: required fields, allowed values,
and rules that need no other node. Rules that involve other nodes
("an Opportunity's parent must be an Outcome") belong to tree.py and the
Tree Steward, because only they can see the whole tree.

Levels: Outcome (1) > Opportunity (2) > Solution (3) > Assumption > Experiment (4).
Evidence and Decision nodes sit beside the tree and are linked by id.
"""

from datetime import datetime, timezone
from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field, TypeAdapter, model_validator


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --- Shared pieces ------------------------------------------------------------

class StatusChange(BaseModel):
    """One entry in a node's history. History is append-only."""
    at: datetime = Field(default_factory=_now)
    by: str                      # agent name or "pm"
    from_status: str | None
    to_status: str
    reason: str = Field(min_length=3)
    previous: dict | None = None # for edits: the field values before the change


class NodeBase(BaseModel):
    """Fields every node carries: owner, status and links to evidence."""
    model_config = {"extra": "forbid"}   # a typo'd field name is an error, not silently kept

    id: str
    owner: str
    parent_id: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=_now)
    history: list[StatusChange] = Field(default_factory=list)
    archived: bool = False               # killed branches are archived, never deleted
    archived_reason: str | None = None


Level = Literal["low", "medium", "high"]
Rating = Literal["low", "medium", "high", "unknown"]   # "unknown" beats false precision


# --- Level 1: Outcome ---------------------------------------------------------

class CausalChain(BaseModel):
    """'If <behavior> increases, then <business_metric> should move, because <because>.'"""
    behavior: str = Field(min_length=5)
    business_metric: str = Field(min_length=3)
    because: str = Field(min_length=10)


class Outcome(NodeBase):
    type: Literal["outcome"] = "outcome"
    # "proposed" = drafted by the Outcome Framer, waiting for the PM to approve.
    status: Literal["proposed", "active", "paused", "retired"] = "active"
    metric: str
    metric_kind: Literal["business", "product", "traction"]
    measurement: str | None = None       # how exactly it is counted
    # Baseline and target only when evidence supports them; otherwise an open question.
    baseline: float | None = None
    target: float | None = None
    window: str | None = None            # e.g. "Q1 2027"
    causal_chain: CausalChain
    confidence: Level = "medium"
    open_questions: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def only_product_outcomes_are_roots(self):
        if self.metric_kind != "product":
            raise ValueError(
                f"'{self.metric}' is a {self.metric_kind} metric; "
                "only product outcomes can be tree roots"
            )
        if self.baseline is not None and self.baseline == self.target:
            raise ValueError("target equals baseline: nothing to achieve")
        return self


# --- Evidence (linked, not parented) -----------------------------------------

# Where a piece of evidence comes from decides how much it can prove:
#   real_customer       a real customer's words or behavior (a real interview, a quote in research)
#   public_feedback     what customers said in public (app-store reviews, forums)
#   expert_observation  a document's claim or a walkthrough: useful, but not a customer speaking
#   synthetic           a simulated customer: good for practice, proves nothing about real users
#   inference           an agent's or the PM's hypothesis, with no source behind it
EvidenceCategory = Literal["real_customer", "public_feedback", "expert_observation",
                           "synthetic", "inference"]
CUSTOMER_CATEGORIES = {"real_customer", "public_feedback"}


class Evidence(NodeBase):
    type: Literal["evidence"] = "evidence"
    status: Literal["raw", "tagged", "linked"] = "raw"
    category: EvidenceCategory
    # verbatim=True: `quote` is the source's exact words, checked against the source.
    # verbatim=False: `quote` describes a behavior or an observation in our own words.
    verbatim: bool
    quote: str = Field(min_length=10)
    source: str                          # e.g. "interview-03", "analysis:example.com"
    source_ref: str                      # where exactly: "transcripts/03.md", a page, a URL
    date: str | None = None              # collection date, when there is one
    segment: str                         # which customer segment said or did this
    context: str | None = None           # the situation around the quote
    limitations: str | None = None       # why this might mislead (one person, leading question...)
    confidence: Level

    @model_validator(mode="before")
    @classmethod
    def upgrade_v1(cls, data):
        """Trees saved before categories existed had signal_kind + synthetic.

        Old non-synthetic evidence becomes expert_observation even when it was a
        customer quote inside a document: we can't verify it, so we don't promote it.
        """
        if isinstance(data, dict) and "signal_kind" in data:
            data = dict(data)
            kind = data.pop("signal_kind")
            synthetic = data.pop("synthetic", True)
            data["verbatim"] = kind == "verbatim"
            data["category"] = "synthetic" if synthetic else "expert_observation"
            data.setdefault("source_ref", data.get("source", "unknown"))
        return data

    @model_validator(mode="after")
    def inference_is_never_a_quote(self):
        if self.category == "inference" and self.verbatim:
            raise ValueError("an inference has no source to quote; set verbatim to false")
        return self


# --- Level 2: Opportunity -----------------------------------------------------

class Assessment(BaseModel):
    """The Prioritizer's lenses. Words, not scores: the evidence rarely supports numbers."""
    impact: Rating
    severity: Rating
    frequency: Rating
    evidence_quality: Rating
    strategic_relevance: Rating


class Opportunity(NodeBase):
    type: Literal["opportunity"] = "opportunity"
    status: Literal["candidate", "active", "parked", "killed"] = "candidate"
    phrasing: str = Field(min_length=10)     # in the user's language
    opp_type: Literal[
        "unmet_need", "friction", "anxiety", "misunderstanding", "missing_motivation"
    ]
    segment: str | None = None
    assumptions: list[str] = Field(default_factory=list)  # what we believe but haven't checked
    reach_estimate: str | None = None
    # Written by the Opportunity Prioritizer. Ranks are an order among siblings, not a score.
    rank: int | None = None
    rank_rationale: str | None = None
    assessment: Assessment | None = None
    not_now: bool = False

    # No minimum evidence count: a weak opportunity may exist, but it stays visibly weak
    # (see checks.evidence_strength and the Steward's "unsupported"/"single-source" flags).
    @model_validator(mode="after")
    def needs_parent(self):
        if not self.parent_id:
            raise ValueError("an opportunity needs a parent (an outcome or a parent opportunity)")
        return self


# --- Level 3: Solution --------------------------------------------------------

class Solution(NodeBase):
    type: Literal["solution"] = "solution"
    # in_test = shortlisted by the PM for assumption mapping and testing
    status: Literal["proposed", "in_test", "committed", "killed"] = "proposed"
    description: str = Field(min_length=10)
    sol_type: Literal["product", "education", "pricing", "sequencing", "ops", "weird"]
    addresses: str | None = None         # how it addresses the parent opportunity
    mechanism: str | None = None         # why it should move the outcome
    implementation: str | None = None    # what it would take
    main_assumptions: list[str] = Field(default_factory=list)
    drawbacks: str | None = None
    duplicate_of: str | None = None      # tagged by the Solution Generator, never merged

    @model_validator(mode="after")
    def needs_parent(self):
        if not self.parent_id:
            raise ValueError("a solution must hang off an opportunity")
        return self


class Assumption(NodeBase):
    type: Literal["assumption"] = "assumption"
    # supported/refuted only after a completed experiment with a REAL result (tree.py).
    status: Literal["untested", "testing", "supported", "refuted"] = "untested"
    category: Literal["desirability", "usability", "feasibility", "viability"]
    statement: str = Field(min_length=10)
    uncertainty: int = Field(ge=1, le=5)
    damage_if_wrong: int = Field(ge=1, le=5)
    validation_approach: str | None = None
    # Other solutions this assumption also applies to: one test can clear several.
    also_applies_to: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def upgrade_v1(cls, data):
        """The 'value' category was renamed 'desirability' to match the PRD."""
        if isinstance(data, dict) and data.get("category") == "value":
            data = {**data, "category": "desirability"}
        return data

    @property
    def risk(self) -> int:
        """Leap-of-faith score: high uncertainty times high damage goes first."""
        return self.uncertainty * self.damage_if_wrong

    @property
    def risk_priority(self) -> str:
        return "high" if self.risk >= 15 else "medium" if self.risk >= 8 else "low"


# --- Level 4: Experiment ------------------------------------------------------

ExperimentMethod = Literal["prototype_usability", "customer_interview", "fake_door", "concierge",
                           "technical_spike", "landing_page", "desk_research", "data_analysis"]


class Experiment(NodeBase):
    type: Literal["experiment"] = "experiment"
    # A proposed test is not an executed one: only "completed" carries a result.
    status: Literal["proposed", "running", "completed", "cancelled"] = "proposed"
    method: ExperimentMethod
    establishes: str = Field(min_length=10)     # what the test should tell us
    participants: str                           # who or what data
    success_signal: str = Field(min_length=5)
    failure_signal: str = Field(min_length=5)
    cost: Level = "low"
    limitations: str | None = None              # confounders, small samples...
    decision_if_success: str | None = None
    decision_if_failure: str | None = None
    result: str | None = None
    # synthetic = a predefined fictional result in a practice scenario: never validation
    result_kind: Literal["real", "synthetic"] | None = None

    @model_validator(mode="after")
    def result_only_when_completed(self):
        if not self.parent_id:
            raise ValueError("an experiment must test an assumption")
        if self.status == "completed" and not (self.result and self.result_kind):
            raise ValueError("a completed experiment needs a result and its kind (real or synthetic)")
        if self.status != "completed" and (self.result or self.result_kind):
            raise ValueError("only a completed experiment can have a result")
        if self.success_signal.strip().lower() == self.failure_signal.strip().lower():
            raise ValueError("success and failure signals must differ")
        return self


# --- Decision Journal ---------------------------------------------------------

class Decision(NodeBase):
    """One entry in the Decision Journal.

    kind "decision": a PM action (approve, select, shortlist, kill...).
    kind "step": what an agent did in one workflow step, and why.
    """
    type: Literal["decision"] = "decision"
    status: Literal["logged"] = "logged"
    kind: Literal["decision", "step"] = "decision"
    what_changed: str = Field(min_length=5)     # the decision summary
    decided_by: str = "pm"
    stage: str | None = None
    rationale: str | None = None
    alternatives: list[str] = Field(default_factory=list)
    uncertainty: str | None = None
    next_action: str | None = None
    inputs: list[str] = Field(default_factory=list)      # sources the step read
    tools_used: list[str] = Field(default_factory=list)
    artifacts: list[str] = Field(default_factory=list)   # node ids it created or changed


# --- One type for "any node" --------------------------------------------------

# The `type` field tells Pydantic which class to build when reading JSON.
Node = Annotated[
    Union[Outcome, Evidence, Opportunity, Solution, Assumption, Experiment, Decision],
    Field(discriminator="type"),
]
node_adapter = TypeAdapter(Node)
