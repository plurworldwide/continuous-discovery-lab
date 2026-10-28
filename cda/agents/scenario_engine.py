"""Scenario Engine: generates a fictional practice product with hidden customer truths.

Output is validated by the Scenario model (cda/scenario.py) before it is saved:
unique persona ids, problems tied to real personas, enough hidden depth. For the
Autonomous agent it also writes synthetic interview transcripts, consistent with
the personas, that reveal only part of what each persona hides.
"""

import copy
from datetime import date

from claude_agent_sdk import tool
from pydantic import ValidationError

from cda import scenario
from cda.agents.runner import GateError, run_agent
from cda.config import SCENARIO_BUDGET_USD
from cda.tools import _refused, _reply


def _schema() -> dict:
    """The Scenario JSON schema without the drill seed (hand-made for the starter only)."""
    s = copy.deepcopy(scenario.Scenario.model_json_schema())
    hidden = s["$defs"]["ScenarioHidden"]
    hidden["properties"].pop("seed", None)
    hidden["required"] = [r for r in hidden.get("required", []) if r != "seed"]
    s["$defs"].pop("Seed", None)
    return s


def scenario_tools(ws, result: dict, transcripts_wanted: int):
    @tool("submit_scenario", "Submit the whole practice scenario: public brief and hidden truths.", _schema())
    async def submit_scenario(args):
        try:
            sc = scenario.Scenario.model_validate(args)
        except ValidationError as e:
            err = e.errors()[0]
            return _refused(f"invalid scenario at {'.'.join(map(str, err['loc']))}: {err['msg']}")
        if len(sc.hidden.personas) < 3 or len(sc.hidden.problems) < 4 or len(sc.hidden.experiment_results) < 3:
            return _refused("give at least 3 personas, 4 problems and 3 experiment results")
        if any(len(p.hidden_information) < 2 for p in sc.hidden.personas):
            return _refused("every persona needs at least 2 pieces of hidden information")
        scenario.save(ws.scenario_dir, sc)
        result["scenario"] = sc
        return _reply("scenario saved" + (f"; now write {transcripts_wanted} transcripts" if transcripts_wanted else ""))

    @tool("submit_transcript", "Submit ONE synthetic interview transcript with one persona.",
          {"type": "object",
           "properties": {"persona_id": {"type": "string"},
                          "transcript": {"type": "string",
                                         "description": "Markdown: '**Interviewer:** ...' and '**<Name>:** ...' turns"}},
           "required": ["persona_id", "transcript"], "additionalProperties": False})
    async def submit_transcript(args):
        sc = result.get("scenario")
        if not sc:
            return _refused("submit the scenario first")
        persona = next((p for p in sc.hidden.personas if p.id == args["persona_id"]), None)
        if not persona:
            return _refused(f"no persona '{args['persona_id']}'")
        body = args["transcript"].strip()
        if body.count("**Interviewer:**") < 5:
            return _refused("a transcript needs at least 5 interviewer questions")
        n = len(list(ws.transcripts.glob("*.md"))) + 1
        header = (f"---\ninterview_id: interview-{n:02d}\ndate: {date.today()}\n"
                  f"interviewee: {persona.name} (synthetic persona)\nsegment: {persona.segment}\n"
                  f"context: {persona.background}\n---\n\n")
        ws.transcripts.mkdir(parents=True, exist_ok=True)
        (ws.transcripts / f"{n:02d}-{persona.id}.md").write_text(header + body + "\n", encoding="utf-8")
        result.setdefault("transcripts", []).append(persona.id)
        return _reply(f"saved transcript {n:02d} with {persona.name}")

    return [submit_scenario, submit_transcript] if transcripts_wanted else [submit_scenario]


async def run(ws, learner_focus: str = "") -> None:
    """learner_focus = recurring mistakes from the Learning Journal, to adapt difficulty."""
    if ws.kind != "scenario" or not ws.brief:
        raise GateError("this workspace has no brief to generate a scenario from")
    if ws.public():
        raise GateError("this workspace already has a scenario")
    wanted = 3 if ws.mode == "autonomous" else 0
    result: dict = {}
    task = f"Create a practice scenario for: {ws.brief}"
    if wanted:
        task += f"\nAfter the scenario, write {wanted} interview transcripts, one per persona."
    if learner_focus:
        task += f"\n\nThe learner's recent weaknesses (make the scenario exercise them):\n{learner_focus}"
    await run_agent("scenario_engine", task, None, scenario_tools(ws, result, wanted), refusals=[],
                    budget_usd=SCENARIO_BUDGET_USD, max_turns=12, check_tree=False, show_tree=False)
    if "scenario" not in result:
        print("\nNo scenario was saved. Try again, or describe the product more concretely.")
    else:
        print(f"\nScenario '{result['scenario'].public.product_name}' saved"
              + (f" with {len(result.get('transcripts', []))} transcripts." if wanted else "."))
