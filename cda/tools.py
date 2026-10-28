"""Custom tools: the only way an agent can touch the tree.

Each factory returns the tools for ONE agent role, bound to one tree. What an
agent can do is exactly the list it gets here, so separation of powers is
enforced by construction: the Solution Generator has no ranking tool, the
Prioritizer has no status tool, the Steward cannot write nodes at all.

When a write breaks a rule, the reason goes back to the agent as the tool
result (is_error=True), so it can correct itself.
"""

import html
import re
import urllib.request
from datetime import date
from urllib.parse import urlparse

from claude_agent_sdk import tool

from cda.text import normalize, quote_in_transcript
from cda.tree import Tree, TreeError

CATEGORIES = ("desirability", "usability", "feasibility", "viability")
NON_PRODUCT = {"education", "pricing", "sequencing", "ops"}
RATING = {"type": "string", "enum": ["low", "medium", "high", "unknown"]}
LEVEL = {"type": "string", "enum": ["low", "medium", "high"]}
METHODS = ["prototype_usability", "customer_interview", "fake_door", "concierge",
           "technical_spike", "landing_page", "desk_research", "data_analysis"]

# Phrasings that smuggle a solution into an opportunity, or describe our problem
# instead of the user's. Code catches the obvious cases; the Steward's AI review
# catches the subtle ones.
SOLUTION_PHRASING = re.compile(
    r"\b(needs?|wants?|requires?) (a|an|the|more|better)\b"
    r"|\bshould (have|get|build|add)\b"
    r"|^\s*(our|we)\b",
    re.IGNORECASE,
)


def _reply(text: str, is_error: bool = False) -> dict:
    result = {"content": [{"type": "text", "text": text}]}
    if is_error:
        result["is_error"] = True
    return result


def _refused(reason: str) -> dict:
    return _reply(f"REFUSED: {reason}", is_error=True)


def refusal_tool(refusals: list[dict]):
    @tool("log_refusal", "Record an input you refuse to act on, and why.",
          {"what": str, "reason": str})
    async def log_refusal(args):
        refusals.append(args)
        return _reply("refusal logged")
    return log_refusal


# --- Every workflow step: the Decision Journal entry ---------------------------

def step_tool(tree: Tree, step: dict):
    """The agent's own account of its step. The runner adds what code can see
    (tools used, nodes created) and saves it all as one Decision Journal entry."""

    @tool(
        "report_step",
        "Finish your step for the Decision Journal. Call once, as your last action.",
        {
            "type": "object",
            "properties": {
                "summary": {"type": "string", "description": "What you decided or produced, in one or two sentences"},
                "rationale": {"type": "string", "description": "Why, in plain words"},
                "evidence_ids": {"type": "array", "items": {"type": "string"},
                                 "description": "Evidence that most informed the decision"},
                "alternatives": {"type": "array", "items": {"type": "string"},
                                 "description": "Options you considered and did not choose, each with why not"},
                "uncertainty": {"type": "string",
                                "description": "What is still unknown, weak or could be wrong; evidence gaps"},
                "next_action": {"type": "string", "description": "The discovery activity you recommend next"},
            },
            "required": ["summary", "rationale", "alternatives", "uncertainty", "next_action"],
            "additionalProperties": False,
        },
    )
    async def report_step(args):
        unknown = [e for e in args.get("evidence_ids", []) if e not in tree.nodes]
        if unknown:
            return _refused(f"no such evidence: {unknown}")
        step.update(args)
        return _reply("step recorded")

    return report_step


# --- Research Agent: transcripts and documents ----------------------------------

