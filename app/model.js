/* The project: everything the user wrote, as plain JSON. No sample data lives here:
 * a new project is empty, and every value in it was typed by the user. */
(function (root) {
  const CDH = (root.CDH = root.CDH || {});

  let counter = 0;
  CDH.uid = (prefix) => `${prefix}_${Date.now().toString(36)}${(counter++).toString(36)}${Math.random().toString(36).slice(2, 5)}`;

  CDH.newProject = (name) => ({
    version: 1,
    name: name || 'My discovery',
    createdAt: new Date().toISOString(),
    customer: { segment: '', valueProposition: '', reach: '' },
    outcome: { businessOutcome: '', behavior: '', metric: '', baseline: '', target: '', timeframe: '', rationale: '' },
    interviews: [],     // {id, label, date, facts, prompt, story, memorableQuote}
    moments: [],        // {id, name}
    opportunities: [],  // {id, text, momentId, parentId, sources:[{interviewId, quote}]}
    assessments: {},    // oppId -> {sizing, market, company, customer}
    target: { oppId: '', rationale: '', tradeoff: '' },
    ideas: [],          // {id, text, how}
    chosen: {},         // ideaId -> {why}
    storyMaps: {},      // ideaId -> text
    noneNotes: {},      // `${ideaId}:${type}` -> why this type has no assumption
    assumptions: [],    // {id, ideaId, type, text, importance, evidence, evidenceNote, riskiest}
    tests: {},          // assumptionId -> {method, plan, participants, successCriteria, writtenBefore, resultText, ranOn, verdict}
    decisions: { perSolution: {}, overall: { choice: '', rationale: '' } },
    confirmed: {},      // stepKey -> true once the user pressed "Complete step"
    reviews: {},        // stepKey -> latest coach review
    cycles: [],         // archived earlier rounds (target onward)
  });

  const byId = (list, id) => list.find((x) => x.id === id);
  CDH.byId = byId;

  CDH.addInterview = (p) => { const x = { id: CDH.uid('int'), label: '', date: '', facts: '', prompt: '', story: '', memorableQuote: '' }; p.interviews.push(x); return x; };
  CDH.addMoment = (p) => { const x = { id: CDH.uid('mom'), name: '' }; p.moments.push(x); return x; };
  CDH.addOpportunity = (p, parentId, momentId) => {
    const parent = parentId ? byId(p.opportunities, parentId) : null;
    const x = { id: CDH.uid('opp'), text: '', momentId: parent ? parent.momentId : momentId || (p.moments[0] && p.moments[0].id) || '', parentId: parentId || '', sources: [] };
    p.opportunities.push(x); return x;
  };
  CDH.addSource = (opp, interviewId) => { opp.sources.push({ interviewId: interviewId || '', quote: '' }); };
  CDH.addIdea = (p) => { const x = { id: CDH.uid('idea'), text: '', how: '' }; p.ideas.push(x); return x; };
  CDH.addAssumption = (p, ideaId, type) => {
    const x = { id: CDH.uid('asm'), ideaId, type, text: '', importance: '', evidence: '', evidenceNote: '', riskiest: false };
    p.assumptions.push(x); return x;
  };

  // Deleting is allowed only when nothing further down the tree depends on the item.
  // Returns an error string, or '' when the item was deleted.
  CDH.remove = (p, kind, id) => {
    if (kind === 'interview') {
      if (p.opportunities.some((o) => o.sources.some((s) => s.interviewId === id))) return 'An opportunity cites this interview as evidence. Remove or change that evidence first.';
      p.interviews = p.interviews.filter((x) => x.id !== id);
    } else if (kind === 'moment') {
      if (p.opportunities.some((o) => o.momentId === id)) return 'Opportunities sit under this moment. Move or delete them first.';
      p.moments = p.moments.filter((x) => x.id !== id);
    } else if (kind === 'opportunity') {
      if (p.opportunities.some((o) => o.parentId === id)) return 'This opportunity has child opportunities. Delete or move them first.';
      if (p.target.oppId === id) return 'This is your target opportunity. Change the target first.';
      p.opportunities = p.opportunities.filter((x) => x.id !== id);
      delete p.assessments[id];
    } else if (kind === 'idea') {
      if (p.chosen[id]) return 'This idea is one of your three chosen solutions. Unselect it first.';
      p.ideas = p.ideas.filter((x) => x.id !== id);
    } else if (kind === 'assumption') {
      const t = p.tests[id];
      if (t && (t.resultText || '').trim()) return 'A test result is recorded for this assumption, so it stays.';
      p.assumptions = p.assumptions.filter((x) => x.id !== id);
      delete p.tests[id];
    }
    return '';
  };

  // Selecting an idea as one of the chosen three, and un-selecting it (which drops what depended on it).
  CDH.setChosen = (p, ideaId, on) => {
    if (on) { if (!p.chosen[ideaId]) p.chosen[ideaId] = { why: '' }; return ''; }
    const blocked = p.assumptions.some((a) => a.ideaId === ideaId && p.tests[a.id] && (p.tests[a.id].resultText || '').trim());
    if (blocked) return 'Test results are recorded for this solution, so it stays.';
    p.assumptions.filter((a) => a.ideaId === ideaId).forEach((a) => delete p.tests[a.id]);
    p.assumptions = p.assumptions.filter((a) => a.ideaId !== ideaId);
    delete p.chosen[ideaId]; delete p.storyMaps[ideaId]; delete p.decisions.perSolution[ideaId];
    Object.keys(p.noneNotes).filter((k) => k.startsWith(ideaId + ':')).forEach((k) => delete p.noneNotes[k]);
    return '';
  };

  // Changing the target invalidates everything built on the old one; the old work is archived, not lost.
  CDH.archiveCycle = (p, reason) => {
    const snapshot = {
      closedAt: new Date().toISOString(), reason,
      target: JSON.parse(JSON.stringify(p.target)),
      ideas: JSON.parse(JSON.stringify(p.ideas)),
      chosen: JSON.parse(JSON.stringify(p.chosen)),
      assumptions: JSON.parse(JSON.stringify(p.assumptions)),
      tests: JSON.parse(JSON.stringify(p.tests)),
      decisions: JSON.parse(JSON.stringify(p.decisions)),
      targetText: (byId(p.opportunities, p.target.oppId) || {}).text || '',
    };
    p.cycles.push(snapshot);
    return snapshot;
  };

  // from: 'target' (choose another opportunity) or 'ideas' (same target, new ideas)
  CDH.startNewCycle = (p, from, reason) => {
    CDH.archiveCycle(p, reason || '');
    const keys = from === 'target' ? ['target', 'ideas', 'chosen', 'assumptions', 'tests', 'results'] : ['ideas', 'chosen', 'assumptions', 'tests', 'results'];
    keys.forEach((k) => { delete p.confirmed[k]; delete p.reviews[k]; });
    if (from === 'target') { p.target = { oppId: '', rationale: '', tradeoff: '' }; p.assessments = {}; }
    p.ideas = []; p.chosen = {}; p.storyMaps = {}; p.noneNotes = {}; p.assumptions = []; p.tests = {};
    p.decisions = { perSolution: {}, overall: { choice: '', rationale: '' } };
  };

  // Imported files are untrusted: keep only the known shape.
  CDH.sanitizeImport = (data) => {
    if (!data || typeof data !== 'object' || data.version !== 1) throw new Error('This file is not a Continuous Discovery project (version 1).');
    const base = CDH.newProject(typeof data.name === 'string' ? data.name : undefined);
    const out = Object.assign(base, data);
    ['interviews', 'moments', 'opportunities', 'ideas', 'assumptions', 'cycles'].forEach((k) => { if (!Array.isArray(out[k])) out[k] = []; });
    ['assessments', 'chosen', 'storyMaps', 'noneNotes', 'tests', 'confirmed', 'reviews'].forEach((k) => { if (!out[k] || typeof out[k] !== 'object') out[k] = {}; });
    out.opportunities.forEach((o) => { if (!Array.isArray(o.sources)) o.sources = []; });
    return out;
  };
})(typeof window !== 'undefined' ? window : globalThis);
