// Run with: node --test tests/
// The fixture below is placeholder text used only to exercise the rules. The app itself ships no data.
const test = require('node:test');
const assert = require('node:assert/strict');
['framework', 'model', 'rules', 'tree', 'coach'].forEach((f) => require(`../app/${f}.js`));
const CDH = globalThis.CDH;

const long = (s) => `${s} `.repeat(30).trim();   // > 200 characters
const states = (p) => Object.fromEntries(CDH.stepStates(p).map((s) => [s.key, s.state]));

function through(p, upTo) {
  const order = CDH.STEPS.map((s) => s.key);
  const fill = {
    customer() { Object.assign(p.customer, { segment: 'Placeholder segment of testers', valueProposition: 'Placeholder value proposition for testers here', reach: 'Placeholder channel to find testers' }); },
    outcome() { Object.assign(p.outcome, { businessOutcome: 'Placeholder business outcome', behavior: 'Testers do the placeholder action', metric: 'weekly count', baseline: '20%', target: '30%', timeframe: 'Q3', rationale: 'Placeholder reasoning that links the behavior to the business outcome.' }); },
    interviews() {
      ['2026-01-05', '2026-01-12', '2026-01-19'].forEach((d, n) => { const i = CDH.addInterview(p); Object.assign(i, { label: `P${n + 1}`, date: d, prompt: 'Tell me about the last time you did the thing', story: long(`Participant ${n + 1} said the placeholder sentence number ${n + 1} happened.`) }); });
    },
    opportunities() {
      ['First moment', 'Second moment'].forEach((name) => { CDH.addMoment(p).name = name; });
      const quote = (n) => `placeholder sentence number ${n}`;
      [[0, 1], [0, 2], [1, 3], [1, 1]].forEach(([m, n], k) => {
        const o = CDH.addOpportunity(p, '', p.moments[m].id); o.text = `Placeholder need number ${k} in customer words`;
        CDH.addSource(o, p.interviews[n - 1 < 0 ? 0 : n - 1].id); o.sources[0].quote = quote(n);
      });
    },
    target() {
      p.opportunities.slice(0, 2).forEach((o) => { p.assessments[o.id] = { sizing: 'x'.repeat(16), market: 'x'.repeat(16), company: 'x'.repeat(16), customer: 'x'.repeat(16) }; });
      Object.assign(p.target, { oppId: p.opportunities[0].id, rationale: 'Placeholder rationale that is long enough', tradeoff: 'Placeholder trade-off that is long enough' });
    },
    ideas() { for (let n = 0; n < 6; n++) CDH.addIdea(p).text = `Placeholder solution idea number ${n}`; },
    chosen() { p.ideas.slice(0, 3).forEach((i) => { CDH.setChosen(p, i.id, true); p.chosen[i.id].why = 'Placeholder reason this one differs from others'; }); },
    assumptions() {
      CDH.chosenIdeas(p).forEach((i) => {
        p.storyMaps[i.id] = 'Step one, then step two, then step three of the placeholder story.';
        CDH.ASSUMPTION_TYPES.forEach((t, n) => { const a = CDH.addAssumption(p, i.id, t.key); Object.assign(a, { text: `Placeholder ${t.key} assumption`, importance: 'high', evidence: 'low', riskiest: n === 0 }); });
      });
    },
    tests() { CDH.riskiest(p).forEach((a) => { p.tests[a.id] = { method: CDH.TEST_METHODS[0], plan: 'Placeholder plan long enough to pass the gate.', participants: 'Five placeholder testers', successCriteria: 'At least 3 of 5 do the thing', writtenBefore: true }; }); },
    results() {
      CDH.riskiest(p).forEach((a) => Object.assign(p.tests[a.id], { resultText: 'Placeholder observation that is long enough to pass.', ranOn: '2026-02-01', verdict: 'supported' }));
      CDH.chosenIdeas(p).forEach((i, n) => { p.decisions.perSolution[i.id] = { decision: n === 0 ? 'refine' : 'discard', rationale: 'Placeholder decision rationale' }; });
      p.decisions.overall = { choice: 'refine', rationale: 'Placeholder overall rationale that is long enough.' };
    },
  };
  for (const key of order) {
    fill[key]();
    const err = CDH.completeStep(p, key);
    assert.equal(err, '', `step ${key}: ${err} ${JSON.stringify(CDH.validate(p, key).blockers)}`);
    if (key === upTo) break;
  }
  return p;
}