def evidence_tools(tree: Tree, transcript: str, source: str, source_ref: str,
                   refusals: list[dict], mode: str = "interview"):
    """mode 'interview': a transcript of a simulated customer interview. Code sets the
    category to 'synthetic'; the agent cannot claim it is real.
    mode 'document': an uploaded product case. Every quote must be an exact excerpt;
    the agent may only choose between a customer's words and the document's own claims."""
    common = {
        "segment": {"type": "string", "description": "Customer segment the evidence is about"},
        "confidence": LEVEL,
        "context": {"type": "string", "description": "The situation around it, in one line"},
        "limitations": {"type": "string",
                        "description": "Why it might mislead, e.g. 'one person', 'answer to a leading question'"},
    }
    if mode == "document":
        properties = {
            "category": {"type": "string", "enum": ["real_customer", "expert_observation"],
                         "description": "real_customer = a customer's own words that the document quotes; "
                                        "expert_observation = a fact, metric or claim the document states"},
            "quote": {"type": "string",
                      "description": "Copied EXACTLY from the document, word for word (a short excerpt is best)."},
            **common,
        }
        required = ["category", "quote", "segment", "confidence"]
    else:
        properties = {
            "verbatim": {"type": "boolean",
                         "description": "true = the interviewee's exact words; false = a description of what they did"},
            "quote": {"type": "string",
                      "description": "If verbatim: copied EXACTLY from the transcript. "
                                     "Otherwise: a short factual description of what they did."},
            **common,
        }
        required = ["verbatim", "quote", "segment", "confidence"]

    @tool(
        "add_evidence",
        f"Record ONE piece of evidence from the {mode} as an Evidence node.",
        {"type": "object", "properties": properties, "required": required,
         "additionalProperties": False},
    )
    async def add_evidence(args):
        if mode == "document":
            args = {**args, "verbatim": True}          # a document excerpt is always quoted
        else:
            args = {**args, "category": "synthetic"}   # practice interviews are simulated
        # Deterministic check: never trust the model to quote accurately.
        if args["verbatim"] and not quote_in_transcript(args["quote"], transcript):
            return _refused(f"that quote is not in the {mode} word for word. Copy the exact words"
                            + ("." if mode == "document" else ", or set verbatim to false."))
        try:
            node = tree.add(dict(type="evidence", source=source, source_ref=source_ref,
                                 date=date.today().isoformat(), **args),
                            by=f"{mode}-synthesizer")
        except TreeError as e:
            return _refused(str(e))
        return _reply(f"saved {node.id}")

    return [add_evidence, refusal_tool(refusals)]


# --- Research Agent: public reviews ---------------------------------------------

def page_text(raw_html: str) -> str:
    """Visible text of a web page: drop scripts and tags, unescape entities."""
    text = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", raw_html)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def _fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (discovery research)"})
    with urllib.request.urlopen(req, timeout=20) as res:          # noqa: S310 (http/https only, checked)
        return page_text(res.read(3_000_000).decode("utf-8", "replace"))


def public_feedback_tools(tree: Tree, refusals: list[dict], fetch=_fetch):
    """Public customer feedback: the agent finds pages with WebSearch, reads them with
    fetch_page, and may only quote words that are really on a page it fetched."""
    pages: dict[str, str] = {}

    @tool("fetch_page", "Read a public web page (reviews, forum thread) so you can quote from it.",
          {"url": str})
    async def fetch_page(args):
        url = args["url"].strip()
        if urlparse(url).scheme not in ("http", "https"):
            return _refused("only http(s) pages")
        try:
            pages[url] = fetch(url)
        except Exception as e:                                     # network errors go back to the agent
            return _refused(f"could not read {url}: {e}")
        return _reply(pages[url][:20000] or "(page has no readable text)")

    @tool(
        "add_public_feedback",
        "Record ONE customer statement from a page you fetched, as public_feedback evidence.",
        {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "A page you already read with fetch_page"},
                "quote": {"type": "string", "description": "The customer's words, copied EXACTLY from that page"},
                "segment": {"type": "string"},
                "confidence": LEVEL,
                "context": {"type": "string", "description": "e.g. '1-star app-store review, March 2026'"},
                "limitations": {"type": "string",
                                "description": "e.g. 'self-selected reviewer', 'cannot verify the author'"},
            },
            "required": ["url", "quote", "segment", "confidence", "limitations"],
            "additionalProperties": False,
        },
    )
    async def add_public_feedback(args):
        url = args.pop("url").strip()
        if url not in pages:
            return _refused("fetch that page with fetch_page first; you can only quote what you read")
        if not quote_in_transcript(args["quote"], pages[url]):
            return _refused("that quote is not on the page word for word. Copy the reviewer's exact words.")
        try:
            node = tree.add(dict(type="evidence", category="public_feedback", verbatim=True,
                                 source=f"public:{urlparse(url).hostname}", source_ref=url,
                                 date=date.today().isoformat(), **args), by="research-agent")
        except TreeError as e:
            return _refused(str(e))
        return _reply(f"saved {node.id}")

    return [fetch_page, add_public_feedback, refusal_tool(refusals)]


