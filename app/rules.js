/* The gates. Pure functions: project in, verdict out. No AI, no network.
 *
 * validate(p, key)  -> { blockers: [...], warnings: [...] }
 *   blockers stop you from completing the step (and so from opening the next one).
 *   warnings are advice from the code; they never block.
 * stepStates(p)     -> the state of every step: done / current / locked.
 *
 * A step counts as done only while BOTH are true: you pressed "Complete step", and its blockers
 * are empty. If you later edit an earlier step so that it fails again, every step after it locks.
 */
(function (root) {
  const CDH = (root.CDH = root.CDH || {});
  const R = () => CDH.APP_RULES;

  const len = (s) => (typeof s === 'string' ? s.trim().length : 0);
  const norm = (s) => String(s || '').toLowerCase().replace(/[‘’“”]/g, "'").replace(/\s+/g, ' ').trim();
  CDH.norm = norm;

  // The evidence rule: a quote counts only if it appears verbatim (ignoring case, spacing, curly quotes) in the interview.
  CDH.quoteInStory = (quote, story) => len(quote) >= 8 && norm(story).includes(norm(quote).replace(/^\.\.\.|\.\.\.$/g, '').trim());

  CDH.today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
  const validDate = (s) => /^\d{4}-\d{2}-\d{2}$/.test(s || '') && !Number.isNaN(Date.parse(s));
  const hasDigit = (s) => /\d/.test(s || '');
  const label = (x, fallback) => (len(x) ? `"${x.trim().slice(0, 50)}${x.trim().length > 50 ? '...' : ''}"` : fallback);

  const OUTPUT_WORDS = /\b(launch|build|ship|release|implement|redesign|rebuild|add(ing)? (a|an|the)|new feature|roll ?out)\b/i;
  const SOLUTION_LIKE = /^(add|build|create|implement|provide|offer|introduce|launch|develop|design|give|show|allow|enable)\b|\b(i|we) (want|need|wish) (a|an|the|to have)\b|\b(feature|dashboard|button|app|notification|integration|template|tool)\b/i;
  const EFFORT_WORDS = /\b(effort|easy|easier|hard|harder|quick|quickly|cheap|cheaper|simple to|complex|complicated|expensive|hours|weeks|sprint|resources|capacity)\b/i;

  const leafOpps = (p) => p.opportunities.filter((o) => !p.opportunities.some((c) => c.parentId === o.id));
  CDH.leafOpps = leafOpps;
  CDH.assessedIds = (p) => p.opportunities.filter((o) => {
    const a = p.assessments[o.id] || {};
    return ['sizing', 'market', 'company', 'customer'].every((k) => len(a[k]) >= 15);
  }).map((o) => o.id);
  CDH.chosenIdeas = (p) => p.ideas.filter((i) => p.chosen[i.id]);
  CDH.riskiest = (p) => p.assumptions.filter((a) => a.riskiest && p.chosen[a.ideaId]);

  const words = (s) => new Set(norm(s).split(/[^a-z0-9]+/).filter((w) => w.length > 3));
  const overlap = (a, b) => { const A = words(a), B = words(b); if (!A.size || !B.size) return 0; let n = 0; A.forEach((w) => B.has(w) && n++); return n / Math.min(A.size, B.size); };

  const V = {};

  V.customer = (p) => {
    const b = [], w = [], c = p.customer;
    if (len(c.segment) < 15) b.push('Describe your target customer segment (at least 15 characters).');
    if (len(c.valueProposition) < 30) b.push('Write the value proposition: what you offer them, in their terms (at least 30 characters).');
    if (len(c.reach) < 15) b.push('Say where you will find customers to interview every week (at least 15 characters).');
    if (/\b(everyone|anyone|all users|all people)\b/i.test(c.segment)) w.push('"Everyone" is not a segment. Which specific customers will you interview first?');
    return { blockers: b, warnings: w };
  };

  V.outcome = (p) => {
    const b = [], w = [], o = p.outcome;
    if (len(o.businessOutcome) < 10) b.push('Name the business outcome you are accountable to (at least 10 characters).');
    if (len(o.behavior) < 15) b.push('Describe the customer behavior the product outcome is about (at least 15 characters).');
    if (len(o.metric) < 5) b.push('Say how that behavior is measured.');
    if (len(o.baseline) < 1) b.push('Give the baseline. If you do not know it, write "unknown, I will measure it by <date>".');
    if (len(o.target) < 1) b.push('Give the target value.');
    if (len(o.timeframe) < 2) b.push('Give the timeframe.');
    if (len(o.rationale) < 30) b.push('Explain why moving this behavior should move the business outcome (at least 30 characters).');
    if (OUTPUT_WORDS.test(o.behavior)) w.push('The behavior reads like an output (something you would launch or build). An outcome describes what customers do, not what you ship.');
    if (len(o.baseline) && !hasDigit(o.baseline) && !/unknown/i.test(o.baseline)) w.push('The baseline has no number. Is it measured?');
    if (len(o.target) && !hasDigit(o.target)) w.push('The target has no number.');
    return { blockers: b, warnings: w };
  };

  V.interviews = (p) => {
    const b = [], w = [];
    const today = CDH.today();
    if (p.interviews.length < R().minInterviews) b.push(`Record at least ${R().minInterviews} interviews (you have ${p.interviews.length}). Torres asks for three to four story-based interviews before the first tree.`);
    const stories = new Map();
    p.interviews.forEach((i, n) => {
      const tag = `Interview ${n + 1}`;
      if (len(i.label) < 2) b.push(`${tag}: add an anonymized label for the participant (e.g. "P1, freelance designer").`);
      if (!validDate(i.date)) b.push(`${tag}: add the interview date.`);
      else if (i.date > today) b.push(`${tag}: the date is in the future. Record interviews after they happen.`);
      if (len(i.prompt) < 10) b.push(`${tag}: write the story prompt you used (e.g. "Tell me about the last time you ...").`);
      if (len(i.story) < R().minStoryChars) b.push(`${tag}: the story is too short (${len(i.story)} of ${R().minStoryChars} characters). Record what the customer said happened, in detail.`);
      const key = norm(i.story);
      if (len(i.story) && stories.has(key)) b.push(`${tag} has the same story text as interview ${stories.get(key)}.`);
      else if (len(i.story)) stories.set(key, n + 1);
      if (len(i.prompt) >= 10 && !/\b(tell me about|walk me through|think back|last time|recall|when was the)\b/i.test(i.prompt)) w.push(`${tag}: the prompt does not look like a request for a specific story ("Tell me about the last time ...").`);
      if (len(i.story) >= R().minStoryChars && /\b(would you|do you think|would it be|what if)\b/i.test(i.story) && !/\b(last time|when i|i was|i had|i tried|i went)\b/i.test(i.story)) w.push(`${tag}: the notes look like opinions or hypotheticals, not a story of past behavior.`);
      if (len(i.memorableQuote) && !CDH.quoteInStory(i.memorableQuote, i.story)) w.push(`${tag}: the memorable quote does not appear in the story text.`);
    });
    if (p.interviews.length >= 2 && new Set(p.interviews.map((i) => i.date)).size === 1) w.push('All interviews are on one day. Torres recommends interviewing every week, so you keep learning.');
    return { blockers: b, warnings: w };
  };

  V.opportunities = (p) => {
    const b = [], w = [];
    const ids = new Set(p.opportunities.map((o) => o.id));
    if (p.moments.length < R().minMoments) b.push(`Add at least ${R().minMoments} moments of the customer experience map (you have ${p.moments.length}).`);
    const names = new Set();
    p.moments.forEach((m, n) => {
      if (len(m.name) < 3) b.push(`Moment ${n + 1}: give it a name.`);
      else if (names.has(norm(m.name))) b.push(`Moment ${n + 1} duplicates another moment name.`);
      names.add(norm(m.name));
    });
    if (p.opportunities.length < R().minOpportunities) b.push(`Add at least ${R().minOpportunities} opportunities (you have ${p.opportunities.length}).`);
    const momentIds = new Set(p.moments.map((m) => m.id));
    const citedBy = new Map();
    p.opportunities.forEach((o) => {
      const t = label(o.text, 'an empty opportunity');
      if (len(o.text) < 10) b.push(`Opportunity ${t}: write it in the customer's words (at least 10 characters).`);
      if (!o.parentId && !momentIds.has(o.momentId)) b.push(`Opportunity ${t}: place it under a moment.`);
      if (o.parentId) {
        if (!ids.has(o.parentId)) b.push(`Opportunity ${t}: its parent no longer exists.`);
        let cur = o, hops = 0;
        while (cur && cur.parentId && hops++ < 50) cur = p.opportunities.find((x) => x.id === cur.parentId);
        if (hops >= 50) b.push(`Opportunity ${t}: its parent chain loops.`);
      }
      const isLeaf = !p.opportunities.some((c) => c.parentId === o.id);
      if (isLeaf && !o.sources.length) b.push(`Opportunity ${t}: add at least one exact quote from an interview as evidence.`);
      o.sources.forEach((s) => {
        const iv = CDH.byId(p.interviews, s.interviewId);
        if (!iv) b.push(`Opportunity ${t}: choose which interview the evidence comes from.`);
        else if (!CDH.quoteInStory(s.quote, iv.story)) b.push(`Opportunity ${t}: the quote is not found in the story of "${iv.label}". Paste the customer's words exactly as recorded (at least 8 characters).`);
        else citedBy.set(iv.id, (citedBy.get(iv.id) || 0) + 1);
      });
      if (isLeaf && new Set(o.sources.map((s) => s.interviewId)).size === 1 && o.sources.length) w.push(`Opportunity ${t} rests on one interview. Keep it, but treat it as one voice until you hear it again.`);
      if (SOLUTION_LIKE.test(o.text || '')) w.push(`Opportunity ${t} may be a solution in disguise. Ask: is there more than one way to address it?`);
    });
    if (p.opportunities.length && citedBy.size < Math.min(2, p.interviews.length)) b.push('Your evidence comes from fewer than two interviews. Cite stories from at least two different interviews.');
    p.interviews.forEach((i) => { if (!citedBy.has(i.id)) w.push(`Nothing on the tree cites interview "${i.label}" yet. What did you hear there?`); });
    return { blockers: b, warnings: w };
  };

  V.target = (p) => {
    const b = [], w = [], t = p.target;
    const assessed = CDH.assessedIds(p);
    if (assessed.length < R().minAssessed) b.push(`Assess at least ${R().minAssessed} opportunities on all four factors, each with at least 15 characters (you have ${assessed.length}).`);
    if (!t.oppId) b.push('Choose your target opportunity.');
    else if (!assessed.includes(t.oppId)) b.push('The target opportunity must be one you assessed on all four factors.');
    if (len(t.rationale) < 30) b.push('Explain why this opportunity is the target (at least 30 characters).');
    if (len(t.tradeoff) < 20) b.push('Say what you give up by not choosing the others (at least 20 characters).');
    if (EFFORT_WORDS.test(t.rationale) || EFFORT_WORDS.test(JSON.stringify(p.assessments[t.oppId] || {}))) w.push('Your reasoning mentions effort or difficulty. Torres leaves effort out here: any opportunity can have easy and hard solutions.');
    if (t.oppId && p.opportunities.some((o) => o.parentId === t.oppId)) w.push('The target has child opportunities. Torres suggests choosing a small opportunity; consider one of its children.');
    return { blockers: b, warnings: w };
  };

  V.ideas = (p) => {
    const b = [], w = [];
    if (!p.target.oppId) { b.push('Choose a target opportunity first.'); return { blockers: b, warnings: w }; }
    const filled = p.ideas.filter((i) => len(i.text));
    if (filled.length < R().minIdeas) b.push(`Write at least ${R().minIdeas} solution ideas for the target (you have ${filled.length}).`);
    const seen = new Set();
    p.ideas.forEach((i, n) => {
      if (!len(i.text)) b.push(`Idea ${n + 1} is empty. Fill it in or delete it.`);
      else if (len(i.text) < 10) b.push(`Idea ${n + 1}: describe it in at least 10 characters.`);
      if (seen.has(norm(i.text)) && len(i.text)) b.push(`Idea ${n + 1} duplicates another idea.`);
      seen.add(norm(i.text));
    });
    return { blockers: b, warnings: w };
  };

  V.chosen = (p) => {
    const b = [], w = [];
    const ch = CDH.chosenIdeas(p);
    if (ch.length !== R().chosenSolutions) b.push(`Choose exactly ${R().chosenSolutions} solutions (you chose ${ch.length}).`);
    ch.forEach((i) => { if (len(p.chosen[i.id].why) < 20) b.push(`${label(i.text, 'A chosen idea')}: say why it is worth testing and how it differs from the others (at least 20 characters).`); });
    for (let x = 0; x < ch.length; x++) for (let y = x + 1; y < ch.length; y++) if (overlap(ch[x].text, ch[y].text) > 0.6) w.push(`${label(ch[x].text)} and ${label(ch[y].text)} look alike. Compare and contrast works best when the options differ.`);
    return { blockers: b, warnings: w };
  };

  V.assumptions = (p) => {
    const b = [], w = [];
    const ch = CDH.chosenIdeas(p);
    if (ch.length !== R().chosenSolutions) { b.push('Choose your three solutions first.'); return { blockers: b, warnings: w }; }
    ch.forEach((i) => {
      const name = label(i.text, 'Solution');
      if (len(p.storyMaps[i.id]) < 40) b.push(`${name}: write the story map, the steps a customer goes through using it (at least 40 characters).`);
      CDH.ASSUMPTION_TYPES.forEach((t) => {
        const mine = p.assumptions.filter((a) => a.ideaId === i.id && a.type === t.key && len(a.text));
        if (!mine.length && len(p.noneNotes[`${i.id}:${t.key}`]) < 15) b.push(`${name}: add a ${t.label.toLowerCase()} assumption, or say why there is none (at least 15 characters).`);
      });
      const mineAll = p.assumptions.filter((a) => a.ideaId === i.id);
      mineAll.forEach((a) => {
        const at = label(a.text, 'An empty assumption');
        if (len(a.text) < 10) b.push(`${name}: assumption ${at} needs a statement of at least 10 characters.`);
        if (!CDH.LEVELS.includes(a.importance)) b.push(`${name}: rate how important ${at} is.`);
        if (!CDH.LEVELS.includes(a.evidence)) b.push(`${name}: rate how much evidence you have for ${at}.`);
        else if (a.evidence !== 'low' && len(a.evidenceNote) < 10) b.push(`${name}: say what evidence you have for ${at} (anything above low needs a pointer).`);
        if (a.riskiest && (a.importance === 'low' || a.evidence === 'high')) w.push(`${name}: ${at} is marked riskiest, but it is ${a.importance === 'low' ? 'low importance' : 'well evidenced'}. Is it really a leap of faith?`);
      });
      if (!mineAll.some((a) => a.riskiest)) b.push(`${name}: select at least one riskiest assumption to test.`);
      else if (!mineAll.some((a) => a.importance === 'high' && a.evidence === 'low')) w.push(`${name}: no assumption is both high importance and low evidence. Check your ratings.`);
    });
    return { blockers: b, warnings: w };
  };

  V.tests = (p) => {
    const b = [], w = [];
    const rs = CDH.riskiest(p);
    if (!rs.length) { b.push('Select your riskiest assumptions in the previous step.'); return { blockers: b, warnings: w }; }
    rs.forEach((a) => {
      const t = p.tests[a.id] || {};
      const name = label(a.text, 'An assumption');
      if (!CDH.TEST_METHODS.includes(t.method)) b.push(`${name}: choose a test method.`);
      if (len(t.plan) < 30) b.push(`${name}: describe exactly what you will do (at least 30 characters).`);
      if (len(t.participants) < 10) b.push(`${name}: say with whom or where you will run it (at least 10 characters).`);
      if (len(t.successCriteria) < 15) b.push(`${name}: write the success criteria (at least 15 characters).`);
      else if (!hasDigit(t.successCriteria)) w.push(`${name}: the success criteria contain no number. Could someone else tell whether it passed?`);
      if (!t.writtenBefore) b.push(`${name}: confirm you wrote the success criteria before running the test.`);
    });
    return { blockers: b, warnings: w };
  };

  V.results = (p) => {
    const b = [], w = [];
    const rs = CDH.riskiest(p);
    const today = CDH.today();
    if (!rs.length) { b.push('Select your riskiest assumptions and design tests first.'); return { blockers: b, warnings: w }; }
    rs.forEach((a) => {
      const t = p.tests[a.id] || {};
      const name = label(a.text, 'An assumption');
      if (len(t.resultText) < 30) b.push(`${name}: record what you observed (at least 30 characters). Run the test first.`);
      if (!validDate(t.ranOn)) b.push(`${name}: add the date you ran the test.`);
      else if (t.ranOn > today) b.push(`${name}: the test date is in the future.`);
      if (!['supported', 'refuted', 'inconclusive'].includes(t.verdict)) b.push(`${name}: mark the assumption supported, refuted or inconclusive.`);
    });
    const ch = CDH.chosenIdeas(p);
    ch.forEach((i) => {
      const d = p.decisions.perSolution[i.id] || {};
      const name = label(i.text, 'Solution');
      if (!['refine', 'test_more', 'discard'].includes(d.decision)) b.push(`${name}: decide to refine, test more, or discard.`);
      if (len(d.rationale) < 20) b.push(`${name}: explain the decision (at least 20 characters).`);
      if (d.decision === 'refine' && p.assumptions.some((a) => a.ideaId === i.id && a.riskiest && (p.tests[a.id] || {}).verdict === 'refuted')) w.push(`${name}: you chose to refine it although a tested assumption was refuted. Say how you resolved that.`);
    });
    const o = p.decisions.overall;
    if (!['refine', 'new_ideas', 'new_target'].includes(o.choice)) b.push('Choose the next move for the tree.');
    if (len(o.rationale) < 30) b.push('Explain the next move (at least 30 characters).');
    if (o.choice === 'refine' && !ch.some((i) => (p.decisions.perSolution[i.id] || {}).decision === 'refine')) b.push('You chose to refine a solution for delivery, but no solution is marked "refine".');
    return { blockers: b, warnings: w };
  };

  CDH.validate = (p, key) => (V[key] ? V[key](p) : { blockers: [], warnings: [] });

  CDH.stepStates = (p) => {
    let open = true;
    return CDH.STEPS.map((s) => {
      const v = CDH.validate(p, s.key);
      const done = !!p.confirmed[s.key] && v.blockers.length === 0;
      let state;
      if (!open) state = 'locked';
      else if (done) state = 'done';
      else { state = 'current'; open = false; }
      return { key: s.key, n: s.n, state, blockers: v.blockers, warnings: v.warnings };
    });
  };

  CDH.currentStep = (p) => { const st = CDH.stepStates(p).find((s) => s.state === 'current'); return st ? st.key : null; };

  // Marks a step complete. Only the current step can be completed, and only with no blockers.
  CDH.completeStep = (p, key) => {
    const st = CDH.stepStates(p).find((s) => s.key === key);
    if (!st) return 'Unknown step.';
    if (st.state === 'locked') return 'Finish the earlier steps first.';
    if (st.blockers.length) return `Not yet: ${st.blockers.length} thing${st.blockers.length > 1 ? 's' : ''} left on this step.`;
    p.confirmed[key] = true;
    return '';
  };
})(typeof window !== 'undefined' ? window : globalThis);
