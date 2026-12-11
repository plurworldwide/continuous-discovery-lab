/* The Opportunity Solution Tree, built from what the user wrote. Pure data, no DOM.
 * A node is {type, id, text, sub, draft, target, status, children}.
 * `draft` means the step that owns this level is not complete yet, so the node may still change. */
(function (root) {
  const CDH = (root.CDH = root.CDH || {});
  const clip = (s, n) => { const t = (s || '').trim().replace(/\s+/g, ' '); return t.length > n ? t.slice(0, n - 1) + '…' : t; };

  CDH.outcomeText = (p) => {
    const o = p.outcome;
    if (!(o.behavior || '').trim()) return '';
    const bits = [o.behavior.trim()];
    if ((o.metric || '').trim()) bits.push(`measured by ${o.metric.trim()}`);
    if ((o.baseline || '').trim() || (o.target || '').trim()) bits.push(`from ${(o.baseline || '?').trim()} to ${(o.target || '?').trim()}`);
    if ((o.timeframe || '').trim()) bits.push(`by ${o.timeframe.trim()}`);
    return bits.join(', ');
  };

  CDH.levels = (p) => {
    const st = Object.fromEntries(CDH.stepStates(p).map((s) => [s.key, s.state]));
    const lv = (name, key, stepNo) => ({ name, step: stepNo, state: st[key] });
    return [lv('Outcome', 'outcome', 2), lv('Opportunities', 'opportunities', 4), lv('Target', 'target', 5), lv('Solutions', 'chosen', 7), lv('Assumptions', 'assumptions', 8), lv('Tests', 'tests', 9), lv('Results', 'results', 10)];
  };

  CDH.buildTree = (p) => {
    const st = Object.fromEntries(CDH.stepStates(p).map((s) => [s.key, s.state]));
    const draft = (key) => st[key] !== 'done';
    const rootNode = {
      type: 'outcome', id: 'root', text: CDH.outcomeText(p), sub: (p.outcome.businessOutcome || '').trim() ? `Business outcome: ${p.outcome.businessOutcome.trim()}` : '',
      draft: draft('outcome'), children: [], empty: !CDH.outcomeText(p),
    };

    const oppNode = (o) => {
      const node = {
        type: 'opportunity', id: o.id, text: o.text.trim(), draft: draft('opportunities'), target: p.target.oppId === o.id,
        sub: o.sources.length ? `${o.sources.length} quote${o.sources.length > 1 ? 's' : ''} from ${new Set(o.sources.map((s) => s.interviewId)).size} interview${new Set(o.sources.map((s) => s.interviewId)).size > 1 ? 's' : ''}` : '',
        children: [],
      };
      p.opportunities.filter((c) => c.parentId === o.id && (c.text || '').trim()).forEach((c) => node.children.push(oppNode(c)));
      if (node.target) node.children.push(...solutionNodes(p, draft));
      return node;
    };

    const topLevel = (list) => list.filter((o) => !o.parentId && (o.text || '').trim());
    p.moments.filter((m) => (m.name || '').trim()).forEach((m) => {
      const mn = { type: 'moment', id: m.id, text: m.name.trim(), draft: draft('opportunities'), children: topLevel(p.opportunities.filter((o) => o.momentId === m.id)).map(oppNode) };
      rootNode.children.push(mn);
    });
    const known = new Set(p.moments.map((m) => m.id));
    topLevel(p.opportunities.filter((o) => !known.has(o.momentId))).forEach((o) => rootNode.children.push(oppNode(o)));
    return rootNode;
  };

  function solutionNodes(p, draft) {
    const out = [];
    const ch = CDH.chosenIdeas(p);
    if (ch.length) {
      ch.forEach((i) => {
        const sn = { type: 'solution', id: i.id, text: i.text.trim(), draft: draft('chosen'), children: [], sub: '' };
        const d = p.decisions.perSolution[i.id];
        if (d && d.decision) sn.sub = { refine: 'Decision: refine for delivery', test_more: 'Decision: test more', discard: 'Decision: discard' }[d.decision] || '';
        p.assumptions.filter((a) => a.ideaId === i.id && (a.text || '').trim()).forEach((a) => {
          const an = { type: 'assumption', id: a.id, text: a.text.trim(), draft: draft('assumptions'), sub: `${a.type}${a.riskiest ? ' · riskiest' : ''}`, riskiest: !!a.riskiest, children: [] };
          const t = p.tests[a.id];
          if (a.riskiest && t && (t.method || '').trim()) {
            an.children.push({
              type: 'test', id: `test_${a.id}`, text: `${t.method}${(t.successCriteria || '').trim() ? ': ' + clip(t.successCriteria, 90) : ''}`,
              draft: draft('tests'), verdict: t.verdict || '', sub: t.verdict ? `Result: ${t.verdict}` : 'Not run yet', children: [],
            });
          }
          sn.children.push(an);
        });
        out.push(sn);
      });
    } else if (p.ideas.some((i) => (i.text || '').trim())) {
      out.push({ type: 'ideas', id: 'ideas', text: `${p.ideas.filter((i) => (i.text || '').trim()).length} ideas brainstormed. Choose three in step 7.`, draft: true, children: [] });
    }
    return out;
  }

  CDH.treeToMarkdown = (p) => {
    const lines = [`# ${p.name}`, '', '*Built with the Continuous Discovery workflow, after Teresa Torres.*', ''];
    const walk = (n, depth) => {
      const pad = '  '.repeat(depth);
      const tag = { outcome: 'OUTCOME', moment: 'MOMENT', opportunity: n.target ? 'TARGET OPPORTUNITY' : 'OPPORTUNITY', solution: 'SOLUTION', assumption: 'ASSUMPTION', test: 'TEST', ideas: 'IDEAS' }[n.type];
      lines.push(`${pad}- **${tag}${n.draft ? ' (draft)' : ''}:** ${n.text || '(empty)'}${n.sub ? ` — ${n.sub}` : ''}`);
      n.children.forEach((c) => walk(c, depth + 1));
    };
    walk(CDH.buildTree(p), 0);
    lines.push('', '## Evidence', '');
    p.opportunities.forEach((o) => {
      o.sources.forEach((s) => {
        const iv = CDH.byId(p.interviews, s.interviewId);
        if (iv) lines.push(`- "${(o.text || '').trim()}" — "${(s.quote || '').trim()}" (${iv.label}, ${iv.date})`);
      });
    });
    lines.push('', '## Interviews', '');
    p.interviews.forEach((i) => lines.push(`- ${i.label}, ${i.date}: ${(i.prompt || '').trim()}`));
    if (p.cycles.length) {
      lines.push('', '## Earlier rounds', '');
      p.cycles.forEach((c) => lines.push(`- ${c.closedAt.slice(0, 10)}: target "${c.targetText}". ${c.reason || ''}`));
    }
    return lines.join('\n') + '\n';
  };
})(typeof window !== 'undefined' ? window : globalThis);