# --- Research Agent: desk research on a live product ------------------------------

def site_of(host: str) -> str:
    """'app.gc.ai' -> 'gc.ai': the company's own domain, including its subdomains."""
    parts = (host or "").lower().removeprefix("www.").split(".")
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def desk_research_tools(tree: Tree, product_url: str, brief: dict, refusals: list[dict], fetch=_fetch):
    """Public research for a live product: the company's site, blog, docs, socials, news,
    and what customers say about it elsewhere. Every quote must be on a fetched page.

    Category is decided in code from where the page is: anything on the company's own
    domain is the company talking about itself (expert_observation), never customer feedback."""
    pages: dict[str, str] = {}
    company = site_of(urlparse(product_url).hostname or "")

    @tool("fetch_page", "Read a public web page so you can quote from it.", {"url": str})
    async def fetch_page(args):
        url = args["url"].strip()
        if urlparse(url).scheme not in ("http", "https"):
            return _refused("only http(s) pages")
        try:
            pages[url] = fetch(url)
        except Exception as e:                                     # network errors go back to the agent
            return _refused(f"could not read {url}: {e}")
        return _reply(pages[url][:20000] or "(page has no readable text: it may need JavaScript)")

    @tool(
        "record_finding",
        "Record ONE finding from a page you fetched, quoted exactly.",
        {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "A page you already read with fetch_page"},
                "quote": {"type": "string", "description": "Copied EXACTLY from that page"},
                "kind": {"type": "string", "enum": ["company_claim", "customer_voice"],
                         "description": "company_claim = what the company says (site, blog, docs, its socials, "
                                        "press); customer_voice = a customer describing their own experience"},
                "segment": {"type": "string"},
                "confidence": LEVEL,
                "context": {"type": "string", "description": "e.g. 'pricing page', 'G2 review, 2 stars, 2026'"},
                "limitations": {"type": "string"},
            },
            "required": ["url", "quote", "kind", "segment", "confidence", "limitations"],
            "additionalProperties": False,
        },
    )
    async def record_finding(args):
        url = args.pop("url").strip()
        kind = args.pop("kind")
        if url not in pages:
            return _refused("fetch that page with fetch_page first; you can only quote what you read")
        if not quote_in_transcript(args["quote"], pages[url]):
            return _refused("that quote is not on the page word for word. Copy the exact words.")
        host = (urlparse(url).hostname or "").lower()
        own = host == company or host.endswith("." + company)
        if kind == "customer_voice" and own:
            return _refused(f"{host} is the company's own site: what it publishes is a company claim, "
                            "even when it quotes a customer (testimonials are curated). Use company_claim.")
        category = "public_feedback" if kind == "customer_voice" else "expert_observation"
        try:
            node = tree.add(dict(type="evidence", category=category, verbatim=True,
                                 source=f"web:{host}", source_ref=url, date=date.today().isoformat(), **args),
                            by="research-agent")
        except TreeError as e:
            return _refused(str(e))
        return _reply(f"saved {node.id} as {category}")

    @tool(
        "write_company_brief",
        "Finish: the brief the Outcome Framer will read. Call once, at the end.",
        {
            "type": "object",
            "properties": {
                "product": {"type": "string", "description": "What it is and what job it does"},
                "company": {"type": "string", "description": "Who builds it, size and stage if public"},
                "business_model": {"type": "string", "description": "Pricing, plans, who pays"},
                "segments": {"type": "array", "items": {"type": "string"}},
                "positioning": {"type": "string", "description": "How it describes itself vs alternatives"},
                "stated_goals": {"type": "array", "items": {"type": "string"},
                                 "description": "Goals or direction the company states publicly (launches, hiring, blog)"},
                "public_metrics": {"type": "array", "items": {"type": "string"},
                                   "description": "Numbers the company or press publish, with source"},
                "competitors": {"type": "array", "items": {"type": "string"}},
                "customer_themes": {"type": "array", "items": {"type": "string"},
                                    "description": "What customers praise and complain about, with evidence ids"},
                "open_questions": {"type": "array", "items": {"type": "string"},
                                   "description": "What public information cannot tell (e.g. retention, activation)"},
                "sources": {"type": "array", "items": {"type": "string"}, "description": "URLs you read"},
            },
            "required": ["product", "company", "business_model", "segments", "positioning", "stated_goals",
                         "public_metrics", "competitors", "customer_themes", "open_questions", "sources"],
            "additionalProperties": False,
        },
    )
    async def write_company_brief(args):
        unread = [u for u in args["sources"] if u not in pages]
        if unread:
            return _refused(f"list only pages you actually read; not read: {unread[:5]}")
        brief.update(args)
        return _reply("brief saved")

    return [fetch_page, record_finding, write_company_brief, refusal_tool(refusals)]


