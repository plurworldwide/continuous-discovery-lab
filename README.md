# Continuous Discovery Lab

An AI-powered environment for practising continuous product discovery (Teresa Torres'
*Continuous Discovery Habits* and Opportunity Solution Trees) without real customers, a
team or an employer. It has two independent agents that share one tree model and one set
of evidence rules:

| | **Agent 1: Autonomous Discovery** | **Agent 2: Practice Coach** |
| --- | --- | --- |
| Who does the work | The AI. You watch and decide at the gates. | You. The AI coaches. |
| What you get | A full discovery cycle with a Decision Journal you can inspect | Simulated customers to interview, a coach per step, scores and a Learning Journal |
| Starts from | A practice product, a PDF/Markdown case, or a live URL | The same three, plus 15-30 minute focused drills |

Its job is not to generate ideas faster. Its job is to make every product decision
traceable to evidence, keep synthetic and expert material visibly apart from real customer
evidence, and make skipping a step expensive.

Built with Python 3.12 and the [Claude Agent SDK](https://code.claude.com/docs/en/agent-sdk),
with a local web app and a command line.

## Design principles

| Principle | How the code enforces it |
| --- | --- |
| **The tree is the state** | Agents never pass free text to each other. They read the tree and write typed nodes through tools, and every write is validated. Pipeline state is computed from the tree, never stored beside it. |
| **Agents argue, humans decide** | No agent has a tool that approves, selects, shortlists, commits or archives. Only you do, and each action writes a Decision Journal entry. |
| **Evidence integrity** | Every piece of evidence has a category. Code sets it from the source, so an agent cannot relabel a simulated interview or a document claim as customer evidence. Verbatim quotes are checked against the source. |
| **Weak is allowed, hidden is not** | There is no minimum evidence count, but every opportunity shows its evidence strength, counted by *source* (five quotes from one interview are one voice). |
| **Proposed is not executed, simulated is not validated** | An experiment only gets a result when it is completed. An assumption can only be supported or refuted by a completed experiment with a **real** result. |
| **Coaches challenge, they don't do your work** | Coaches have no write tools. Feedback must quote what you actually did. Model answers are refused until the coach has challenged you once (or you ask for a hint). Scores need an observed action, or stay unscored. |
| **Nothing is deleted** | Kills, stage restarts and "start over" archive, with a reason. Edits keep the previous value in the node's history. |

## Workspaces

Each workspace is its own folder with its own tree, sessions and decisions. Create or switch
them from the header of the web app.

| Starts from | Evidence comes from | Category |
| --- | --- | --- |
| **Practice product**: the starter job tracker *Pipeline*, or a newly generated one | Synthetic interviews (Autonomous) or your own interviews with simulated customers (Coach) | `synthetic` |
| **Product case**: upload PDF or Markdown | Exact excerpts of the document | `expert_observation`, or `real_customer` for customers quoted in it |
| **Live product**: paste a URL | The Analyzer's walkthrough in a separate Chrome window | `expert_observation` |
| Any (Autonomous) | Public reviews found by the Research Agent | `public_feedback` |
| Any | Your own hypotheses | `inference` (never a quote) |

A practice scenario has a public brief (product, business model, segments, objectives,
constraints, metrics, the challenge) and a hidden half (personas with hidden information
and contradictions, the real customer problems, predefined experiment results). They are
stored in separate files. The Autonomous agent never reads the hidden half.

## Agent 1: Autonomous Discovery

Eight stages, each run by one agent. Each run ends with a Decision Journal entry: what it
decided, why, the evidence, rejected alternatives, what is still uncertain, the next
recommended activity, plus what code observed (inputs, tools used, nodes created).

| # | Stage | Agent | Writes | Key refusals |
| --- | --- | --- | --- | --- |
| 1 | Outcome framing | **Outcome Framer** | One *proposed* outcome: behavior, measurement, causal hypothesis, baseline/target only if evidenced, confidence, open questions | Feature-shaped outcomes, business metrics as the root, invented baselines, gaps in the causal chain |
| 2 | Evidence collection | **Research Agent** | Evidence from transcripts, documents, public reviews (and the **Analyzer** for live products) | Feature requests, speculation, quotes not found in the source |
| 3 | Opportunity identification | **Opportunity Finder** | Opportunities in the customer's voice, with segment, evidence and stated assumptions | Solution-shaped or internal phrasing |
| 4 | Prioritization | **Prioritizer** | A recommendation: ranking, five lenses rated low/medium/high/unknown, criteria, deferred items, uncertainties | Ties, numeric false precision, picking the target |
| 5 | Solution exploration | **Solution Generator** | 3-5 materially different solutions (count configurable) with mechanism, implementation, assumptions, drawbacks | A single idea; no non-software option; judging its own ideas |
| 6 | Assumption mapping | **Assumption Mapper** | Assumptions in all four categories (desirability, usability, feasibility, viability), rated on uncertainty × damage, with a validation approach | Assumptions stated as facts; empty categories without a reason |
| 7 | Experiment design | **Experiment Designer** | *Proposed* experiments for the riskiest assumptions: method, success/failure signals, cost, limitations, decision for each result | Describing a proposed test as run |
| 8 | Learning and iteration | **Tree Steward** | Code checks after every write; an AI review that flags conflicting evidence, unsupported conclusions and what to revisit | Silent deletions; inventing problems |

**Live products start with research, not a goal.** For a URL workspace the stages are:
desk research (the Research Agent reads the product site, pricing, docs, blog, careers,
socials, press and reviews, and writes a company brief) → UX walkthrough (the Analyzer
explores the public pages) → outcome framing from both → the rest of the cycle.

**Autopilot** (on by default) lets you watch the whole cycle end to end: the AI also takes
the gate decisions. It accepts the proposed outcome, selects the Prioritizer's
recommendation as the target, and a **Discovery Lead** agent shortlists 1-3 solutions.
Each decision is logged with its rationale, alternatives and uncertainty. On autopilot
the Analyzer opens Chrome itself, never logs in, and refuses anything that could change
data. Turn autopilot off to make the gate decisions yourself or to explore a logged-in product.

**Your controls:** run end to end, or run the next step; pause between
stages; approve or reject the outcome; accept the recommended target or pick another;
shortlist and commit solutions; ask any stage to **reconsider** with your comment; **restart**
a stage (its output is archived); add evidence yourself; edit nodes (every version is kept);
record real experiment results (or reveal the simulated result in a practice product);
export the tree and the report.

## Agent 2: Practice Coach

You write every node yourself. One coach per step reads your work and responds.

| Step | You do | The coach evaluates |
| --- | --- | --- |
| Outcome framing | Turn the ambiguous challenge into a measurable product outcome | Clarity, measurability, behavioral focus, causal reasoning, unsupported assumptions |
| Customer interviews | Interview a **Customer Simulator** that stays in character, answers only what you ask and doesn't agree with leading questions | Neutral questions, past behavior, follow-ups, premature solutions, missed opportunities |
| Opportunities | Record evidence from your transcripts; write and link opportunities | Problem/solution separation, traceability, synthesis, uncertainty awareness |
| Prioritization | Choose a target and defend it to a demanding stakeholder | Trade-offs, evidence, frequency vs severity, what you postpone |
| Solution ideation | Write competing solutions | Diversity, link to the opportunity, premature convergence, non-software options |
| Assumptions | Map what must be true | Coverage of the four categories, testability, risk ranking |
| Experiments | Design a cheap test; reveal its predefined simulated result and interpret it | Whether it reduces uncertainty; the result is never bent to favour your solution |
| Reflection | End the session | The **Learning Coach** scores six competencies 1-5 (or leaves them unscored) and writes a Learning Journal entry |

The six competencies are outcome reasoning, interview technique, opportunity identification,
prioritization, assumption testing, and learning and adaptation. The Learning Journal keeps
every session across workspaces. Later coaching and generated scenarios read your recurring
mistakes.

**Drills** start from a partly built tree, so you only practise one skill: outcome framing,
interview technique, identifying needs, opportunity mapping, prioritization, ideation,
assumptions, experiment design, contradictory evidence.

## Data model

One tree per workspace (`tree.json`). Every node carries an owner, a status, evidence
links and an append-only history.

| Level | Node | Parent | Statuses |
| --- | --- | --- | --- |
| 1 | Outcome | none (one per tree) | proposed, active, paused, retired |
| 2 | Opportunity | Outcome or Opportunity | candidate, active, parked, killed |
| 3 | Solution | Opportunity | proposed, in_test, committed, killed |
| | Assumption | Solution | untested, testing, supported, refuted |
| 4 | Experiment | Assumption | proposed, running, completed, cancelled |
| | Evidence | none (linked by id) | raw, tagged, linked |
| | Decision (journal) | none | logged |

Rules enforced on every write ([`cda/tree.py`](cda/tree.py), [`cda/models.py`](cda/models.py)):
allowed parent types only; nothing under an archived node; batches all-or-nothing; atomic
saves; unknown fields rejected; no delete function; supported/refuted only with a real
result; a completed experiment needs a result and its kind; only listed fields are editable.
Trees saved by the earlier version are upgraded when loaded.

## Safety

- **Locked-down agents.** No built-in tools (the Research Agent gets WebSearch only), no
  personal Claude settings, only their own tools, and a turn and dollar cap per run.
- **Builder fence.** A permission callback refuses any path outside the workspace's `app/` folder.
- **Analyzer gate** ([`cda/agents/analyzer.py`](cda/agents/analyzer.py)): reading and navigating
  within the product is allowed; save, send, delete, pay, submit, Enter or leaving the site
  need your approval; scripts and uploads are refused.
- **Separate browser profile** (`data/browser-profile/`). You log in yourself.
- **Local only.** The web app listens on `127.0.0.1`; vibecoded apps are served from port 8001.

## Setup

Requires Python 3.12+, Node.js (for the Analyzer) and Google Chrome (for the Analyzer).

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env        # then put your key in .env: ANTHROPIC_API_KEY=sk-ant-...
```

Rough costs (pay-as-you-go): a full autonomous cycle $0.30-0.60, a generated scenario up to
$1.50, one interview question about $0.01-0.03, one coaching reply $0.02-0.10, a session
review up to $0.50, an Analyzer run $0.50-2. The model and caps are in [`cda/config.py`](cda/config.py).

## Run

**Web app** (recommended): `.\.venv\Scripts\python.exe -m cda.web`, then open <http://127.0.0.1:8000>.

The app has one main activity per screen; everything else opens on demand:

| Sidebar | What it is for |
| --- | --- |
| **Discovery Tree** | The OST as a canvas: click a card to open the inspector, double-click to focus a branch, drag to pan, scroll to zoom, filter by level. Assumptions and tests stay folded under solutions until you open them. |
| **Observe AI** | The current stage, progress, one-line summary and the run/pause control; below it, the execution history as a timeline whose entries open to show rationale, alternatives, evidence and uncertainty. |
| **Practice** | The current exercise with one task and one main action; coach feedback, your tree, sources and progress sit in tabs underneath. |
| **Evidence** | Research tools (synthesis, desk research, walkthrough, public reviews) and the searchable, filterable evidence library with linking. |
| **Activity** | The Decision Journal and the integrity checks. |
| **Settings** | Autopilot, exports, keyboard shortcuts, start over. |

The inspector saves text edits automatically (the old value stays in the history). Raw agent
logs live in **Developer details** (<kbd>Ctrl</kbd>+<kbd>`</kbd>). `Ctrl+K` opens the command palette, `/` searches,
`F` fits the tree, `Esc` closes the inspector. `?view=tree` (or observe, practice, evidence,
activity) links straight to a view.

