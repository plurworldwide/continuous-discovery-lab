"""Research Agent, part 3: desk research on a live product from public sources.

Before anyone frames a goal, it reads what the world can see: the product's own site
(home, pricing, features, docs, changelog), the company blog, its social channels,
press and funding news, and what customers say on review sites and forums. Findings
are quoted exactly; the company's own words become expert_observation, customers'
words elsewhere become public_feedback. It ends with a company brief, saved as a
report, which the Outcome Framer reads together with the UX walkthrough.
"""

from datetime import datetime
from urllib.parse import urlparse

from cda.agents.runner import GateError, run_agent
from cda.config import RESEARCH_BUDGET_USD
from cda.tools import desk_research_tools

SECTIONS = [("product", "Product"), ("company", "Company"), ("business_model", "Business model"),
            ("segments", "Segments"), ("positioning", "Positioning"), ("stated_goals", "Stated goals and direction"),
            ("public_metrics", "Public metrics"), ("competitors", "Competitors"),
            ("customer_themes", "What customers say"), ("open_questions", "What public sources cannot tell"),
            ("sources", "Sources read")]


async def run(ws) -> None:
    if ws.kind != "url":
        raise GateError("desk research works on a live-product workspace")
    tree = ws.tree()
    brief: dict = {}
    refusals: list[dict] = []
    host = urlparse(ws.url).hostname or ws.url
    task = (f"Product: {ws.url} (host {host}).\nResearch it from public sources only. Nobody has given "
            "you a goal: your brief is what the team will set its goal from.")
    await run_agent("desk_researcher", task, tree, desk_research_tools(tree, ws.url, brief, refusals), refusals,
                    builtin_tools=["WebSearch"], allow_builtin=True, budget_usd=RESEARCH_BUDGET_USD,
                    max_turns=60, stage="research", inputs=[ws.url, "public web"])
    if not brief:
        print("\nNo company brief was written; the Outcome Framer will only have the walkthrough.")
        return
    now = datetime.now()
    lines = [f"# Desk research {now:%Y-%m-%d %H:%M}", "", f"Product: {ws.url}", "",
             "Public sources only: company claims are expert observations, reviews are self-selected.", ""]
    for key, title in SECTIONS:
        value = brief[key]
        lines += [f"## {title}", ""]
        lines += [f"- {v}" for v in value] if isinstance(value, list) else [value]
        lines.append("")
    ws.reports.mkdir(parents=True, exist_ok=True)
    path = ws.reports / f"research-{now:%Y-%m-%d-%H%M%S}.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nCompany brief written to {path}")