# --- 1. Outcome Framer --------------------------------------------------------

def outcome_tools(tree: Tree, refusals: list[dict]):
    @tool(
        "propose_outcome",
        "Propose the product outcome that roots this tree. The PM must approve it.",
        {
            "type": "object",
            "properties": {
                "metric": {"type": "string", "description": "A behavior you can count, phrased as a metric"},
                "metric_kind": {"type": "string", "enum": ["business", "product", "traction"]},
                "measurement": {"type": "string", "description": "How exactly it is counted, and over what period"},
                "baseline": {"type": "number", "description": "ONLY if the evidence states it; otherwise omit"},
                "target": {"type": "number", "description": "ONLY with a baseline; otherwise omit"},
                "window": {"type": "string", "description": "e.g. 'Q1 2027'"},
                "behavior": {"type": "string", "description": "IF this customer behavior increases..."},
                "business_metric": {"type": "string", "description": "...THEN this business metric moves..."},
                "because": {"type": "string", "description": "...BECAUSE of this mechanism"},
                "confidence": LEVEL,
                "open_questions": {"type": "array", "items": {"type": "string"},
                                   "description": "Missing baseline data and unsupported assumptions"},
            },
            "required": ["metric", "metric_kind", "measurement", "behavior", "business_metric",
                         "because", "confidence", "open_questions"],
            "additionalProperties": False,
        },
    )
    async def propose_outcome(args):
        if ("baseline" in args) != ("target" in args):
            return _refused("give both baseline and target, or neither (then add the gap to open_questions)")
        chain = {k: args.pop(k) for k in ("behavior", "business_metric", "because")}
        try:
            node = tree.add(dict(type="outcome", status="proposed", causal_chain=chain, **args),
                            by="outcome-framer")
        except TreeError as e:
            return _refused(str(e))
        return _reply(f"proposed {node.id}; waiting for PM approval")

    return [propose_outcome, refusal_tool(refusals)]


# --- 2. Opportunity Finder ----------------------------------------------------