**Always on, with auto-reload** (Windows): a scheduled task, "Continuous Discovery Agents",
runs [`cda/serve.py`](cda/serve.py) at login and restarts the app when a Python file under
`cda/` changes, never while an agent is running. Logs: `data/logs/server.log`.

```powershell
Start-ScheduledTask -TaskName "Continuous Discovery Agents"        # start now
.\.venv\Scripts\python.exe -m cda.serve --status                  # is it running?
.\.venv\Scripts\python.exe -m cda.serve --stop                    # stop until next login
```

**Command line** (`python -m cda --help` lists everything):

```powershell
.\.venv\Scripts\python.exe -m cda new "Retention" --kind scenario                       # Agent 1, starter product
.\.venv\Scripts\python.exe -m cda auto                                                  # run until a decision is needed
.\.venv\Scripts\python.exe -m cda status out-001 active --reason "baseline verified"
.\.venv\Scripts\python.exe -m cda reconsider prioritize "weigh the visa-deadline segment higher"
.\.venv\Scripts\python.exe -m cda new "Practice" --kind scenario --mode coach            # Agent 2
.\.venv\Scripts\python.exe -m cda interview dana                                        # chat in the terminal
.\.venv\Scripts\python.exe -m cda coach outcome "Here is my outcome..." 
.\.venv\Scripts\python.exe -m cda new "Prio drill" --kind scenario --mode coach --drill prioritization
.\.venv\Scripts\python.exe -m cda export --md
```

