/* Company header with the three yearly health scores, revenue split & classification editor, sub-industry scores, summary. */
(function () {
  const F = () => window.RF_FMT;

  window.RFC.CompanyHeader = function (S) {
    const d = S.data, f = F(), q = d.quote;
    const kept = d.selection.kept;
    const price = q && q.price != null
      ? `<span class="p">$${q.price.toFixed(2)}</span>${q.change != null ? `<span class="mono ${q.change >= 0 ? 'tc-g' : 'tc-r'}">${q.change >= 0 ? '+' : ''}${q.change.toFixed(2)} (${q.changePct >= 0 ? '+' : ''}${q.changePct.toFixed(2)}%)</span>` : ''}
         <span class="small mute">Market cap <b class="ink2">${f.big(q.marketCap)}</b> · Yahoo Finance</span>`
      : `<span class="small mute">Live price in the chart below</span>`;
    const ys = d.years, first = d.scores[ys[0]], last = d.scores[ys[ys.length - 1]];
    const delta = first.final != null && last.final != null ? last.final - first.final : null;
    const cards = ys.map((y, i) => {
      const s = d.scores[y], c = f.labelColor(s.label), n = s.counts, tot = s.selected || 1;
      return `<div class="yc ${S.year === y ? 'on' : ''}" data-year="${y}" title="Show flags for ${window.RF_FMT.pl(y)}">
        <div class="yl">YEAR ${i + 1} · ${window.RF_FMT.pl(y)}</div>
        <div class="ys" style="color:${c}">${s.final == null ? '—' : Math.round(s.final)}</div>
        <div class="lab lab-${s.label}">${(s.label || 'NOT SCORABLE').toUpperCase()}${s.lowConfidence ? ' · LOW CONFIDENCE' : ''}</div>
        <div class="bar">${['G', 'Y', 'R', 'GREY'].map(k => n[k] ? `<div class="bg-${k}" style="width:${n[k] / tot * 100}%"></div>` : '').join('')}</div>
        <div class="meta">${s.graded} of ${s.selected} graded${s.capApplied ? ` · capped at ${d.settings.criticalCap} (raw ${Math.round(s.raw)})` : ''}${s.reweighted ? ' · reweighted' : ''}</div></div>`;
    }).join('');
    return `<div class="card company">
      <div>
        <div class="co-tk">${f.esc(d.ticker)} <span class="ex">${f.esc(d.exchange || '')}</span></div>
        <div class="co-name">${f.esc(d.name)}</div>
        <div class="co-tags">${kept.map((k, i) => `<span class="tag k${i + 1}">${k.sub} ${f.esc(d.subNames[k.sub])} · ${(k.share * 100).toFixed(0)}%</span>`).join('')}
          ${d.overridden || d.forceSub ? '<span class="tag drv">User reclassification</span>' : ''}${d.discontinuedOps ? '<span class="tag">Continuing operations basis</span>' : ''}</div>
        <div class="co-price" id="priceRow">${price}</div>
        <div class="co-meta"><span>Latest 10-K <b>filed ${f.esc(d.filed)}</b></span>${d.latestFilings && d.latestFilings['10-Q'] ? `<span>Latest 10-Q <b>filed ${f.esc(d.latestFilings['10-Q'].filed)}</b></span>` : ''}<span>Year 3 = <b>${f.esc(d.periods[d.years[d.years.length - 1]].label)}</b></span>
          <span>Generated <b>${f.esc(d.generated.slice(0, 16).replace('T', ' '))} UTC</b></span><span>SIC <b>${f.esc(d.sic)}</b> ${f.esc(d.sicName || '')}</span>
          <a href="${d.filingUrl}" target="_blank" rel="noopener">Open filing ↗</a></div>
      </div>
      <div><div class="years">${cards}</div>
        <div class="note-line">Health score: a summary of how many selected flags crossed default thresholds — not a rating or opinion.
        ${delta != null ? `<span class="trend ${delta >= 0 ? 'tc-g' : 'tc-r'}">Y1→Y3 ${delta >= 0 ? '+' : '−'}${Math.abs(Math.round(delta))}</span>` : ''} Information only. Not investment advice.</div></div>
    </div>`;
  };

  function subOptions(d, sel) {
    const byInd = {};
    Object.entries(d.subNames).forEach(([id, name]) => { const ind = (window.RF_LIBIDX && window.RF_LIBIDX[id]) || ''; (byInd[ind] = byInd[ind] || []).push([id, name]); });
    return `<option value=""${!sel ? ' selected' : ''}>— Untagged (counts in total only)</option>` +
      Object.entries(byInd).map(([ind, list]) => `<optgroup label="${F().esc(ind)}">${list.map(([id, n]) => `<option value="${id}"${id === sel ? ' selected' : ''}>${id} ${F().esc(n)}</option>`).join('')}</optgroup>`).join('');
  }
  window.RFC.subOptions = subOptions;

  window.RFC.Classification = function (S) {
    const d = S.data, f = F(), sel = d.selection, total = sel.total || 1;
    const keptIds = sel.kept.map(k => k.sub);
    const colorOf = sub => { const i = keptIds.indexOf(sub); return i >= 0 ? f.SUBCOL[i] : '#334155'; };
    const draft = S.draft || {};
    const dirty = Object.keys(draft).length > 0;
    const rows = d.revenueLines.map(l => {
      const cur = l.name in draft ? draft[l.name] : l.tag;
      return `<tr><td>${f.esc(l.name)}${l.tagger === 'user' ? ' <span class="tag drv">edited</span>' : ''}</td><td class="num">${f.money(l.rev)}</td>
        <td class="num">${(l.rev / total * 100).toFixed(1)}%</td>
        <td><select class="sel ${l.name in draft ? 'changed' : ''}" data-line="${f.esc(l.name)}">${subOptions(d, cur)}</select></td>
        <td class="xs mute">${l.tagger === 'llm' ? 'Claude' : l.tagger === 'user' ? 'You' : l.tagger === 'sic' ? 'SIC code' : 'Rules'}</td></tr>`;
    }).join('');
    const subs = sel.shares.map(s => {
      const kept = keptIds.includes(s.sub);
      return `<tr class="${kept ? '' : 'dim'}"><td><span class="dot" style="background:${colorOf(s.sub)}"></span> ${s.sub} ${f.esc(d.subNames[s.sub])}</td>
        <td class="num">${(s.share * 100).toFixed(1)}%</td><td>${s.share >= 0.2 ? '<span class="tc-g">≥ 20%</span>' : '<span class="mute">under 20%</span>'}</td>
        <td>${kept ? '<b>Kept</b>' : 'No own flags'}</td></tr>`;
    }).join('');
    return `<div class="card mod">
      <div class="mod-h"><h3>Revenue split & classification</h3><span class="sub">${f.esc(d.segmentAxis || 'Total revenue')} · 20% gate on sub-industry totals</span>
        <div class="right">${dirty ? '<button class="btn primary" id="applyTags">Re-run with these tags</button><button class="btn ghost" id="discardTags">Discard</button>' : ''}
          ${d.overridden || d.forceSub ? '<button class="btn" id="resetTags">Reset to filing</button>' : ''}</div></div>
      <div class="split">${sel.shares.map(s => `<div style="width:${Math.max(s.share * 100, 4)}%;background:${colorOf(s.sub)}" title="${s.sub} ${(s.share * 100).toFixed(1)}%">${s.sub} ${(s.share * 100).toFixed(0)}%</div>`).join('')}
        ${sel.untagged ? `<div style="width:${sel.untagged / total * 100}%;background:#1E293B" title="Untagged">untagged</div>` : ''}</div>
      <table class="t"><thead><tr><th>10-K revenue line</th><th class="num">Revenue</th><th class="num">Share</th><th>Sub-industry</th><th>Tagged by</th></tr></thead><tbody>${rows}</tbody></table>
      <table class="t" style="margin-top:12px"><thead><tr><th>Sub-industry total</th><th class="num">Share</th><th>Gate</th><th>Result</th></tr></thead><tbody>${subs}</tbody></table>
      <div class="filters" style="margin:12px 0 0"><div class="fgroup"><label>Or use one sub-industry for the whole company</label>
        <select class="sel" id="forceSub">${subOptions(d, d.forceSub || '').replace('— Untagged (counts in total only)', '— Choose a sub-industry —')}</select><button class="btn" id="applyForce">Apply</button></div></div>
      ${sel.notes.length || d.segmentNote ? `<div class="notes">${d.segmentNote ? `<div>${f.esc(d.segmentNote)}</div>` : ''}${sel.notes.map(n => `<div>${f.esc(n)}</div>`).join('')}</div>` : ''}
    </div>`;
  };

  window.RFC.SubScores = function (S) {
    const d = S.data, f = F();
    const cats = d.selection.categories;
    return `<div class="card mod"><div class="mod-h"><h3>How the score is built</h3><span class="sub">sub-industry score = average points of its graded flags · weight = revenue share among kept</span></div>
      <div style="overflow-x:auto"><table class="t"><thead><tr><th>Sub-industry</th>${d.years.map(y => `<th class="num">${window.RF_FMT.pl(y)}</th>`).join('')}</tr></thead><tbody>
      ${d.selection.kept.map((k, i) => `<tr><td><span class="tag k${i + 1}">${k.sub}</span> ${f.esc(d.subNames[k.sub])}</td>${d.years.map(y => {
        const p = d.scores[y].subs.find(x => x.sub === k.sub);
        return `<td class="num"><b>${p.score == null ? '—' : Math.round(p.score)}</b><div class="mute xs">weight ${(p.weight * 100).toFixed(0)}% · ${p.graded} graded</div></td>`; }).join('')}</tr>`).join('')}
      <tr><td><b>Company (final)</b></td>${d.years.map(y => { const s = d.scores[y];
        return `<td class="num"><b style="color:${f.labelColor(s.label)}">${s.final == null ? '—' : Math.round(s.final)}</b> <span class="xs mute">${s.label || ''}${s.capApplied ? ' · cap' : ''}</span></td>`; }).join('')}</tr>
      </tbody></table></div>
      <div class="mod-h" style="margin:14px 0 8px"><h3>Categories selected</h3><span class="sub">steps 4–5 of the Industry Map</span></div>
      <table class="t"><thead><tr><th>#</th><th>Category</th><th>Fill</th><th>Taken from</th><th class="num">Flags</th></tr></thead><tbody>
      ${cats.map(c => `<tr class="${c.taken && c.taken.length ? '' : 'dim'}"><td class="mono mute">${c.num}</td><td>${f.esc(c.name)}</td><td class="xs">${f.esc(c.fill)}</td>
        <td class="xs">${c.taken && c.taken.length ? c.taken.join(' + ') : f.esc(c.reason || '')}${c.fill === 'Companywide' && c.candidates.length > 1 && c.taken.length ? ' <span class="mute">(larger share)</span>' : ''}</td>
        <td class="num">${d.flags.filter(x => x.catDisplay === c.name).length}</td></tr>`).join('')}</tbody></table></div>`;
  };

  window.RFC.Summary = function (S) {
    const bullets = window.RF_SUMMARY(S.data, S.year);
    return `<div class="card mod ai"><div class="mod-h"><span style="color:var(--brand)">${window.RFC.icon('sparkles', 17)}</span><h3>Executive summary · ${window.RF_FMT.pl(S.year)}</h3>
      <span class="sub">generated from the graded flags — same inputs, same text</span></div><ul>${bullets.map(b => `<li>${b}</li>`).join('')}</ul></div>`;
  };
})();