def opportunity_tools(tree: Tree, refusals: list[dict]):
    @tool(
        "add_opportunity",
        "Add ONE opportunity: a customer need, pain point or desire, in the customer's words.",
        {
            "type": "object",
            "properties": {
                "parent_id": {"type": "string", "description": "The outcome id, or a parent opportunity id"},
                "phrasing": {"type": "string", "description": "Customer reality, e.g. 'I lose track of who I applied to'"},
                "opp_type": {"type": "string", "enum": ["unmet_need", "friction", "anxiety",
                                                        "misunderstanding", "missing_motivation"]},
                "segment": {"type": "string", "description": "Which customer segment has it"},
                "evidence_ids": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                "assumptions": {"type": "array", "items": {"type": "string"},
                                "description": "What you believe about it that the evidence does not show"},
                "reach_estimate": {"type": "string", "description": "Rough share of customers affected, and why"},
            },
            "required": ["parent_id", "phrasing", "opp_type", "segment", "evidence_ids",
                         "assumptions", "reach_estimate"],
            "additionalProperties": False,
        },
    )
    async def add_opportunity(args):
        if SOLUTION_PHRASING.search(args["phrasing"]):
            return _refused("this phrasing implies a solution or describes our problem, "
                            "not the customer's. Rewrite it as the customer's reality, and log the "
                            "original with log_refusal.")
        try:
            node = tree.add(dict(type="opportunity", **args), by="opportunity-finder")
        except TreeError as e:
            return _refused(str(e))
        return _reply(f"saved {node.id}")

    return [add_opportunity, refusal_tool(refusals)]


# --- 4. Opportunity Prioritizer -----------------------------------------------

def check_prioritization(args: dict) -> str | None:
    ids = [r["opportunity_id"] for r in args["ranking"]]
    if args["recommended"] != ids[0]:
        return "the recommended opportunity must be first in the ranking"
    if not {d["opportunity_id"] for d in args["deferred"]} <= set(ids):
        return "deferred may only contain ranked opportunities"
    if args["recommended"] in {d["opportunity_id"] for d in args["deferred"]}:
        return "you cannot recommend and defer the same opportunity"
    if not args["uncertainties"]:
        return "name at least one critical uncertainty: there is always one"
    return None


def prioritization_tools(tree: Tree, parent_id: str, report: dict, refusals: list[dict]):
    lens = {k: RATING for k in ("impact", "severity", "frequency", "evidence_quality", "strategic_relevance")}

    @tool(
        "submit_prioritization",
        f"Recommend which opportunity under {parent_id} to explore first, ranking every live sibling.",
        {
            "type": "object",
            "properties": {
                "ranking": {
                    "type": "array",
                    "items": {"type": "object",
                              "properties": {"opportunity_id": {"type": "string"},
                                             "rationale": {"type": "string", "description": "One line on the trade-off"},
                                             **lens},
                              "required": ["opportunity_id", "rationale", *lens],
                              "additionalProperties": False},
                },
                "recommended": {"type": "string", "description": "The opportunity to explore first (= ranking[0])"},
                "criteria": {"type": "string", "description": "How you weighed the lenses, and why for this outcome"},
                "deferred": {"type": "array",
                             "items": {"type": "object",
                                       "properties": {"opportunity_id": {"type": "string"}, "why": {"type": "string"}},
                                       "required": ["opportunity_id", "why"], "additionalProperties": False}},
                "uncertainties": {"type": "array", "items": {"type": "string"},
                                  "description": "What could change this ranking"},
            },
            "required": ["ranking", "recommended", "criteria", "deferred", "uncertainties"],
            "additionalProperties": False,
        },
    )
    async def submit_prioritization(args):
        problem = check_prioritization(args)
        if problem:
            return _refused(problem)
        assessments = {r["opportunity_id"]: {k: r[k] for k in lens} for r in args["ranking"]}
        try:
            moves = tree.set_rank(parent_id, [(r["opportunity_id"], r["rationale"]) for r in args["ranking"]],
                                  {d["opportunity_id"] for d in args["deferred"]},
                                  by="opportunity-prioritizer", assessments=assessments)
        except TreeError as e:
            return _refused(str(e))
        report.update(args, moves=moves)
        return _reply("recommendation saved. moved: " + ("; ".join(moves) or "nothing"))

    return [submit_prioritization, refusal_tool(refusals)]


# --- 5. Solution Generator ----------------------------------------------------

def check_solution_batch(solutions: list[dict], count: int | None = None) -> str | None:
    """Return why the batch is not diverse enough, or None if it is fine."""
    if count is not None and len(solutions) != count:
        return f"the PM asked for exactly {count} solution(s); you sent {len(solutions)}"
    if count is None and not 3 <= len(solutions) <= 5:
        return "send 3 to 5 solutions; a single idea is premature convergence"
    types = [s["sol_type"] for s in solutions]
    if len(solutions) >= 3 and not set(types) & NON_PRODUCT:
        return "include at least one non-software approach (education, pricing, sequencing, ops)"
    texts = [normalize(s["description"]) for s in solutions]
    if len(set(texts)) != len(texts):
        return "two solutions are the same; make each materially different"
    return None


