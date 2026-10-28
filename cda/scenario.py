"""Practice scenarios: a fictional product, its customers, and what they hide.

A scenario has two halves, stored in two files so code can keep them apart:

  scenario/public.json   what a PM would know on day one: product, business model,
                         segments, objectives, constraints, metrics, the challenge.
                         Every agent and coach may read it.
  scenario/hidden.json   what discovery should uncover: personas (with hidden
                         information and contradictions), the real customer problems,
                         and predefined fictional experiment results. Only the Customer
                         Simulator, the result reveal and the coaches' evaluation read it;
                         the Autonomous agent never does.

Everything in a scenario is synthetic. Nothing here is customer evidence.
"""

import json
from pathlib import Path

from pydantic import BaseModel, Field, model_validator

STARTER = Path(__file__).parent / "starter" / "scenario.json"


class ScenarioPublic(BaseModel):
    model_config = {"extra": "forbid"}
    product_name: str
    description: str
    business_model: str
    segments: list[str] = Field(min_length=1)
    objectives: list[str] = Field(min_length=1)
    constraints: list[str] = Field(default_factory=list)
    known_metrics: list[str] = Field(default_factory=list)
    challenge: str = Field(min_length=10)        # the ambiguous business challenge
    learning_objectives: list[str] = Field(default_factory=list)


class Persona(BaseModel):
    model_config = {"extra": "forbid"}
    id: str
    name: str
    segment: str
    background: str
    goals: list[str]
    past_experiences: list[str]                 # concrete episodes a good interviewer can reach
    behaviors: list[str]
    motivations: list[str]
    frustrations: list[str]
    constraints: list[str]
    hidden_information: list[str]               # only revealed by the right question
    contradictions: list[str] = Field(default_factory=list)   # says X, does Y
    speaking_style: str = "plain, conversational"


class Problem(BaseModel):
    model_config = {"extra": "forbid"}
    id: str
    statement: str                              # the real opportunity, in customer words
    segment: str
    severity: str
    personas: list[str]                         # who has it
    discoverable_via: str                       # what kind of question surfaces it


class ExperimentResult(BaseModel):
    model_config = {"extra": "forbid"}
    id: str
    assumption_theme: str                       # what kind of assumption this tests
    fits_methods: list[str]
    result: str                                 # what the (fictional) test showed
    interpretation_notes: str                   # for the coach: what a good reading notices


class Seed(BaseModel):
    """A ready-made partial tree for focused drills. Quotes are exact transcript excerpts."""
    model_config = {"extra": "forbid"}
    outcome: dict
    evidence: list[dict]                        # {key, source, quote, segment, confidence, verbatim}
    opportunities: list[dict]                   # {key, phrasing, opp_type, segment, evidence: [keys]}
    solutions: list[dict] = Field(default_factory=list)      # {key, opportunity, description, sol_type}
    assumptions: list[dict] = Field(default_factory=list)    # {solution, category, statement, uncertainty, damage_if_wrong}


class ScenarioHidden(BaseModel):
    model_config = {"extra": "forbid"}
    personas: list[Persona] = Field(min_length=2)
    problems: list[Problem] = Field(min_length=3)
    experiment_results: list[ExperimentResult] = Field(min_length=2)
    conflicting_evidence: list[str] = Field(default_factory=list)
    seed: Seed | None = None

    @model_validator(mode="after")
    def ids_are_consistent(self):
        ids = [p.id for p in self.personas]
        if len(ids) != len(set(ids)):
            raise ValueError("persona ids must be unique")
        for prob in self.problems:
            unknown = set(prob.personas) - set(ids)
            if unknown:
                raise ValueError(f"problem {prob.id} names unknown personas {sorted(unknown)}")
        rids = [r.id for r in self.experiment_results]
        if len(rids) != len(set(rids)):
            raise ValueError("experiment result ids must be unique")
        return self


class Scenario(BaseModel):
    model_config = {"extra": "forbid"}
    public: ScenarioPublic
    hidden: ScenarioHidden


def save(folder: Path, scenario: Scenario) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "public.json").write_text(scenario.public.model_dump_json(indent=2), encoding="utf-8")
    (folder / "hidden.json").write_text(scenario.hidden.model_dump_json(indent=2), encoding="utf-8")


def load_public(folder: Path) -> ScenarioPublic | None:
    p = folder / "public.json"
    return ScenarioPublic.model_validate_json(p.read_text(encoding="utf-8")) if p.exists() else None


def load_hidden(folder: Path) -> ScenarioHidden | None:
    p = folder / "hidden.json"
    return ScenarioHidden.model_validate_json(p.read_text(encoding="utf-8")) if p.exists() else None


def starter() -> Scenario:
    return Scenario.model_validate(json.loads(STARTER.read_text(encoding="utf-8")))


def public_text(pub: ScenarioPublic | None) -> str:
    """The public brief as plain text, for prompts and the UI."""
    if not pub:
        return ""
    lines = [f"PRODUCT: {pub.product_name} (fictional practice scenario)", pub.description,
             f"Business model: {pub.business_model}",
             "Segments: " + "; ".join(pub.segments),
             "Objectives: " + "; ".join(pub.objectives)]
    if pub.constraints:
        lines.append("Constraints: " + "; ".join(pub.constraints))
    if pub.known_metrics:
        lines.append("Known metrics: " + "; ".join(pub.known_metrics))
    lines.append(f"Challenge: {pub.challenge}")
    return "\n".join(lines)


def persona_card(p: Persona) -> str:
    """Everything the Customer Simulator plays from. Never shown to the learner."""
    def block(title, items):
        return f"{title}:\n" + "\n".join(f"- {i}" for i in items) if items else ""
    return "\n\n".join(x for x in [
        f"You are {p.name}. Segment: {p.segment}.\nBackground: {p.background}\nSpeaking style: {p.speaking_style}",
        block("Goals", p.goals), block("Past experiences (concrete episodes you remember)", p.past_experiences),
        block("Behaviors", p.behaviors), block("Motivations", p.motivations),
        block("Frustrations", p.frustrations), block("Constraints", p.constraints),
        block("Hidden information (reveal ONLY when a question genuinely reaches it)", p.hidden_information),
        block("Contradictions (what you say vs what you do; let them show naturally)", p.contradictions),
    ] if x)


def problems_text(hidden: ScenarioHidden | None) -> str:
    if not hidden:
        return ""
    return "\n".join(f"- {p.id} [{p.segment}, severity {p.severity}; personas {', '.join(p.personas)}] "
                     f"{p.statement} (surfaces via: {p.discoverable_via})" for p in hidden.problems)
