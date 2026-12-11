# Continuous Discovery: a guided Opportunity Solution Tree

A free, no-install web app that walks you through Teresa Torres' continuous discovery method one step at a time, builds your **Opportunity Solution Tree** as you go, and puts an AI **coach** on every step to challenge what you wrote.

**You write everything. The app enforces the order. The coaches only review.**

It ships with **no sample data and no simulated customers**. A new project is empty. Every interview, quote, opportunity and test result in your tree is something you typed, from real customers.

> Unofficial and independent. Based on Teresa Torres' book *Continuous Discovery Habits* and her public writing at [producttalk.org](https://www.producttalk.org/opportunity-solution-trees/). Not affiliated with or endorsed by Teresa Torres or Product Talk. The step descriptions here are paraphrased; read the book for the real thing.

## What is product discovery?

Product teams do two things: **delivery** (building and shipping) and **discovery** (deciding *what* is worth building). Discovery is how a team finds out which customer needs are worth addressing, and which solutions will actually work, before spending months building the wrong thing.

## What is continuous discovery?

In *Continuous Discovery Habits*, Torres argues discovery should not be a one-off research phase. It should be a weekly habit: at minimum, the team that builds the product talks to customers every week and runs small research activities, all in pursuit of one clear **desired outcome**. Small, frequent learning beats a big study once a year.

## How it works in Torres' theory

The central tool is the **Opportunity Solution Tree**, a picture of the paths your team might take to reach an outcome:

```
Outcome                      what you are trying to change (a customer behavior you can influence)
 └─ Opportunities            unmet customer needs, pain points and desires you heard in interviews
     └─ Solutions            ideas for the ONE opportunity you chose to work on
         └─ Assumption tests the smallest experiments that could prove an idea wrong
```

Torres' sequence (from [her article](https://www.producttalk.org/opportunity-solution-trees/)) starts with three prerequisites (a theory of your customer, a clear outcome, and three to four story-based interviews) and then nine steps: put the outcome at the top, map the opportunity space, choose a target opportunity, brainstorm solutions for it, choose three, break them into assumptions, test the riskiest ones, evaluate and decide. Opportunities must come from customer stories, never from your own head.

## How this app follows it

Ten steps, in her order. **You cannot open a step until the one before it is complete**, and a step can only be completed when its requirements are met. The tree on the right updates as you type, shows which levels are still drafts, and the banner always tells you the next step.

| # | Step | You write | The gate (enforced in code) | Coach |
| --- | --- | --- | --- | --- |
| 1 | Customer and value proposition | Segment, value, where you will find people to interview | All three filled in | Customer Coach |
| 2 | Outcome | Business outcome; product outcome as a customer behavior with metric, baseline, target, timeframe; the causal link | All fields; warns if it reads like an output | Outcome Coach |
| 3 | Interviews | Each real interview: participant label, date, story prompt, the story | At least 3; dated, not in the future; stories of at least 200 characters; no copied stories | Interview Coach |
| 4 | Opportunity space | Experience-map moments, opportunities under them, parent-child structure | Every opportunity needs an **exact quote found in the interview text** you recorded; evidence from at least 2 interviews | Opportunity Coach |
| 5 | Target | Four-factor assessment (sizing, market, company, customer) of at least 2 opportunities; one chosen | Effort is deliberately left out; warns if you reason about it | Prioritization Coach |
| 6 | Ideas | Solutions for the target only | At least 6 ideas | Ideation Coach |
| 7 | Three solutions | Pick exactly 3 and say why each differs | Exactly 3, each justified | Compare-and-Contrast Coach |
| 8 | Assumptions | Story map; assumptions across desirability, viability, feasibility, usability, ethical; importance and evidence; the riskiest | Every type covered or explained; evidence above "low" needs a pointer; at least one riskiest per solution | Assumption Coach |
| 9 | Test design | Method, plan, participants, success criteria | Criteria written, and confirmed as written *before* the test | Test Design Coach |
| 10 | Results and decision | What you observed, the date, supported/refuted/inconclusive; a decision per solution; the next move | Real observations; decisions consistent with each other | Results Coach |

If you edit an earlier step so it no longer passes, every later step locks again until you fix it. When a round ends, you can start the next one (same target with new ideas, or a new target); the old round is archived, never deleted. A **Tree Reviewer** can check the whole tree for gaps at any time.

### The coaches

Each coach is an AI agent with its own instructions drawn from Torres' method. A coach can only **read** the part of your project its step concerns and return a review. It cannot write, select, complete or change anything. Its rules:

- It must quote your exact words for every finding, and the app checks that the quote really is in your text. Findings with invented quotes are flagged.
- It must not invent customers, quotes, numbers or results.
- It suggests directions and questions, not rewrites of your work.
- Its verdict is advice. You decide when to move on.

## Run it

You need only a browser.

- **Easiest:** download this repository and open `index.html`.
- **Or** serve the folder, for example `python -m http.server`, and open `http://localhost:8000`.

Your project is saved in your browser. Use **Export project (.json)** to back it up or move it, **Export tree (.md)** to share the tree, **Import** to restore.

### Turning on the coaches

The gates work without any AI. To use the coaches, open **Settings** and paste your own [Anthropic API key](https://console.anthropic.com/). Reviews cost a few cents each. The key stays in your browser (forgotten when you close the tab unless you tick "remember") and is sent only to `api.anthropic.com`.

## Privacy

- No account, no backend, no analytics. The app is static files.
- A coach review sends the text of that step, including your interview notes, to Anthropic using your key. **Anonymize participants** and do not use data you may not share.
- Anyone who can use your browser profile can read the saved project and a remembered key.

## What this app cannot do

- It cannot talk to your customers. You run the interviews and the tests outside the app.
- It cannot prove an interview happened. It makes invention hard (dates, minimum story length, no duplicate stories, exact-quote evidence) but it trusts you to be honest.
- The numbers in the gates (3 interviews, 6 ideas, 200-character stories) are guard-rails chosen by this app, except "three solutions" and "three to four interviews", which follow Torres. Change them in [`app/framework.js`](app/framework.js).
- It is a learning and thinking tool, not a substitute for the book or for a product trio working together.

## For developers

```text
index.html          the page
app/framework.js    the ten steps and the app's rule numbers
app/model.js        the project data and safe add/remove/archive operations
app/rules.js        the gates: validate(project, step), stepStates(project)
app/tree.js         builds the tree and the Markdown export
app/coach.js        one prompt per coach, the forced JSON review, the API call
app/ui.js           the interface (user text is never inserted as HTML)
tests/              node --test tests/workflow.test.js  (the fixture is placeholder text for the rules only)
```

No build step, no dependencies. Run the tests with `node --test tests/workflow.test.js` (Node 20+).

Model ids are configurable in Settings; the default is `claude-sonnet-5-5`.