def solution_tools(tree: Tree, opportunity_id: str, refusals: list[dict], count: int | None = None):
    @tool(
        "submit_solutions",
        f"Submit ALL solutions for opportunity {opportunity_id} in one batch. "
        "Saved all together or not at all.",
        {
            "type": "object",
            "properties": {
                "solutions": {
                    "type": "array",
                    "items": {"type": "object",
                              "properties": {
                                  "description": {"type": "string"},
                                  "sol_type": {"type": "string", "enum": ["product", "education", "pricing",
                                                                          "sequencing", "ops", "weird"]},
                                  "addresses": {"type": "string",
                                                "description": "How exactly it addresses the opportunity"},
                                  "mechanism": {"type": "string",
                                                "description": "Why it should move the outcome"},
                                  "implementation": {"type": "string",
                                                     "description": "What it would take to build or run"},
                                  "main_assumptions": {"type": "array", "items": {"type": "string"}},
                                  "drawbacks": {"type": "string"},
                                  "duplicate_of": {"type": "string",
                                                   "description": "Existing solution id it duplicates, if any"},
                              },
                              "required": ["description", "sol_type", "addresses", "mechanism",
                                           "implementation", "main_assumptions", "drawbacks"],
                              "additionalProperties": False},
                },
            },
            "required": ["solutions"],
            "additionalProperties": False,
        },
    )
    async def submit_solutions(args):
        problem = check_solution_batch(args["solutions"], count)
        if problem:
            return _refused(problem)
        try:
            nodes = tree.add_many([dict(type="solution", parent_id=opportunity_id, **s)
                                   for s in args["solutions"]], by="solution-generator")
        except TreeError as e:
            return _refused(str(e))
        return _reply("saved " + ", ".join(n.id for n in nodes))

    return [submit_solutions, refusal_tool(refusals)]


# --- 6. Assumption Mapper -----------------------------------------------------

def check_assumption_batch(shortlist: list[str], assumptions: list[dict],
                           empty_categories: list[dict]) -> str | None:
    """Every shortlisted solution needs every category covered, or a stated reason."""
    for a in assumptions:
        for sid in [a["solution_id"], *a.get("also_applies_to", [])]:
            if sid not in shortlist:
                return f"{sid} is not on the PM's shortlist {shortlist}"
    covered = {(sid, a["category"]) for a in assumptions
               for sid in [a["solution_id"], *a.get("also_applies_to", [])]}
    excused = {(e["solution_id"], e["category"]) for e in empty_categories
               if len(e.get("reason", "").strip()) >= 10}
    for sid in shortlist:
        for cat in CATEGORIES:
            if (sid, cat) not in covered | excused:
                return f"{sid} has no {cat} assumption and no stated reason why"
    return None


