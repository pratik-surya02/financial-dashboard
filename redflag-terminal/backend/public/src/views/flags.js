/* Flags tab: filter rail + three-year table; a row opens the working paper for that flag (formula, figures, source,
   period basis, Grey reason, custom thresholds). */
(function () {
  const V = window.RFV = window.RFV || {};
  const f = () => window.RF_FMT;
  V.DEFAULT_FILTERS = () => ({ status: ['R', 'Y', 'G', 'GREY', 'NA', 'PENDING'], cat: 'ALL', sub: 'ALL', basis: 'ALL', grey: 'ALL', q: '', custom: false, changed: false });

  function greyKey(r) { return r.status === 'GREY' ? (f().GREY_REASON[r.reason] || 'Needs filing text') : null; }

  V.filterFlags = function (S) {
    const d = S.data, y = S.year, F = S.filters, q = F.q.trim().toLowerCase();
    return d.flags.filter(x => {
      const r = x.results[y];
      if (!F.status.includes(r.status)) return false;
      if (F.cat !== 'ALL' && x.catDisplay !== F.cat) return false;
      if (F.sub !== 'ALL' && x.sub !== F.sub) return false;
      if (F.basis !== 'ALL' && x.basis !== F.basis) return false;
      if (F.grey !== 'ALL' && greyKey(r) !== F.grey) return false;
      if (F.custom && !x.custom) return false;
      if (F.changed && new Set(d.years.map(yy => x.results[yy].status)).size < 2) return false;
      if (q && !(`${x.id} ${x.name} ${x.catDisplay} ${x.formula}`.toLowerCase().includes(q))) return false;
      return true;
    });
  };

  V.Flags = function (S) {
    const d = S.data, F = f(), e = F.esc, y = S.year, fl = S.filters;
    const count = st => d.flags.filter(x => x.results[y].status === st).length;
    const cats = [...new Map(d.flags.map(x => [x.catDisplay, x.catOrder])).entries()].sort((a, b) => a[1] - b[1]).map(c => c[0]);
    const subs = [...new Set(d.flags.map(x => x.sub))];
    const bases = [...new Set(d.flags.map(x => x.basis))];
    const greys = [...new Set(d.flags.map(x => greyKey(x.results[y])).filter(Boolean))];
    const rows = V.filterFlags(S);
    const active = JSON.stringify(fl) !== JSON.stringify(V.DEFAULT_FILTERS());
    const opt = (v, cur, label) => `<option value="${e(v)}" ${v === cur ? 'selected' : ''}>${e(label || v)}</option>`;
    const rail = `<aside class="rail" aria-label="Filters">
      <div class="group"><span>Signal in ${e(F.pl(y).split(':')[0])}</span><div class="chips">${['R', 'Y', 'G', 'GREY', 'NA'].filter(st => st !== 'NA' || count('NA')).map(st =>
        `<button class="chip" data-status="${st}" aria-pressed="${fl.status.includes(st)}">${F.sig(st)}<span class="n">${count(st)}</span></button>`).join('')}</div></div>
      <div class="group"><label for="fQ"><span class="sm" style="font-weight:650">Search</span></label><input class="input sm" id="fQ" placeholder="Flag name, ID or formula" value="${e(fl.q)}"></div>
      <div class="group"><label for="fCat" class="sm" style="font-weight:650">Category</label><select class="input sm" id="fCat">${opt('ALL', fl.cat, 'All categories')}${cats.map(c => opt(c, fl.cat)).join('')}</select></div>
      ${subs.length > 1 ? `<div class="group"><label for="fSub" class="sm" style="font-weight:650">Sub-industry</label><select class="input sm" id="fSub">${opt('ALL', fl.sub, 'All kept sub-industries')}${subs.map(s => opt(s, fl.sub, `${s} ${d.subNames[s] || ''}`)).join('')}</select></div>` : ''}
      <div class="group"><label for="fBasis" class="sm" style="font-weight:650">Period basis</label><select class="input sm" id="fBasis">${opt('ALL', fl.basis, 'Any basis')}${bases.map(b => opt(b, fl.basis)).join('')}</select></div>
      ${greys.length ? `<div class="group"><label for="fGrey" class="sm" style="font-weight:650">Grey reason</label><select class="input sm" id="fGrey">${opt('ALL', fl.grey, 'Any reason')}${greys.map(g => opt(g, fl.grey)).join('')}</select></div>` : ''}
      <div class="group"><label class="sm"><input type="checkbox" id="fChanged" ${fl.changed ? 'checked' : ''}> Colour changed between years</label>
        <label class="sm"><input type="checkbox" id="fCustom" ${fl.custom ? 'checked' : ''}> Custom thresholds only</label></div>
      ${active ? '<button class="btn sm" id="fReset">Clear filters</button>' : ''}
    </aside>`;

    const body = rows.length ? rows.map(x => {
      const open = S.openFlag === x.id;
      const cells = d.years.map(yy => {
        const r = x.results[yy];
        return `<td><div class="yearcell">${F.sig(r.status)}<span class="xs ${r.status === 'GREY' || r.status === 'NA' ? 'mute' : 'cell-val'}">${r.status === 'GREY' ? e(greyKey(r)) : r.status === 'NA' ? '' : r.value == null && (r.notes || []).length ? e(r.notes[0]) : F.val(r.value, r.unit)}</span></div></td>`;
      }).join('');
      return `<tr class="click ${open ? 'open' : ''}" data-flag="${x.id}" aria-expanded="${open}"><td><b>${e(F.publicName(x.name))}</b>${x.custom ? ' <span class="pill blue">Custom thresholds</span>' : ''}
          <div class="xs mute">${e(x.id)} · ${e(x.catDisplay)} · from ${e(x.sub)}</div></td><td class="xs mute">${e(x.basis)}</td>${cells}</tr>
        ${open ? `<tr><td colspan="${2 + d.years.length}">${V.FlagDetail(S, x)}</td></tr>` : ''}`;
    }).join('') : `<tr><td colspan="${2 + d.years.length}"><div class="empty">No flag matches these filters. <button class="btn sm" id="fReset">Clear filters</button></div></td></tr>`;

    return `<div class="ws">${rail}<section class="sheet"><div class="sheet-h"><h3>${rows.length} of ${d.flags.length} flags</h3>
      <span class="xs mute">Selected for ${e(d.selection.kept.map(k => k.sub).join(' + '))} by the 20% gate and category rules</span></div>
      <div class="scroll"><table class="t"><thead><tr><th>Flag</th><th>Period basis</th>${d.years.map((yy, i) => `<th>Year ${i + 1}<div class="xs" style="font-weight:500">${e(F.ps(yy))}</div></th>`).join('')}</tr></thead>
      <tbody>${body}</tbody></table></div></section></div>`;
  };

  V.FlagDetail = function (S, x) {
    const d = S.data, F = f(), e = F.esc, y = S.year, r = x.results[y];
    const figs = (r.figures || []).map(g => `<tr><td>${e(g.input)}<div class="tagname">${g.derived ? 'Derived: ' + e(g.fallback || '') : e(g.tag)}</div></td>
      <td class="r"><b>${F.input(g.value, g.unit)}</b></td><td class="xs">${e(g.method || '')}${g.form ? `<div class="mute">${e(g.form)}${g.filed ? ', filed ' + F.date(g.filed) : ''}${g.end ? ', as of ' + F.date(g.end) : ''}</div>` : ''}</td></tr>`).join('');
    const thr = x.custom && x.defaults ? `<div class="xs mute">Defaults: Green ${e(x.defaults.g)}, Yellow ${e(x.defaults.y)}, Red ${e(x.defaults.r)}</div>` : '';
    const src = r.source ? `<a href="${e(r.source.url)}" target="_blank" rel="noopener">${e(r.source.form)} filed ${F.date(r.source.filed)}</a>` : '';
    return `<div class="detail">
      <div><dl>
        <dt>Formula</dt><dd>${e(x.formula)}</dd>
        <dt>Inputs</dt><dd>${e(x.inputs)}</dd>
        <dt>Why it matters</dt><dd>${e(x.why)}</dd>
        <dt>Green means</dt><dd>${e(x.greenMeans)}</dd>
        <dt>Period basis</dt><dd>${e(x.basis)}${x.basis && x.basis.startsWith('Mixed') ? '<div class="xs mute">An input usually published only in the 10-K uses the latest 10-K on or before the year end (rule B11).</div>' : ''}</dd>
        <dt>Selected because</dt><dd>${e(x.catDisplay)} is a ${e((x.fill || '').toLowerCase())} category; taken from ${e(x.sub)} ${e(d.subNames[x.sub] || '')}.</dd>
        ${x.note ? `<dt>Note</dt><dd>${e(x.note)}</dd>` : ''}
      </dl>
      <form class="sheet-b" id="thrForm" data-id="${x.id}" style="padding:14px 0 0">
        <h4 style="margin-bottom:8px">Thresholds ${x.custom ? '<span class="pill blue">Custom thresholds</span>' : '<span class="xs mute">(defaults, you can edit them)</span>'}</h4>
        <div class="thr"><label>Green<input class="input sm" name="g" value="${e(x.g)}"></label><label>Yellow<input class="input sm" name="y" value="${e(x.y)}"></label><label>Red<input class="input sm" name="r" value="${e(x.r)}"></label></div>
        ${thr}<div style="display:flex;gap:8px;margin-top:10px"><button class="btn sm primary" type="submit">Apply thresholds</button>${x.custom ? '<button class="btn sm" type="button" id="thrReset">Restore defaults</button>' : ''}
        <button class="btn sm ghost" type="button" data-report="${x.id}">Report an error</button></div>
      </form></div>
      <div>
        <h4 style="margin-bottom:6px">${e(F.pl(y))}</h4>
        <div style="display:flex;gap:12px;align-items:center;margin-bottom:8px">${F.sig(r.status)}${r.value != null ? `<b>${F.val(r.value, r.unit)}</b>` : ''}</div>
        ${r.status === 'NA' ? `<p class="sm" style="margin:0 0 8px">${e(r.detail)} It is left out of the score and of coverage.</p>` : r.status === 'GREY' ? `<p class="sm" style="margin:0 0 8px"><b>Not assessable from the filing.</b> ${e(r.detail)}${r.gap ? ` <span class="mono">[${e(r.gap.code)}]</span><br><span class="sm">Checked: ${e((r.gap.places || []).join('; '))}</span>` : ''}</p>` : r.detail ? `<p class="sm" style="margin:0 0 8px">${e(r.detail)}</p>` : ''}${r.confidence ? `<p class="sm" style="margin:0 0 8px">Data confidence: <b>${e(r.confidence)}</b> ${r.confidence === 'A' ? '(XBRL tag for the exact period)' : r.confidence === 'B' ? '(read from filing text with a quote, or derived from tagged parts)' : '(10-K figure carried into a quarter window, or a fallback formula)'}</p>` : ''}
        ${r.trend ? `<p class="sm" style="margin:0 0 8px">${e(r.trend)}</p>` : ''}
        ${(r.notes || []).map(n => `<span class="note-pill">${e(n)}</span>`).join('')}
        ${r.quote ? `<blockquote class="quote">${e(r.quote)}</blockquote>` : ''}
        ${src ? `<div class="xs">Source: ${src}</div>` : ''}${r.sections ? `<div class="xs mute">Read: ${e(r.sections)}</div>` : ''}
        ${r.ai ? '<div class="xs mute">The quote above was checked against the filing text before this result was used.</div>' : ''}
        ${figs ? `<table class="t figs" style="margin-top:10px"><thead><tr><th>Figure</th><th class="r">Value</th><th>Period and filing</th></tr></thead><tbody>${figs}</tbody></table>` : ''}
      </div></div>`;
  };
})();