test('a new project is empty and only step 1 is open', () => {
  const p = CDH.newProject();
  assert.equal(p.interviews.length, 0);
  assert.equal(p.opportunities.length, 0);
  const s = states(p);
  assert.equal(s.customer, 'current');
  CDH.STEPS.slice(1).forEach((x) => assert.equal(s[x.key], 'locked'));
});

test('a step cannot be completed while it has blockers, and the next stays locked', () => {
  const p = CDH.newProject();
  assert.match(CDH.completeStep(p, 'customer'), /Not yet/);
  assert.match(CDH.completeStep(p, 'outcome'), /earlier steps/);
  assert.equal(states(p).outcome, 'locked');
});

test('the whole ten-step workflow can be completed in order', () => {
  const p = through(CDH.newProject(), 'results');
  assert.ok(CDH.STEPS.every((s) => states(p)[s.key] === 'done'));
  assert.equal(CDH.currentStep(p), null);
});

test('breaking an earlier step re-locks everything after it', () => {
  const p = through(CDH.newProject(), 'ideas');
  assert.equal(states(p).chosen, 'current');
  p.outcome.behavior = '';
  const s = states(p);
  assert.equal(s.outcome, 'current');
  assert.equal(s.chosen, 'locked');
  p.outcome.behavior = 'Testers do the placeholder action';
  assert.equal(states(p).chosen, 'current');
});

test('an opportunity quote must appear verbatim in the cited interview', () => {
  const p = through(CDH.newProject(), 'interviews');
  CDH.addMoment(p).name = 'Moment one'; CDH.addMoment(p).name = 'Moment two';
  for (let k = 0; k < 4; k++) { const o = CDH.addOpportunity(p, '', p.moments[0].id); o.text = `Placeholder need number ${k}`; CDH.addSource(o, p.interviews[0].id); o.sources[0].quote = 'words the customer never said'; }
  const b = CDH.validate(p, 'opportunities').blockers;
  assert.ok(b.some((x) => /not found in the story/.test(x)));
  p.opportunities.forEach((o, k) => { o.sources[0].interviewId = p.interviews[k % 3].id; o.sources[0].quote = `placeholder sentence number ${(k % 3) + 1}`; });
  assert.equal(CDH.validate(p, 'opportunities').blockers.length, 0);
});

test('interviews: future dates, short stories and copied stories are blockers', () => {
  const p = CDH.newProject();
  for (let n = 0; n < 3; n++) { const i = CDH.addInterview(p); Object.assign(i, { label: `P${n}`, date: '2999-01-01', prompt: 'Tell me about the last time', story: 'too short' }); }
  const b = CDH.validate(p, 'interviews').blockers.join('\n');
  assert.match(b, /future/); assert.match(b, /too short/);
  p.interviews.forEach((i) => { i.date = '2026-01-01'; i.story = long('The same story text'); });
  assert.match(CDH.validate(p, 'interviews').blockers.join('\n'), /same story/);
});

test('exactly three solutions; effort words only warn', () => {
  const p = through(CDH.newProject(), 'ideas');
  p.ideas.slice(0, 4).forEach((i) => CDH.setChosen(p, i.id, true));
  assert.ok(CDH.validate(p, 'chosen').blockers.some((x) => /exactly 3/.test(x)));
  const q = through(CDH.newProject(), 'outcome');
  q.outcome.behavior = 'We will launch a new dashboard';
  assert.ok(CDH.validate(q, 'outcome').warnings.some((x) => /output/.test(x)));
});