def assumption_tools(tree: Tree, shortlist: list[str], refusals: list[dict]):
    @tool(
        "submit_assumptions",
        f"Submit ALL assumptions for the shortlisted solutions {shortlist} in one batch.",
        {
            "type": "object",
            "properties": {
                "assumptions": {
                    "type": "array",
                    "items": {"type": "object",
                              "properties": {
                                  "solution_id": {"type": "string"},
                                  "also_applies_to": {"type": "array", "items": {"type": "string"},
                                                      "description": "Other shortlisted solutions sharing it"},
                                  "category": {"type": "string", "enum": list(CATEGORIES)},
                                  "statement": {"type": "string",
                                                "description": "A belief that could be wrong, e.g. 'Users will...'"},
                                  "uncertainty": {"type": "integer", "minimum": 1, "maximum": 5},
                                  "damage_if_wrong": {"type": "integer", "minimum": 1, "maximum": 5},
                                  "evidence_ids": {"type": "array", "items": {"type": "string"},
                                                   "description": "Evidence that supports or weakens it, if any"},
                                  "validation_approach": {"type": "string",
                                                          "description": "The cheapest way to find out"},
                              },
                              "required": ["solution_id", "category", "statement", "uncertainty",
                                           "damage_if_wrong", "validation_approach"],
                              "additionalProperties": False},
                },
                "empty_categories": {
                    "type": "array",
                    "items": {"type": "object",
                              "properties": {"solution_id": {"type": "string"},
                                             "category": {"type": "string", "enum": list(CATEGORIES)},
                                             "reason": {"type": "string"}},
                              "required": ["solution_id", "category", "reason"],
                              "additionalProperties": False},
                },
            },
            "required": ["assumptions", "empty_categories"],
            "additionalProperties": False,
        },
    )
    async def submit_assumptions(args):
        problem = check_assumption_batch(shortlist, args["assumptions"], args["empty_categories"])
        if problem:
            return _refused(problem)
        items = [dict(type="assumption", parent_id=a.pop("solution_id"), **a) for a in args["assumptions"]]
        try:
            nodes = tree.add_many(items, by="assumption-mapper")
        except TreeError as e:
            return _refused(str(e))
        return _reply("saved " + ", ".join(n.id for n in nodes))

    return [submit_assumptions, refusal_tool(refusals)]


# --- 7. Experiment Designer ---------------------------------------------------

def experiment_tools(tree: Tree, assumption_ids: list[str], refusals: list[dict]):
    @tool(
        "submit_experiments",
        f"Propose cheap tests for the critical assumptions {assumption_ids}, in one batch.",
        {
            "type": "object",
            "properties": {
                "experiments": {
                    "type": "array",
                    "items": {"type": "object",
                              "properties": {
                                  "assumption_id": {"type": "string"},
                                  "method": {"type": "string", "enum": METHODS},
                                  "establishes": {"type": "string",
                                                  "description": "What the test should tell us"},
                                  "participants": {"type": "string",
                                                   "description": "Who takes part, or which data"},
                                  "success_signal": {"type": "string", "description": "Observable, with a threshold"},
                                  "failure_signal": {"type": "string", "description": "Observable, with a threshold"},
                                  "cost": LEVEL,
                                  "limitations": {"type": "string",
                                                  "description": "Confounders, sample size, what it cannot show"},
                                  "decision_if_success": {"type": "string"},
                                  "decision_if_failure": {"type": "string"},
                              },
                              "required": ["assumption_id", "method", "establishes", "participants",
                                           "success_signal", "failure_signal", "cost", "limitations",
                                           "decision_if_success", "decision_if_failure"],
                              "additionalProperties": False},
                },
            },
            "required": ["experiments"],
            "additionalProperties": False,
        },
    )
    async def submit_experiments(args):
        if not args["experiments"]:
            return _refused("propose at least one experiment")
        outside = {e["assumption_id"] for e in args["experiments"]} - set(assumption_ids)
        if outside:
            return _refused(f"{sorted(outside)} are not among the critical assumptions {assumption_ids}")
        # Always "proposed": designing a test is not running it.
        items = [dict(type="experiment", status="proposed", parent_id=e.pop("assumption_id"), **e)
                 for e in args["experiments"]]
        try:
            nodes = tree.add_many(items, by="experiment-designer")
        except TreeError as e:
            return _refused(str(e))
        return _reply("proposed " + ", ".join(n.id for n in nodes))

    return [submit_experiments, refusal_tool(refusals)]


# --- Analyzer -----------------------------------------------------------------