## Project layout

```text
cda/
  agents/          one file per agent + runner.py (shared, locked-down setup, journal entries)
    prompts/       each agent's and coach's instructions as plain text
  coach/           Agent 2: simulator.py, coaches.py, journal.py
  models.py        node types and single-node rules
  tree.py          the tree: validation, structure rules, edits, results, archive, atomic save
  tools.py         what each agent is allowed to do (custom tools + code checks)
  checks.py        evidence strength and the Tree Steward's code checks
  pipeline.py      Agent 1's stages, gates, autorun, restart, reconsider
  scenario.py      practice scenarios: public brief vs hidden truths
  drills.py        focused drills and their seeded trees
  export.py        JSON and Markdown export
  pm.py            your decisions, each logged in the Decision Journal
  workspace.py     workspaces (mode, kind, drill), uploads, PDF-to-text
  browser.py       the Analyzer's Chrome window
  web.py           FastAPI server (8000) + app preview server (8001)
  cli.py           python -m cda
  static/          the web page
  starter/         starter scenario, 3 synthetic transcripts, job-tracker app, empty app
data/workspaces/   one folder per workspace (not in git)
data/learning_journal.json   the Learning Journal, across workspaces
tests/             rules tests, no API calls
```

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

82 tests cover the tree rules, evidence categories and strength, experiments and results,
edits and history, prioritization, the Decision Journal, the pipeline gates and restarts,
coach workspaces, drills, the interview transcript, the coaching guardrails, the Learning
Journal, public-feedback quoting, export, the Builder's fence and the Analyzer's classifier.
None of them call the API.

## Known limitations

- Practice evidence is synthetic and document/walkthrough evidence is expert observation.
  Real discovery still needs real customer interviews.
- Drills use the starter scenario's seeded tree; generated scenarios support full simulations only.
- Public review search depends on pages being readable without JavaScript.
- The Analyzer doesn't pause for typing that isn't submitted: use a test account on real products.
- Voice interviews and adaptive difficulty beyond "use past mistakes" (PRD P2) are not built.
- Single user, local only; no git history of tree writes yet.