test('deleting something that later steps depend on is refused', () => {
  const p = through(CDH.newProject(), 'chosen');
  assert.match(CDH.remove(p, 'idea', CDH.chosenIdeas(p)[0].id), /chosen solutions/);
  assert.match(CDH.remove(p, 'opportunity', p.target.oppId), /target/);
  assert.match(CDH.remove(p, 'interview', p.interviews[0].id), /cites/);
});

test('a result recorded for a test protects its assumption', () => {
  const p = through(CDH.newProject(), 'results');
  const a = CDH.riskiest(p)[0];
  assert.match(CDH.remove(p, 'assumption', a.id), /stays/);
});

test('the tree reflects what was written, marks drafts, and exports', () => {
  const p = through(CDH.newProject(), 'tests');
  const t = CDH.buildTree(p);
  assert.equal(t.type, 'outcome');
  const flat = []; const walk = (n) => { flat.push(n); n.children.forEach(walk); }; walk(t);
  assert.equal(flat.filter((n) => n.type === 'solution').length, 3);
  assert.ok(flat.some((n) => n.target));
  assert.ok(flat.filter((n) => n.type === 'test').every((n) => n.draft === false));
  assert.match(CDH.treeToMarkdown(p), /TARGET OPPORTUNITY/);
});

test('starting a new round archives the old one and reopens the right step', () => {
  const p = through(CDH.newProject(), 'results');
  CDH.startNewCycle(p, 'ideas', 'because');
  assert.equal(p.cycles.length, 1);
  assert.equal(p.ideas.length, 0);
  assert.equal(CDH.currentStep(p), 'ideas');
  CDH.startNewCycle(p, 'target', 'again');
  assert.equal(CDH.currentStep(p), 'target');
  assert.equal(p.cycles.length, 2);
});

test('imports are validated', () => {
  assert.throws(() => CDH.sanitizeImport({ version: 2 }));
  assert.throws(() => CDH.sanitizeImport(null));
  const ok = CDH.sanitizeImport({ version: 1, name: 'x', interviews: 'not a list' });
  assert.ok(Array.isArray(ok.interviews));
});

test('the coach can only read the slice for its step', () => {
  const p = through(CDH.newProject(), 'customer');
  assert.deepEqual(Object.keys(CDH.sliceFor(p, 'customer')), ['customer']);
  assert.ok(!('interviews' in CDH.sliceFor(p, 'outcome')));
});

test('coach findings that quote words the user never wrote are flagged', () => {
  const slice = { outcome: { behavior: 'Testers do the placeholder action' } };
  const r = CDH.checkReview({ findings: [{ quote: 'Testers do the placeholder action' }, { quote: 'a sentence nobody wrote' }, { quote: '' }] }, slice);
  assert.deepEqual(r.findings.map((f) => f.verified), [true, false, true]);
});

test('runCoach sends a forced tool call and parses the review; errors are readable', async () => {
  const p = through(CDH.newProject(), 'customer');
  let sent;
  const ok = async (url, init) => { sent = { url, init, body: JSON.parse(init.body) }; return { ok: true, json: async () => ({ content: [{ type: 'tool_use', name: 'submit_review', input: { verdict: 'needs_work', headline: 'h', findings: [], questions: [] } }] }) }; };
  const r = await CDH.runCoach(p, 'customer', { apiKey: 'k', model: 'm', fetchImpl: ok });
  assert.equal(r.verdict, 'needs_work');
  assert.equal(sent.url, 'https://api.anthropic.com/v1/messages');
  assert.deepEqual(sent.body.tool_choice, { type: 'tool', name: 'submit_review' });
  assert.equal(sent.init.headers['anthropic-dangerous-direct-browser-access'], 'true');
  assert.ok(!sent.body.messages[0].content.includes('interviews'));
  await assert.rejects(CDH.runCoach(p, 'customer', { apiKey: '', model: 'm', fetchImpl: ok }), /API key/);
  const unauth = async () => ({ ok: false, status: 401, json: async () => ({}) });
  await assert.rejects(CDH.runCoach(p, 'customer', { apiKey: 'k', model: 'm', fetchImpl: unauth }), /401/);
});