def analyzer_tools(tree: Tree, product: str, report: dict):
    """The Analyzer records what it sees as observations, then writes one report."""

    @tool(
        "record_observation",
        "Record ONE concrete thing you saw while using the product, as an observation.",
        {
            "type": "object",
            "properties": {
                "page": {"type": "string", "description": "Where: page title or URL path"},
                "observation": {"type": "string",
                                "description": "What you saw or experienced, specific and factual"},
                "lens": {"type": "string", "enum": ["friction", "misunderstanding", "anxiety",
                                                    "unmet_need", "missing_motivation", "bug"]},
                "segment": {"type": "string", "description": "Which kind of user this affects"},
                "confidence": LEVEL,
            },
            "required": ["page", "observation", "lens", "segment", "confidence"],
            "additionalProperties": False,
        },
    )
    async def record_observation(args):
        try:
            node = tree.add(dict(type="evidence", source=f"analysis:{product}", source_ref=args["page"],
                                 date=date.today().isoformat(), segment=args["segment"],
                                 category="expert_observation", verbatim=False,
                                 quote=f"[{args['page']}] ({args['lens']}) {args['observation']}",
                                 limitations="an expert walkthrough, not a customer",
                                 confidence=args["confidence"]), by="analyzer")
        except TreeError as e:
            return _refused(str(e))
        return _reply(f"saved {node.id}")

    @tool(
        "write_report",
        "Finish: summarise the walkthrough and list potential opportunities. Call once, at the end.",
        {
            "type": "object",
            "properties": {
                "summary": {"type": "string", "description": "What the product is for and what you covered"},
                "potential_opportunities": {
                    "type": "array",
                    "items": {"type": "object",
                              "properties": {"phrasing": {"type": "string",
                                                          "description": "In the user's words, not a solution"},
                                             "why": {"type": "string"},
                                             "evidence_ids": {"type": "array", "items": {"type": "string"}}},
                              "required": ["phrasing", "why", "evidence_ids"],
                              "additionalProperties": False},
                },
                "not_covered": {"type": "string", "description": "Areas you could not reach or test"},
            },
            "required": ["summary", "potential_opportunities", "not_covered"],
            "additionalProperties": False,
        },
    )
    async def write_report(args):
        bad = [o["phrasing"] for o in args["potential_opportunities"] if SOLUTION_PHRASING.search(o["phrasing"])]
        if bad:
            return _refused(f"these read as solutions, not opportunities: {bad}. Rewrite them in the user's words.")
        report.update(args)
        return _reply("report saved")

    return [record_observation, write_report]


# --- 8. Tree Steward (AI half) ------------------------------------------------

def steward_tools(tree: Tree, findings: list[dict]):
    """The Steward judges and proposes; it has no tool that writes to the tree."""

    def _known(*ids):
        missing = [i for i in ids if i not in tree.nodes]
        return _refused(f"no node {missing}") if missing else None

    @tool("flag_node", "Flag a node that breaks a discovery rule, with a suggested fix.",
          {"node_id": str, "issue": str, "suggestion": str})
    async def flag_node(args):
        if err := _known(args["node_id"]):
            return err
        findings.append({"kind": "flag", **args})
        return _reply("flagged")

    @tool("flag_conflict", "Record two or more pieces of evidence that contradict each other.",
          {"type": "object",
           "properties": {"evidence_ids": {"type": "array", "items": {"type": "string"}, "minItems": 2},
                          "explanation": {"type": "string"},
                          "affected_nodes": {"type": "array", "items": {"type": "string"}}},
           "required": ["evidence_ids", "explanation", "affected_nodes"], "additionalProperties": False})
    async def flag_conflict(args):
        if err := _known(*args["evidence_ids"], *args["affected_nodes"]):
            return err
        findings.append({"kind": "conflict", **args})
        return _reply("conflict recorded")

    @tool("recommend_revisit", "Recommend revisiting a node (an assumption, a priority) in light of new evidence.",
          {"node_id": str, "why": str})
    async def recommend_revisit(args):
        if err := _known(args["node_id"]):
            return err
        findings.append({"kind": "revisit", **args})
        return _reply("recommendation recorded")

    @tool("propose_kill", "Propose that the PM archive a branch, with the evidence-based reason.",
          {"node_id": str, "reason": str})
    async def propose_kill(args):
        if err := _known(args["node_id"]):
            return err
        findings.append({"kind": "kill-proposal", **args})
        return _reply("proposal recorded for the PM")

    return [flag_node, flag_conflict, recommend_revisit, propose_kill]
