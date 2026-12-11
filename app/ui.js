/* The interface. Everything the user types goes into the DOM only through textContent / value,
 * never innerHTML, so imported files cannot inject markup. */
(function () {
  const CDH = window.CDH;
  const STORE = 'cdh.project.v1', SETTINGS = 'cdh.settings.v1', KEYSTORE = 'cdh.apikey';
  const MODELS = ['claude-sonnet-5-5', 'claude-opus-5-5', 'claude-haiku-5-5'];

  let P = load();
  let view = CDH.currentStep(P) || 'customer';
  const ui = { busy: false, error: '', flash: '' };

  /* ---------- storage ---------- */
  function load() {
    try { const raw = localStorage.getItem(STORE); if (raw) return CDH.sanitizeImport(JSON.parse(raw)); } catch (e) { /* fall through */ }
    return CDH.newProject();
  }
  const save = () => { try { localStorage.setItem(STORE, JSON.stringify(P)); } catch (e) { ui.error = 'Could not save in this browser. Export your project as a file.'; } };
  const settings = () => { try { return Object.assign({ model: MODELS[0], remember: false }, JSON.parse(localStorage.getItem(SETTINGS) || '{}')); } catch (e) { return { model: MODELS[0], remember: false }; } };
  const apiKey = () => sessionStorage.getItem(KEYSTORE) || localStorage.getItem(KEYSTORE) || '';

  /* ---------- tiny DOM helper ---------- */
  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    Object.entries(attrs || {}).forEach(([k, v]) => {
      if (v === undefined || v === null || v === false) return;
      if (k === 'class') el.className = v;
      else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
      else if (k === 'value') el.value = v;
      else if (k === 'checked') el.checked = !!v;
      else el.setAttribute(k, v === true ? '' : v);
    });
    kids.flat().forEach((c) => { if (c === null || c === undefined || c === false) return; el.append(c.nodeType ? c : document.createTextNode(String(c))); });
    return el;
  }
  const $ = (id) => document.getElementById(id);
  const clear = (el) => { while (el.firstChild) el.removeChild(el.firstChild); return el; };

  /* ---------- state changes ---------- */
  function touch() { save(); refreshSide(); }
  function rerender() { save(); renderAll(); }
  function go(key) {
    const st = CDH.stepStates(P).find((s) => s.key === key);
    if (!st || st.state === 'locked') return;
    view = key; ui.error = ''; renderAll(); window.scrollTo({ top: 0 });
  }

  /* ---------- form field helpers ---------- */
  function field(labelText, get, set, o = {}) {
    const id = CDH.uid('f');
    const common = { id, value: get(), placeholder: o.placeholder || '', oninput: (e) => { set(e.target.value); if (o.live) o.live(e.target.value); touch(); } };
    let input;
    if (o.type === 'textarea') input = h('textarea', Object.assign({ rows: o.rows || 3 }, common));
    else if (o.type === 'select') {
      input = h('select', { id, onchange: (e) => { set(e.target.value); if (o.rerender) rerender(); else touch(); } },
        h('option', { value: '' }, o.empty || 'Choose...'), (o.options || []).map((x) => h('option', { value: x.value ?? x, selected: (x.value ?? x) === get() }, x.label ?? x)));
    } else input = h('input', Object.assign({ type: o.type || 'text' }, common, o.type === 'date' ? { max: CDH.today() } : {}));
    return h('div', { class: 'field' }, h('label', { for: id }, labelText), o.hint ? h('div', { class: 'hint' }, o.hint) : null, input, o.after || null);
  }
  const btn = (text, onclick, cls, extra) => h('button', Object.assign({ type: 'button', class: cls || '', onclick }, extra || {}), text);
  const confirmDelete = (msg) => window.confirm(msg);
  const oppLabel = (o) => (o.text || '').trim() || '(empty opportunity)';

  /* ---------- layout pieces ---------- */
  function renderHeader() {
    const header = clear($('header'));
    header.append(
      h('div', { class: 'brand' }, h('strong', {}, 'Continuous Discovery'), h('span', { class: 'sub' }, ' guided, after Teresa Torres')),
      h('input', { class: 'projname', value: P.name, 'aria-label': 'Project name', oninput: (e) => { P.name = e.target.value; save(); } }),
      h('div', { class: 'actions' },
        btn('Export tree (.md)', () => download(`${slug()}-tree.md`, CDH.treeToMarkdown(P), 'text/markdown'), 'ghost'),
        btn('Export project (.json)', () => download(`${slug()}.json`, JSON.stringify(P, null, 2), 'application/json'), 'ghost'),
        btn('Import', () => $('importfile').click(), 'ghost'),
        btn('New project', newProject, 'ghost'),
        btn('Settings', () => openSettings(), 'ghost')));
  }
  const slug = () => (P.name || 'project').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'project';
  function download(name, text, type) {
    const a = h('a', { href: URL.createObjectURL(new Blob([text], { type })), download: name });
    document.body.append(a); a.click(); a.remove();
  }
  function newProject() {
    if (!confirmDelete('Start a new, empty project? The current one stays in this browser only until you do this, so export it first if you want to keep it.')) return;
    P = CDH.newProject(); view = 'customer'; rerender();
  }

  function renderStepper() {
    const nav = clear($('stepper'));
    const states = CDH.stepStates(P);
    nav.append(h('div', { class: 'navtitle' }, 'Steps'));
    CDH.STEPS.forEach((s, i) => {
      const st = states[i];
      const icon = st.state === 'done' ? '✓' : st.state === 'locked' ? '🔒' : '●';
      nav.append(h('button', {
        type: 'button', class: `step ${st.state}${view === s.key ? ' viewing' : ''}`, disabled: st.state === 'locked', onclick: () => go(s.key),
        title: st.state === 'locked' ? 'Locked until the earlier steps are complete' : s.title,
      }, h('span', { class: 'icon' }, icon), h('span', { class: 'n' }, String(s.n)), h('span', { class: 'lbl' }, s.short)));
    });
    const done = states.filter((s) => s.state === 'done').length;
    nav.append(h('div', { class: 'progress' }, h('div', { class: 'bar' }, h('div', { style: `width:${done * 10}%` })), h('small', {}, `${done} of 10 complete`)));
    nav.append(btn('Review the whole tree', () => { view = 'tree'; renderAll(); }, 'ghost small'));
  }

  function renderBanner() {
    const el = clear($('banner'));
    const states = CDH.stepStates(P);
    const cur = states.find((s) => s.state === 'current');
    if (!cur) {
      el.className = 'banner done';
      el.append(h('strong', {}, 'All ten steps are complete.'), ' Your tree is up to date. Torres\' habit: keep interviewing every week and revisit the opportunity space every three to four interviews. Start the next round from the last step.');
      return;
    }
    const step = CDH.STEPS[cur.n - 1];
    el.className = 'banner';
    el.append(
      h('div', {}, h('span', { class: 'chip' }, 'Next step'), ' ', h('strong', {}, `${step.n}. ${step.title}`),
        cur.blockers.length ? h('span', { class: 'left' }, ` · ${cur.blockers.length} thing${cur.blockers.length > 1 ? 's' : ''} left`) : h('span', { class: 'left ok' }, ' · ready to complete')),
      view !== cur.key ? btn(`Go to step ${step.n}`, () => go(cur.key), 'primary small') : null);
  }

  /* ---------- the tree panel ---------- */
  const TYPE_LABEL = { outcome: 'Outcome', moment: 'Moment', opportunity: 'Opportunity', solution: 'Solution', assumption: 'Assumption', test: 'Test', ideas: 'Ideas' };
  const TYPE_STEP = { outcome: 'outcome', moment: 'opportunities', opportunity: 'opportunities', solution: 'chosen', assumption: 'assumptions', test: 'tests', ideas: 'ideas' };

  function nodeEl(n) {
    const cls = ['node', n.type, n.draft ? 'draft' : '', n.target ? 'isTarget' : '', n.verdict ? `v-${n.verdict}` : '', n.empty ? 'empty' : ''].join(' ');
    return h('div', { class: cls, onclick: (e) => { e.stopPropagation(); go(TYPE_STEP[n.type]); } },
      h('div', { class: 'ntype' }, (n.target ? 'Target opportunity' : TYPE_LABEL[n.type]), n.draft ? h('em', {}, ' · draft') : null),
      h('div', { class: 'ntext' }, n.empty ? 'Not set yet (step 2)' : n.text),
      n.sub ? h('div', { class: 'nsub' }, n.sub) : null);
  }
  function outline(n) {
    const li = h('li', {}, nodeEl(n));
    if (n.children.length) li.append(h('ul', {}, n.children.map(outline)));
    return li;
  }

  function renderTree() {
    const el = clear($('tree'));
    const levels = CDH.levels(P);
    el.append(
      h('div', { class: 'treehead' }, h('strong', {}, 'Your Opportunity Solution Tree'), btn('Open full tree', openFull, 'ghost small')),
      h('div', { class: 'levels' }, levels.map((l) => h('span', { class: `level ${l.state}`, title: `Step ${l.step}` }, l.name))),
      h('ul', { class: 'outline' }, outline(CDH.buildTree(P))));
    if (P.ideas.length && !CDH.chosenIdeas(P).length && CDH.byId(P.opportunities, P.target.oppId)) { /* summarised inside the tree */ }
    if (P.cycles.length) el.append(h('details', { class: 'cycles' }, h('summary', {}, `Earlier rounds (${P.cycles.length})`),
      P.cycles.map((c) => h('p', {}, `${c.closedAt.slice(0, 10)}: target "${c.targetText}". ${c.reason || ''}`))));
    el.append(h('p', { class: 'legend' }, 'Dashed = draft, its step is not complete yet. Click a card to go to its step.'));
  }
  function openFull() {
    const d = $('fulltree'); const body = clear($('fullbody'));
    body.append(h('div', { class: 'org' }, h('ul', {}, outline(CDH.buildTree(P)))));
    d.showModal();
  }

  /* ---------- checklist, coach, completion (shared by every step) ---------- */
  function renderChecklist() {
    const box = $('checklist'); if (!box) return;
    clear(box);
    const st = CDH.stepStates(P).find((s) => s.key === view); if (!st) return;
    if (st.blockers.length) box.append(h('div', { class: 'todo' }, h('strong', {}, 'To complete this step'), h('ul', {}, st.blockers.map((b) => h('li', {}, b)))));
    else box.append(h('div', { class: 'todo ok' }, h('strong', {}, 'Everything this step needs is in place.')));
    if (st.warnings.length) box.append(h('div', { class: 'heads' }, h('strong', {}, 'Heads-up (advice, does not block)'), h('ul', {}, st.warnings.map((w) => h('li', {}, w)))));
    const bar = $('completebar'); clear(bar);
    const step = CDH.STEPS.find((s) => s.key === view);
    const idx = CDH.STEPS.indexOf(step);
    if (st.state === 'done') {
      bar.append(h('span', { class: 'donebadge' }, '✓ Step complete'));
      if (idx < CDH.STEPS.length - 1) bar.append(btn(`Next: ${CDH.STEPS[idx + 1].short} →`, () => go(CDH.STEPS[idx + 1].key), 'primary'));
    } else {
      bar.append(btn(`Complete step ${step.n}`, () => {
        const err = CDH.completeStep(P, view);
        if (err) { ui.error = err; return renderChecklist(); }
        ui.flash = `Step ${step.n} complete.`; save();
        const nxt = CDH.STEPS[idx + 1]; if (nxt) view = nxt.key; renderAll(); window.scrollTo({ top: 0 });
      }, 'primary', st.blockers.length ? { disabled: true } : {}));
      if (st.blockers.length) bar.append(h('span', { class: 'hint' }, 'The next step stays locked until this one is complete.'));
    }
  }

  function refreshSide() { renderStepper(); renderBanner(); renderTree(); renderChecklist(); renderReviewStale(); guardLocked(); }
  function guardLocked() {
    if (view === 'tree') return;
    const st = CDH.stepStates(P).find((s) => s.key === view);
    if (st && st.state === 'locked') { view = CDH.currentStep(P); renderAll(); }
  }

  function coachPanel(key) {
    const wrap = h('div', { class: 'coach', id: 'coach' });
    const review = P.reviews[key];
    const run = async () => {
      if (!apiKey()) { openSettings('Add your Anthropic API key to use the coach.'); return; }
      ui.busy = true; ui.error = ''; renderCoach();
      try {
        P.reviews[key] = await CDH.runCoach(P, key, { apiKey: apiKey(), model: settings().model }); save();
      } catch (e) { ui.error = e.message; }
      ui.busy = false; renderCoach();
    };
    const renderCoach = () => {
      clear(wrap);
      wrap.append(h('div', { class: 'coachhead' }, h('strong', {}, CDH.COACHES[key]),
        h('span', { class: 'hint' }, ' reviews your work against Torres\' method. It cannot write, select or complete anything for you.')));
      wrap.append(btn(ui.busy ? 'Reviewing...' : (P.reviews[key] ? 'Review again' : `Ask the ${CDH.COACHES[key]}`), run, 'secondary', ui.busy ? { disabled: true } : {}));
      wrap.append(h('span', { class: 'hint' }, ' Sends this step\'s text to Anthropic using your own API key.'));
      if (ui.error && view === key) wrap.append(h('div', { class: 'error' }, ui.error));
      const r = P.reviews[key];
      if (r) wrap.append(reviewEl(r, key));
    };
    renderCoach();
    return wrap;
  }
  function reviewEl(r, key) {
    const stale = r.forContent !== JSON.stringify(CDH.sliceFor(P, key));
    const box = h('div', { class: 'review', id: `review-${key}` },
      h('div', { class: `verdict ${r.verdict}` }, r.verdict === 'ready' ? 'Coach: looks ready' : 'Coach: needs work'),
      h('p', { class: 'headline' }, r.headline),
      h('div', { class: 'stale' }, stale ? 'You changed this step after the review. Ask again to refresh it.' : ''),
      (r.findings || []).map((f) => h('div', { class: `finding ${f.severity}` },
        h('div', { class: 'fhead' }, h('span', { class: 'sev' }, { must_fix: 'Must fix', improve: 'Improve', strength: 'Strength' }[f.severity] || f.severity), ' ', h('span', { class: 'where' }, f.where), f.principle ? h('span', { class: 'principle' }, ` · ${f.principle}`) : null),
        f.quote ? h('blockquote', { class: f.verified === false ? 'unverified' : '' }, `"${f.quote}"`, f.verified === false ? h('small', {}, ' (the coach quoted words that are not in your text; treat this finding with care)') : null) : null,
        h('p', {}, f.issue), f.suggestion ? h('p', { class: 'suggest' }, h('strong', {}, 'Consider: '), f.suggestion) : null)),
      (r.questions || []).length ? h('div', { class: 'questions' }, h('strong', {}, 'Ask yourself'), h('ul', {}, r.questions.map((q) => h('li', {}, q)))) : null,
      h('small', { class: 'meta' }, `${r.coach} · ${r.model} · ${new Date(r.at).toLocaleString()}. Advice only: you decide.`));
    return box;
  }
  function renderReviewStale() {
    const key = view; if (!P.reviews[key]) return;
    const box = document.getElementById(`review-${key}`); if (!box) return;
    const stale = P.reviews[key].forContent !== JSON.stringify(CDH.sliceFor(P, key));
    const el = box.querySelector('.stale'); if (el) el.textContent = stale ? 'You changed this step after the review. Ask again to refresh it.' : '';
  }

  function guidance(step) {
    return h('div', { class: 'guide' },
      h('div', { class: 'kind' }, step.kind),
      h('h2', {}, `${step.n}. ${step.title}`),
      h('p', { class: 'torres' }, h('strong', {}, 'The method: '), step.torres),
      h('details', {}, h('summary', {}, 'What to do and what goes wrong'),
        h('strong', {}, 'Do'), h('ul', {}, step.do.map((x) => h('li', {}, x))),
        h('strong', {}, 'Common mistakes'), h('ul', {}, step.mistakes.map((x) => h('li', {}, x)))));
  }

  /* ---------- step views ---------- */
  const VIEWS = {};

  VIEWS.customer = () => h('div', {},
    field('Who is your target customer segment?', () => P.customer.segment, (v) => (P.customer.segment = v), { type: 'textarea', hint: 'Specific enough that you could find five of them this week.' }),
    field('What value do you plan to offer them?', () => P.customer.valueProposition, (v) => (P.customer.valueProposition = v), { type: 'textarea', hint: 'In their terms, not a feature list.' }),
    field('Where will you find customers to interview every week?', () => P.customer.reach, (v) => (P.customer.reach = v), { type: 'textarea' }));

  VIEWS.outcome = () => {
    const o = P.outcome; const set = (k) => (v) => (o[k] = v);
    return h('div', {},
      field('Business outcome you are accountable to', () => o.businessOutcome, set('businessOutcome'), { hint: 'Financial health of the business, e.g. a revenue, churn or margin goal.' }),
      h('fieldset', {}, h('legend', {}, 'Product outcome: the customer behavior your team can influence'),
        field('Which customer behavior?', () => o.behavior, set('behavior'), { type: 'textarea', rows: 2, hint: 'What customers do (or feel), not what you ship.' }),
        h('div', { class: 'row' },
          field('Measured by', () => o.metric, set('metric')),
          field('Baseline today', () => o.baseline, set('baseline'), { hint: 'Or "unknown, I will measure it by <date>".' }),
          field('Target', () => o.target, set('target')),
          field('By when', () => o.timeframe, set('timeframe')))),
      field('Why should moving this behavior move the business outcome?', () => o.rationale, set('rationale'), { type: 'textarea', hint: 'Name any gaps in that chain.' }));
  };

  VIEWS.interviews = () => {
    const wrap = h('div', {});
    P.interviews.forEach((i, n) => {
      wrap.append(h('div', { class: 'card' },
        h('div', { class: 'cardhead' }, h('strong', {}, `Interview ${n + 1}`), btn('Delete', () => {
          if (!confirmDelete('Delete this interview?')) return;
          const err = CDH.remove(P, 'interview', i.id); if (err) { ui.error = err; return rerender(); } rerender();
        }, 'danger small')),
        h('div', { class: 'row' },
          field('Participant (anonymized)', () => i.label, (v) => (i.label = v), { placeholder: 'P1, freelance designer' }),
          field('Date of interview', () => i.date, (v) => (i.date = v), { type: 'date' })),
        field('Quick facts (optional)', () => i.facts, (v) => (i.facts = v), { hint: 'Context that helps you remember them: role, tenure, tools. No names or contact details.' }),
        field('Story prompt you used', () => i.prompt, (v) => (i.prompt = v), { placeholder: 'Tell me about the last time you ...' }),
        field('The story: what the customer said happened', () => i.story, (v) => (i.story = v), {
          type: 'textarea', rows: 9, hint: `Your notes or transcript, in their words where you can. At least ${CDH.APP_RULES.minStoryChars} characters.`,
          after: h('div', { class: 'count' }, `${(i.story || '').trim().length} characters`),
          live: (v) => { const c = wrap.querySelectorAll('.count')[n]; if (c) c.textContent = `${v.trim().length} characters`; },
        }),
        field('Memorable quote (optional)', () => i.memorableQuote, (v) => (i.memorableQuote = v), { hint: 'Must appear in the story text above.' })));
    });
    wrap.append(btn('+ Add an interview', () => { CDH.addInterview(P); rerender(); }, 'secondary'));
    wrap.append(h('p', { class: 'hint' }, 'This app cannot verify that an interview happened. It makes invention harder: stories need length and a date, and every opportunity later must quote them exactly.'));
    return wrap;
  };

  function sourceRow(o, s) {
    const badge = h('span', { class: 'badge' });
    const update = () => {
      const iv = CDH.byId(P.interviews, s.interviewId);
      badge.className = 'badge'; badge.textContent = '';
      if (!s.quote.trim()) return;
      if (!iv) { badge.textContent = 'choose an interview'; badge.classList.add('bad'); return; }
      const ok = CDH.quoteInStory(s.quote, iv.story);
      badge.textContent = ok ? '✓ found in the interview' : '✗ not found in the interview'; badge.classList.add(ok ? 'good' : 'bad');
    };
    const row = h('div', { class: 'source' },
      field('Interview', () => s.interviewId, (v) => { s.interviewId = v; update(); },
        { type: 'select', options: P.interviews.map((i, n) => ({ value: i.id, label: `${n + 1}. ${i.label || '(unlabeled)'}` })), empty: 'Which interview?' }),
      field('Exact quote from that interview', () => s.quote, (v) => { s.quote = v; update(); }, { type: 'textarea', rows: 2, after: badge }),
      btn('Remove evidence', () => { o.sources = o.sources.filter((x) => x !== s); rerender(); }, 'danger small'));
    update();
    return row;
  }

  function oppCard(o, depth) {
    const kids = P.opportunities.filter((c) => c.parentId === o.id);
    return h('div', { class: 'opp', style: `margin-left:${depth ? 18 : 0}px` },
      h('div', { class: 'card' },
        field(depth ? 'Child opportunity' : 'Opportunity', () => o.text, (v) => (o.text = v), { type: 'textarea', rows: 2, placeholder: 'In the customer\'s words, e.g. "I can\'t tell which ... "' }),
        o.sources.map((s) => sourceRow(o, s)),
        h('div', { class: 'btnrow' },
          btn('+ Evidence quote', () => { CDH.addSource(o, ''); rerender(); }, 'secondary small'),
          btn('+ Child opportunity', () => { CDH.addOpportunity(P, o.id); rerender(); }, 'secondary small'),
          btn('Delete', () => {
            if (!confirmDelete('Delete this opportunity?')) return;
            const err = CDH.remove(P, 'opportunity', o.id); if (err) ui.error = err; rerender();
          }, 'danger small'))),
      kids.map((k) => oppCard(k, depth + 1)));
  }

  VIEWS.opportunities = () => {
    const wrap = h('div', {});
    if (!P.interviews.length) wrap.append(h('p', { class: 'error' }, 'Record interviews first (step 3).'));
    wrap.append(h('h3', {}, 'Experience map: the moments across your stories, in order'));
    P.moments.forEach((m, n) => wrap.append(h('div', { class: 'momentrow' },
      h('span', { class: 'n' }, String(n + 1)),
      h('input', { value: m.name, placeholder: 'e.g. Deciding where to start', oninput: (e) => { m.name = e.target.value; touch(); } }),
      btn('↑', () => { if (n > 0) { [P.moments[n - 1], P.moments[n]] = [P.moments[n], P.moments[n - 1]]; rerender(); } }, 'ghost small'),
      btn('↓', () => { if (n < P.moments.length - 1) { [P.moments[n + 1], P.moments[n]] = [P.moments[n], P.moments[n + 1]]; rerender(); } }, 'ghost small'),
      btn('Delete', () => { const err = CDH.remove(P, 'moment', m.id); if (err) ui.error = err; rerender(); }, 'danger small'))));
    wrap.append(btn('+ Add a moment', () => { CDH.addMoment(P); rerender(); }, 'secondary'));
    wrap.append(h('h3', {}, 'Opportunities under each moment'));
    P.moments.forEach((m) => {
      wrap.append(h('div', { class: 'momentblock' }, h('h4', {}, m.name.trim() || '(unnamed moment)'),
        P.opportunities.filter((o) => !o.parentId && o.momentId === m.id).map((o) => oppCard(o, 0)),
        btn('+ Opportunity in this moment', () => { CDH.addOpportunity(P, '', m.id); rerender(); }, 'secondary small')));
    });
    const loose = P.opportunities.filter((o) => !o.parentId && !P.moments.some((m) => m.id === o.momentId));
    if (loose.length) wrap.append(h('div', { class: 'momentblock' }, h('h4', {}, 'Not under a moment yet'), loose.map((o) => h('div', {},
      oppCard(o, 0), field('Move to moment', () => o.momentId, (v) => (o.momentId = v), { type: 'select', rerender: true, options: P.moments.map((m) => ({ value: m.id, label: m.name || '(unnamed)' })) })))));
    return wrap;
  };

  VIEWS.target = () => {
    const wrap = h('div', {});
    const assessed = CDH.assessedIds(P);
    wrap.append(h('p', { class: 'hint' }, 'Assess at least two opportunities on all four factors. Leave effort out. Then pick one.'));
    P.opportunities.filter((o) => (o.text || '').trim()).forEach((o) => {
      const a = (P.assessments[o.id] = P.assessments[o.id] || { sizing: '', market: '', company: '', customer: '' });
      const f = (k, lbl, hint) => field(lbl, () => a[k], (v) => (a[k] = v), { type: 'textarea', rows: 2, hint });
      wrap.append(h('details', { class: 'card assess', open: assessed.includes(o.id) || P.target.oppId === o.id || undefined },
        h('summary', {}, oppLabel(o), assessed.includes(o.id) ? h('span', { class: 'badge good' }, ' assessed') : null, P.target.oppId === o.id ? h('span', { class: 'badge good' }, ' target') : null),
        f('sizing', 'Opportunity sizing', 'How many customers are affected, and how often?'),
        f('market', 'Market factors', 'How would addressing it affect your position in the market?'),
        f('company', 'Company factors', 'How does it support your mission, vision and strategic objectives?'),
        f('customer', 'Customer factors', 'How important is it to customers, and how satisfied are they with what they use today?')));
    });
    const t = P.target;
    wrap.append(field('Your target opportunity', () => t.oppId, (v) => {
      if (t.oppId && v !== t.oppId && (P.ideas.length || Object.keys(P.chosen).length) && !confirmDelete('Changing the target archives your ideas, chosen solutions, assumptions and tests as an earlier round. Continue?')) return;
      if (t.oppId && v !== t.oppId && (P.ideas.length || Object.keys(P.chosen).length)) { CDH.startNewCycle(P, 'target', 'Target changed by the user.'); }
      t.oppId = v;
    }, { type: 'select', rerender: true, options: assessed.map((id) => ({ value: id, label: oppLabel(CDH.byId(P.opportunities, id)) })), empty: assessed.length ? 'Choose the target...' : 'Assess two opportunities first' }));
    wrap.append(field('Why this one, compared with the others?', () => t.rationale, (v) => (t.rationale = v), { type: 'textarea' }));
    wrap.append(field('What do you give up by not choosing the others?', () => t.tradeoff, (v) => (t.tradeoff = v), { type: 'textarea', rows: 2 }));
    return wrap;
  };

  VIEWS.ideas = () => {
    const wrap = h('div', {});
    const to = CDH.byId(P.opportunities, P.target.oppId);
    wrap.append(h('div', { class: 'targetbox' }, h('strong', {}, 'Target opportunity: '), to ? oppLabel(to) : 'none yet (step 5)'));
    P.ideas.forEach((i, n) => wrap.append(h('div', { class: 'card' },
      h('div', { class: 'cardhead' }, h('strong', {}, `Idea ${n + 1}`), btn('Delete', () => { const err = CDH.remove(P, 'idea', i.id); if (err) ui.error = err; rerender(); }, 'danger small')),
      field('Solution idea', () => i.text, (v) => (i.text = v), { type: 'textarea', rows: 2 }),
      field('How does it address the target opportunity? (optional)', () => i.how, (v) => (i.how = v), { type: 'textarea', rows: 2 }))));
    wrap.append(btn('+ Add an idea', () => { CDH.addIdea(P); rerender(); }, 'secondary'));
    wrap.append(h('p', { class: 'hint' }, `At least ${CDH.APP_RULES.minIdeas} ideas (app rule) so choosing three is a real choice. Include one that is not a software feature.`));
    return wrap;
  };

  VIEWS.chosen = () => {
    const wrap = h('div', {});
    const n = CDH.chosenIdeas(P).length;
    wrap.append(h('p', { class: 'hint' }, `Choose exactly ${CDH.APP_RULES.chosenSolutions}. Chosen so far: ${n}.`));
    P.ideas.filter((i) => (i.text || '').trim()).forEach((i) => {
      const on = !!P.chosen[i.id];
      wrap.append(h('div', { class: `card${on ? ' picked' : ''}` },
        h('label', { class: 'check' }, h('input', {
          type: 'checkbox', checked: on, onchange: (e) => {
            if (!e.target.checked && P.assumptions.some((a) => a.ideaId === i.id) && !confirmDelete('Unselecting removes this solution\'s assumptions and tests. Continue?')) { e.target.checked = true; return; }
            if (e.target.checked && CDH.chosenIdeas(P).length >= CDH.APP_RULES.chosenSolutions) { e.target.checked = false; ui.error = 'You already chose three. Unselect one first.'; return rerender(); }
            const err = CDH.setChosen(P, i.id, e.target.checked); if (err) ui.error = err; rerender();
          },
        }), ` ${i.text.trim()}`),
        on ? field('Why is it worth testing, and how does it differ from the other two?', () => P.chosen[i.id].why, (v) => (P.chosen[i.id].why = v), { type: 'textarea', rows: 2 }) : null));
    });
    return wrap;
  };

  const RISK = (a) => (a.importance === 'high' && a.evidence === 'low' ? 'leap of faith' : a.importance === 'high' ? 'important' : '');

  VIEWS.assumptions = () => {
    const wrap = h('div', {});
    const ch = CDH.chosenIdeas(P);
    if (!ch.length) return h('p', { class: 'error' }, 'Choose your three solutions first (step 7).');
    ch.forEach((i) => {
      const sec = h('section', { class: 'solution' }, h('h3', {}, i.text.trim()),
        field('Story map: the steps a customer takes using this solution', () => P.storyMaps[i.id] || '', (v) => (P.storyMaps[i.id] = v), { type: 'textarea', rows: 4, hint: 'Step by step, from the moment they hear about it to the value they get. Assumptions hide in every step.' }));
      CDH.ASSUMPTION_TYPES.forEach((t) => {
        const list = P.assumptions.filter((a) => a.ideaId === i.id && a.type === t.key);
        const blk = h('div', { class: 'typeblock' }, h('h4', {}, `${t.label} `, h('small', {}, t.ask)));
        list.forEach((a) => blk.append(h('div', { class: 'card asm' },
          field('Assumption', () => a.text, (v) => (a.text = v), { type: 'textarea', rows: 2, placeholder: 'A belief that must be true, e.g. "Customers will ..."' }),
          h('div', { class: 'row' },
            field('Importance to the solution', () => a.importance, (v) => (a.importance = v), { type: 'select', options: CDH.LEVELS, rerender: true }),
            field('Evidence you already have', () => a.evidence, (v) => (a.evidence = v), { type: 'select', options: CDH.LEVELS, rerender: true })),
          a.evidence && a.evidence !== 'low' ? field('What is that evidence?', () => a.evidenceNote, (v) => (a.evidenceNote = v), { hint: 'Point to an interview, data or prior test.' }) : null,
          h('div', { class: 'btnrow' },
            h('label', { class: 'check' }, h('input', { type: 'checkbox', checked: a.riskiest, onchange: (e) => { a.riskiest = e.target.checked; rerender(); } }), ' Riskiest: test this first'),
            RISK(a) ? h('span', { class: `badge ${RISK(a) === 'leap of faith' ? 'bad' : ''}` }, RISK(a)) : null,
            btn('Delete', () => { if (!confirmDelete('Delete this assumption?')) return; const err = CDH.remove(P, 'assumption', a.id); if (err) ui.error = err; rerender(); }, 'danger small')))));
        blk.append(btn(`+ ${t.label} assumption`, () => { CDH.addAssumption(P, i.id, t.key); rerender(); }, 'secondary small'));
        if (!list.some((a) => (a.text || '').trim())) blk.append(field(`If there is no ${t.label.toLowerCase()} assumption, why not?`, () => P.noneNotes[`${i.id}:${t.key}`] || '', (v) => (P.noneNotes[`${i.id}:${t.key}`] = v), { hint: 'Be honest: most solutions have at least one.' }));
        sec.append(blk);
      });
      wrap.append(sec);
    });
    return wrap;
  };

  VIEWS.tests = () => {
    const wrap = h('div', {});
    const rs = CDH.riskiest(P);
    if (!rs.length) return h('p', { class: 'error' }, 'Mark your riskiest assumptions first (step 8).');
    rs.forEach((a) => {
      const t = (P.tests[a.id] = P.tests[a.id] || { method: '', plan: '', participants: '', successCriteria: '', writtenBefore: false, resultText: '', ranOn: '', verdict: '' });
      const sol = CDH.byId(P.ideas, a.ideaId);
      wrap.append(h('div', { class: 'card' },
        h('div', { class: 'ctx' }, `Solution: ${sol ? sol.text.trim() : ''}`),
        h('strong', {}, `Assumption (${a.type}): ${a.text.trim()}`),
        field('Test method', () => t.method, (v) => (t.method = v), { type: 'select', options: CDH.TEST_METHODS }),
        field('Exactly what will you do?', () => t.plan, (v) => (t.plan = v), { type: 'textarea', rows: 3 }),
        field('With whom, or where?', () => t.participants, (v) => (t.participants = v)),
        field('Success criteria', () => t.successCriteria, (v) => (t.successCriteria = v), { type: 'textarea', rows: 2, hint: 'What result would make you keep the assumption? What would make you drop it? Use numbers or clear observable behavior.' }),
        h('label', { class: 'check' }, h('input', { type: 'checkbox', checked: t.writtenBefore, onchange: (e) => { t.writtenBefore = e.target.checked; touch(); } }), ' I wrote these criteria before running the test')));
    });
    return wrap;
  };

  VIEWS.results = () => {
    const wrap = h('div', {});
    const rs = CDH.riskiest(P);
    if (!rs.length) return h('p', { class: 'error' }, 'Design your tests first (step 9).');
    wrap.append(h('p', { class: 'hint' }, 'Only record what really happened. Come back to this step after you run each test.'));
    rs.forEach((a) => {
      const t = P.tests[a.id] || {};
      wrap.append(h('div', { class: 'card' },
        h('strong', {}, `Assumption (${a.type}): ${a.text.trim()}`),
        h('div', { class: 'ctx' }, `Success criteria you wrote: ${(t.successCriteria || '').trim()}`),
        field('What did you observe?', () => t.resultText, (v) => (t.resultText = v), { type: 'textarea', rows: 4 }),
        h('div', { class: 'row' },
          field('Date you ran it', () => t.ranOn, (v) => (t.ranOn = v), { type: 'date' }),
          field('Verdict against your criteria', () => t.verdict, (v) => (t.verdict = v), { type: 'select', options: ['supported', 'refuted', 'inconclusive'], rerender: true }))));
    });
    wrap.append(h('h3', {}, 'Decide per solution'));
    CDH.chosenIdeas(P).forEach((i) => {
      const d = (P.decisions.perSolution[i.id] = P.decisions.perSolution[i.id] || { decision: '', rationale: '' });
      wrap.append(h('div', { class: 'card' }, h('strong', {}, i.text.trim()),
        field('Decision', () => d.decision, (v) => (d.decision = v), { type: 'select', rerender: true, options: [{ value: 'refine', label: 'Refine it for delivery' }, { value: 'test_more', label: 'Test more' }, { value: 'discard', label: 'Discard it' }] }),
        field('Why?', () => d.rationale, (v) => (d.rationale = v), { type: 'textarea', rows: 2 })));
    });
    const o = P.decisions.overall;
    wrap.append(h('h3', {}, 'The next move for the tree'),
      field('Torres\' three options', () => o.choice, (v) => (o.choice = v), { type: 'select', rerender: true, options: [
        { value: 'refine', label: 'One idea is good enough: refine it for delivery' },
        { value: 'new_ideas', label: 'Throw ideas away and generate new ones for the same target' },
        { value: 'new_target', label: 'We cannot deliver on this opportunity: choose a new target' }] }),
      field('Why?', () => o.rationale, (v) => (o.rationale = v), { type: 'textarea', rows: 3 }));
    if (CDH.stepStates(P).find((s) => s.key === 'results').state === 'done') {
      wrap.append(h('div', { class: 'nextround' }, h('h3', {}, 'Start the next round'),
        h('p', {}, 'This archives the current ideas, assumptions, tests and results as an earlier round, keeps your interviews and opportunity space, and reopens the right step.'),
        h('div', { class: 'btnrow' },
          btn('Same target, new ideas (step 6)', () => { CDH.startNewCycle(P, 'ideas', o.rationale); view = 'ideas'; rerender(); }, o.choice === 'new_ideas' ? 'primary' : 'secondary'),
          btn('Choose a new target (step 5)', () => { CDH.startNewCycle(P, 'target', o.rationale); view = 'target'; rerender(); }, o.choice === 'new_target' ? 'primary' : 'secondary'),
          btn('Add interviews and revisit the map (step 3)', () => go('interviews'), 'secondary'))));
    }
    return wrap;
  };

  VIEWS.tree = () => h('div', {}, h('div', { class: 'guide' }, h('div', { class: 'kind' }, 'Whole tree'), h('h2', {}, 'Review the whole tree'),
    h('p', { class: 'torres' }, 'The Tree Reviewer checks the chain from outcome to test: is each level traceable to the one above and to real interview evidence, and where is it thinnest?')),
    coachPanel('tree'), h('p', {}, btn('Back to my current step', () => go(CDH.currentStep(P) || 'customer'), 'secondary')));

  /* ---------- main render ---------- */
  function renderWork() {
    const main = clear($('work'));
    if (view === 'tree') { main.append(VIEWS.tree()); return; }
    const step = CDH.STEPS.find((s) => s.key === view);
    main.append(guidance(step));
    if (ui.flash) { main.append(h('div', { class: 'flash' }, ui.flash)); ui.flash = ''; }
    if (ui.error && !['coach'].includes(ui.error)) main.append(h('div', { class: 'error', id: 'steperror' }, ui.error));
    ui.error = '';
    main.append(VIEWS[view](), h('div', { id: 'checklist' }), coachPanel(view), h('div', { id: 'completebar', class: 'completebar' }));
  }

  function renderAll() { renderHeader(); renderStepper(); renderBanner(); renderWork(); renderTree(); renderChecklist(); }

  /* ---------- settings ---------- */
  function openSettings(note) {
    const s = settings();
    const d = $('settings'); const body = clear($('settingsbody'));
    const keyInput = h('input', { type: 'password', value: apiKey(), placeholder: 'sk-ant-...', autocomplete: 'off' });
    const remember = h('input', { type: 'checkbox', checked: s.remember });
    const model = h('input', { value: s.model, list: 'models' });
    body.append(
      note ? h('div', { class: 'error' }, note) : null,
      h('p', {}, 'The coaches use your own Anthropic API key. It stays in this browser and is sent only to api.anthropic.com. Without a key, every gate still works; only the coaches are off.'),
      h('label', {}, 'Anthropic API key'), keyInput,
      h('label', { class: 'check' }, remember, ' Remember the key on this device (otherwise it is forgotten when you close the tab)'),
      h('label', {}, 'Model'), model, h('datalist', { id: 'models' }, MODELS.map((m) => h('option', { value: m }))),
      h('p', { class: 'hint' }, 'Privacy: a review sends the text of that step (your interview notes included) to Anthropic. Anonymize participants. Do not use this with data you may not share.'),
      h('div', { class: 'btnrow' }, btn('Save', () => {
        sessionStorage.removeItem(KEYSTORE); localStorage.removeItem(KEYSTORE);
        if (keyInput.value.trim()) (remember.checked ? localStorage : sessionStorage).setItem(KEYSTORE, keyInput.value.trim());
        localStorage.setItem(SETTINGS, JSON.stringify({ model: model.value.trim() || MODELS[0], remember: remember.checked }));
        d.close();
      }, 'primary'), btn('Cancel', () => d.close(), 'ghost')));
    d.showModal();
  }

  /* ---------- boot ---------- */
  document.addEventListener('DOMContentLoaded', () => {
    $('importfile').addEventListener('change', async (e) => {
      const f = e.target.files[0]; if (!f) return;
      try {
        const data = CDH.sanitizeImport(JSON.parse(await f.text()));
        if (!window.confirm('Replace the current project with this file?')) return;
        P = data; view = CDH.currentStep(P) || 'customer'; rerender();
      } catch (err) { window.alert(err.message); }
      e.target.value = '';
    });
    renderAll();
  });
})();
