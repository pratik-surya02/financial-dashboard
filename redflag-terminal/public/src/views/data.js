/* Financials, Classification and Data-quality tabs; Home, Watchlist, How it works and Flag Library pages. */
(function () {
  const V = window.RFV = window.RFV || {};
  const f = () => window.RF_FMT;

  /* ------------------------------------------------------------------ Financials */
  const GROUPS = [['Income statement', ['rev', 'cogs', 'gp', 'sga', 'rnd', 'ebit', 'intexp', 'nonop', 'pretax', 'tax', 'ni', 'eps', 'dil']],
    ['Cash flow', ['cfo', 'capex', 'da', 'sbc', 'buyb', 'div', 'acq']],
    ['Balance sheet', ['cash', 'sti', 'ar', 'inv', 'ca', 'ppe', 'goodwill', 'intang', 'ta', 'cl', 'ap', 'stb', 'ltd', 'tl', 'eq']]];
  function bars(d, key, label) {
    const T = d.table[key]; if (!T) return '';
    const ys = d.allYears, vals = ys.map(y => T.values[y] ? T.values[y].value : null);
    const max = Math.max(...vals.map(v => Math.abs(v || 0)), 1);
    return `<div><h4>${label}</h4><div class="bars" style="--n:${ys.length}">${ys.map((y, i) => {
      const v = vals[i]; return `<div class="b"><span class="xs">${v == null ? '—' : f().money(v)}</span><span class="bar ${v < 0 ? 'neg' : ''} ${i === ys.length - 1 ? 'last' : ''}" style="height:${v == null ? 0 : Math.max(2, Math.abs(v) / max * 100)}px"></span><span class="xs mute">${f().esc(d.periods[y].short)}</span></div>`;
    }).join('')}</div></div>`;
  }
  V.Financials = function (S) {
    const d = S.data, F = f(), e = F.esc, y = d.years[d.years.length - 1], T = d.table;
    const g = k => T[k] && T[k].values[y] ? T[k].values[y].value : null;
    const margin = g('ebit') != null && g('rev') ? g('ebit') / g('rev') * 100 : null;
    const fcf = g('cfo') != null && g('capex') != null ? g('cfo') - g('capex') : null;
    const netDebt = g('ltd') != null || g('stb') != null ? (g('ltd') || 0) + (g('stb') || 0) - (g('cash') || 0) - (g('sti') || 0) : null;
    const kv = [['Revenue, TTM', F.money(g('rev'))], ['Operating margin', margin == null ? '—' : margin.toFixed(1) + '%'], ['Net income, TTM', F.money(g('ni'))],
      ['Operating cash flow, TTM', F.money(g('cfo'))], ['Free cash flow, TTM', F.money(fcf)], ['Net debt', F.money(netDebt)]];
    const table = GROUPS.map(([name, keys]) => `<tr><th colspan="${1 + d.allYears.length}" style="background:#F1F4F8">${name}</th></tr>` + keys.filter(k => T[k]).map(k => `<tr><td>${e(T[k].label)}</td>${d.allYears.map(yy => {
      const c = T[k].values[yy]; if (!c) return '<td class="r faint">—</td>';
      const mark = c.derived ? ' <span class="pill" title="' + e(c.method) + '">Derived</span>' : (c.stale ? ' <span class="pill blue" title="' + e(c.method) + '">10-K</span>' : '');
      return `<td class="r" title="${e(c.tag + ' · ' + (c.method || ''))}">${F.input(c.value, T[k].unit)}${mark}</td>`;
    }).join('')}</tr>`).join('')).join('');
    return `<div class="stack">
      <section class="sheet"><div class="sheet-h"><h3>${e(F.pl(y))}</h3><span class="xs mute">Trailing twelve months from 10-K and 10-Q XBRL</span></div>
        <div class="kv">${kv.map(([k, v]) => `<div><span class="xs mute">${k}</span><b>${v}</b></div>`).join('')}</div></section>
      <section class="sheet"><div class="sheet-b cols even" style="grid-template-columns:repeat(3,minmax(0,1fr))">${bars(d, 'rev', 'Revenue')}${bars(d, 'ni', 'Net income')}${bars(d, 'cfo', 'Operating cash flow')}</div></section>
      <section class="sheet"><div class="sheet-h"><h3>Statement lines</h3><span class="xs mute">Hover a figure for its XBRL tag and how the period was built. Derived = fallback formula (rule C3); 10-K = 10-K-only data (rule B11).</span></div>
        <div class="scroll"><table class="t"><thead><tr><th>Line ($ millions)</th>${d.allYears.map(yy => `<th class="r">${e(d.periods[yy].short)}</th>`).join('')}</tr></thead><tbody>${table}</tbody></table></div></section></div>`;
  };

  /* ------------------------------------------------------------------ Classification */
  V.Classification = function (S) {
    const d = S.data, F = f(), e = F.esc;
    const byInd = {};
    d.subInfo.forEach(s => (byInd[s.industry] = byInd[s.industry] || []).push(s));
    const options = cur => `<option value="">Untagged</option>` + Object.entries(byInd).map(([ind, subs]) => `<optgroup label="${e(ind)}">${subs.map(s => `<option value="${s.id}" ${s.id === cur ? 'selected' : ''}>${s.id} ${e(s.name)}</option>`).join('')}</optgroup>`).join('');
    const total = d.revenueLines.reduce((a, l) => a + l.rev, 0) || 1;
    const lines = d.revenueLines.map(l => {
      const cur = S.draft[l.name] !== undefined ? S.draft[l.name] : l.tag;
      return `<tr><td><b>${e(l.name)}</b><div class="xs mute">${l.tagger === 'user' ? 'Your tag' : l.tagger === 'sic' ? 'SIC anchor (no revenue table)' : 'Tagged from the 10-K line name'}</div></td>
        <td class="r">${F.money(l.rev)}</td><td class="r">${(l.rev / total * 100).toFixed(1)}%</td>
        <td><select class="input sm" data-line="${e(l.name)}" aria-label="Sub-industry for ${e(l.name)}">${options(cur)}</select></td></tr>`;
    }).join('');
    const dirty = Object.keys(S.draft).length;
    const cats = d.selection.categories.map(c => `<tr><td>${e(c.name)}</td><td>${e(c.fill)}</td>
      <td class="xs">${Object.entries(c.applies || {}).map(([s, a]) => `${e(s)} ${a === 'Yes' ? 'Yes' : 'No'}`).join(', ')}</td><td class="xs">${e(c.reason || '')}</td></tr>`).join('');
    const subRows = d.selection.kept.map(k => `<tr><td><b>${e(k.sub)}</b> ${e(d.subNames[k.sub] || '')}</td>${d.years.map(y => {
      const p = d.scores[y].subs.find(q => q.sub === k.sub) || {};
      return `<td class="r">${p.score == null ? '—' : Math.round(p.score)}<div class="xs mute">weight ${((p.effWeight != null ? p.effWeight : p.weight) * 100 || 0).toFixed(0)}%</div></td>`;
    }).join('')}</tr>`).join('');
    return `<div class="cols">
      <div class="stack">
        <section class="sheet"><div class="sheet-h"><h3>Revenue lines in the latest 10-K</h3><span class="xs mute">${e(d.segmentAxis || 'No revenue table')}</span></div>
          ${d.segmentNote ? `<div class="sheet-b xs mute" style="padding-bottom:0">${e(d.segmentNote)}</div>` : ''}
          <table class="t"><thead><tr><th>Line</th><th class="r">Revenue</th><th class="r">Share</th><th>Sub-industry</th></tr></thead><tbody>${lines}</tbody></table>
          <div class="sheet-b" style="display:flex;gap:8px;flex-wrap:wrap"><button class="btn primary sm" id="applyTags" ${dirty ? '' : 'disabled'}>Apply ${dirty || ''} change${dirty === 1 ? '' : 's'} and re-run</button>
            ${dirty ? '<button class="btn sm" id="discardTags">Discard</button>' : ''}${d.overridden || d.forceSub ? '<button class="btn sm" id="resetTags">Reset to the filing split</button>' : ''}</div></section>
        <section class="sheet"><div class="sheet-h"><h3>Use one sub-industry for the whole company</h3></div><div class="sheet-b" style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
          <select class="input sm" id="forceSub" style="max-width:340px" aria-label="Sub-industry"><option value="">Choose a sub-industry</option>${Object.entries(byInd).map(([ind, subs]) => `<optgroup label="${e(ind)}">${subs.map(s => `<option value="${s.id}" ${d.forceSub === s.id ? 'selected' : ''}>${s.id} ${e(s.name)}</option>`).join('')}</optgroup>`).join('')}</select>
          <button class="btn sm" id="applyForce">Use this sub-industry</button><span class="xs mute">Overrides the revenue split. Your choice is saved to your account for this ticker.</span></div></section>
      </div>
      <div class="stack">
        <section class="sheet"><div class="sheet-h"><h3>Score by sub-industry</h3><span class="xs mute">Weight = revenue share among kept sub-industries</span></div>
          <table class="t"><thead><tr><th>Kept sub-industry</th>${d.years.map((y, i) => `<th class="r">Year ${i + 1}</th>`).join('')}</tr></thead><tbody>${subRows}</tbody></table>
          ${d.selection.notes.length ? `<div class="sheet-b xs mute">${d.selection.notes.map(e).join('<br>')}</div>` : ''}</section>
        <section class="sheet"><div class="sheet-h"><h3>How each category was filled</h3></div><div class="scroll" style="max-height:460px">
          <table class="t"><thead><tr><th>Category</th><th>Fill type</th><th>Applies?</th><th>Result</th></tr></thead><tbody>${cats}</tbody></table></div></section>
      </div></div>`;
  };

  /* ------------------------------------------------------------------ Data quality */
  V.Quality = function (S) {
    const d = S.data, F = f(), e = F.esc;
    const checks = d.checks.map(c => `<tr><td>${e(c.check)}</td><td>${e(F.ps(c.year))}</td><td>${c.ok ? F.sig('G', 'Passed') : F.sig('R', 'Failed')}</td><td class="xs">${e(c.detail)}</td></tr>`).join('');
    const lf = d.latestFilings || {};
    const fil = ['10-K', '10-Q', '8-K'].filter(k => lf[k]).map(k => `<tr><td>${k}</td><td>${F.date(lf[k].period)}</td><td>${F.date(lf[k].filed)}</td></tr>`).join('');
    const alerts = (d.alerts || []).map(a => `<li>${e(a.text)}</li>`).join('');
    return `<div class="cols even">
      <section class="sheet"><div class="sheet-h"><h3>Data checks</h3><span class="xs mute">A failed check turns every flag using that input Grey (rule C11)</span></div>
        ${checks ? `<table class="t"><thead><tr><th>Check</th><th>Period</th><th>Result</th><th>Detail</th></tr></thead><tbody>${checks}</tbody></table>` : '<div class="empty">No check could run: the inputs were not reported.</div>'}
        ${alerts ? `<div class="sheet-b"><h4>Tag-chain alerts (rule C2)</h4><ul class="sm" style="margin:6px 0 0;padding-left:18px">${alerts}</ul><p class="xs mute">An input has a value in another year but not this one. It is shown as "Not found in filing data", never as a fact about the company.</p></div>` : ''}</section>
      <div class="stack">
        <section class="sheet"><div class="sheet-h"><h3>Data freshness</h3></div><table class="t"><thead><tr><th>Latest</th><th>Period ended</th><th>Filed</th></tr></thead><tbody>${fil}</tbody></table>
          <div class="sheet-b sm">Anchor date (end of Year 3): <b>${F.date(d.anchorDate || d.latestPeriodEnd)}</b><br>Report generated ${F.date(d.generated.slice(0, 10))} in ${d.elapsed}s.
          ${d.discontinuedOps ? '<br>Discontinued operations reported: income and cash-flow figures use continuing operations for all years (rule C5).' : ''}
          <br>Revenue split locked to 10-K accession ${e(d.lock.accession)}, so every user sees the same classification until the next 10-K.</div></section>
        <section class="sheet"><div class="sheet-h"><h3>8-K filings in each window</h3><span class="xs mute">${e(d.textReader || '')}${d.textInputs && d.textInputs !== 'off' ? '; ' + e(d.textInputs) : ''}</span></div>
          ${d.years.map((y, i) => { const ev = (d.events8k || {})[y] || []; return `<div class="sheet-b" style="border-bottom:1px solid var(--rule-2)"><h4>Year ${i + 1}: ${e(d.periods[y].label)}</h4>
            ${ev.length ? `<table class="t"><tbody>${ev.map(x => `<tr><td style="width:110px">${F.date(x.filed)}</td><td>${x.labels.length ? e(x.labels.join(', ')) : '<span class="mute">Exhibits only</span>'}</td><td class="r"><a href="${e(x.url)}" target="_blank" rel="noopener">Open</a></td></tr>`).join('')}</tbody></table>`
              : '<p class="sm mute" style="margin:4px 0 0">No 8-K filed in this window.</p>'}</div>`; }).join('')}</section>
        <section class="sheet"><div class="sheet-h"><h3>Period labels</h3></div><table class="t"><tbody>${d.years.map((y, i) => `<tr><td>Year ${i + 1}</td><td>${e(d.periods[y].label)}${d.periods[y].fiscalYearEnd ? ' (fiscal year-end: the 10-K annual figure)' : ''}</td></tr>`).join('')}</tbody></table></section>
      </div></div>`;
  };

  /* ------------------------------------------------------------------ pages */
  const QUICK = ['AAPL', 'MSFT', 'NVDA', 'AMZN', 'JPM', 'PFE', 'XOM', 'O', 'WMT', 'CAT'];
  V.Home = function (S) {
    const e = f().esc, u = S.user || {}, wl = S.prefs.watchlist || [];
    return `<div class="welcome"><section class="sheet"><div class="sheet-b" style="padding:26px">
      <h2>${u.name ? `Good to see you, ${e(u.name.split(' ')[0])}.` : 'Screen a company'}</h2>
      <p class="mute" style="max-width:62ch">Search any US-listed company above, or start with one of these. The screen reads the company's latest 10-K and 10-Q filings,
        selects the flags for its sub-industries and grades three trailing-twelve-month years.</p>
      <div class="quick">${QUICK.map(t => `<button class="btn" data-open="${t}">${t}</button>`).join('')}</div>
      ${S.error ? `<div class="banner err" style="margin-top:16px">${e(S.error)}</div>` : ''}</div></section>
      <section class="sheet"><div class="sheet-h"><h3>Your watchlist</h3></div>${wl.length ? `<table class="t"><tbody>${wl.slice(0, 8).map(w => `<tr class="click" data-open="${e(w.ticker)}"><td><b>${e(w.ticker)}</b><div class="xs mute">${e(w.name || '')}</div></td><td class="r">${w.score == null ? '—' : w.score}<div class="xs" style="color:${f().bandColor(w.band)}">${e(w.label || '')}</div></td></tr>`).join('')}</tbody></table>`
        : '<div class="empty">Companies you save appear here with their latest score.</div>'}</section></div>`;
  };
  V.Watchlist = function (S) {
    const e = f().esc, wl = S.prefs.watchlist || [];
    return `<section class="sheet"><div class="sheet-h"><h3>Watchlist</h3><span class="xs mute">Saved in this browser. Scores are from the last time you opened each company.</span></div>
      ${wl.length ? `<table class="t"><thead><tr><th>Company</th><th class="r">Year 3 score</th><th>Label</th><th>Period</th><th>Saved</th><th></th></tr></thead><tbody>
      ${wl.map(w => `<tr class="click" data-open="${e(w.ticker)}"><td><b>${e(w.ticker)}</b> <span class="mute">${e(w.name || '')}</span></td><td class="r"><b>${w.score == null ? '—' : w.score}</b></td>
        <td style="color:${f().bandColor(w.band)}">${e(w.label || '')}</td><td>${e(w.period || '')}</td><td>${f().date((w.at || '').slice(0, 10))}</td>
        <td class="r"><button class="btn sm ghost" data-wldel="${e(w.ticker)}">Remove</button></td></tr>`).join('')}</tbody></table>`
        : '<div class="empty">Your watchlist is empty. Open a company and choose "Save to watchlist".</div>'}</section>`;
  };
  V.Method = function (S, L) {
    const s = L.settings, e = f().esc;
    const part = (t, items) => `<section class="sheet"><div class="sheet-h"><h3>${t}</h3></div><div class="sheet-b"><ol style="margin:0;padding-left:20px;display:grid;gap:8px">${items.map(i => `<li>${i}</li>`).join('')}</ol></div></section>`;
    return `<div class="stack" style="max-width:980px">
      <div><h2>How the screen works</h2><p class="mute" style="max-width:70ch">The code follows the rulebook in RedFlag_Industry_Map.xlsx ("How the AI Uses This"). If the code and the sheet disagree, the sheet wins.</p></div>
      ${part('Choosing the flags', ['Revenue line items in the latest 10-K are tagged with a sub-industry and added up by sub-industry.', 'A sub-industry at 20% or more of revenue keeps its own flags; smaller ones still count in the total.',
        'If the largest is in Financials or Real Estate, it is used alone (36 flags).', 'Categories are combined by name across main industries.', 'Sub-industry categories take 3 flags from every kept sub-industry that says Yes; companywide categories take them from the larger one.'])}
      ${part('Time periods', ['Year 3 is the twelve months ending on the latest quarter-end filed; Year 2 and Year 1 end one and two years earlier.', 'Flows: TTM = latest 10-K annual + current year-to-date − prior-year year-to-date. At a fiscal year-end, the 10-K figure.',
        'Balances are read on the end date; averages use five quarter-ends (AVG5, AVG(n) or AVG2).', 'Weighted shares are never added up: the year-to-date figure in that quarter\'s 10-Q.', 'An input published only in the 10-K uses the latest 10-K on or before the year end and is labelled "Includes FYxxxx 10-K data". A quarterly input is never filled this way.'])}
      ${part('Inputs and Grey', ['Tags are tried in a fixed order; the first with a value for the right period wins and is shown on the flag.', 'If no tag has a value, a fallback formula is used and labelled Derived; residuals are labelled Derived (residual).',
        'Event items (restructuring, impairments, acquisitions…) that appeared in the last five years count as 0 in a year they are not reported.', 'Grey reasons are limited to: Not applicable, Not found in filing data, Needs filing text, Starting amount too small, Failed data check, Not enough filings.'])}
      ${part('Grading and score', [`Green ${s.pointsGreen}, Yellow ${s.pointsYellow}, Red ${s.pointsRed} points; Grey gets no points and is left out of the counts.`, 'A Green Year 3 that moved toward Red in both steps, by at least ' + s.trendTrigger + ' of the Yellow band, is shown as Yellow ("Moving toward Red").',
        'Each sub-industry is scored on its own flags and weighted by that year\'s revenue share.', `If a critical [GATE] flag is Red the score is capped at ${s.criticalCap}.`,
        `Below ${Math.round(s.lowConfidence * 100)}% of flags graded the label is Low coverage; otherwise Strong ≥ ${s.bandStrong}, Watch ≥ ${s.bandWatch}, Weak ≥ ${s.bandWeak}, Danger below.`])}
      <section class="sheet"><div class="sheet-h"><h3>Text and event flags</h3></div><div class="scroll" style="max-height:520px"><table class="t"><thead><tr><th>Rule</th><th>Where the screen looks</th><th>Colour</th></tr></thead><tbody>
        ${(L.textRules || []).map(r => `<tr><td><b>${e(r.flag)}</b></td><td class="xs">${e(r.where)}</td><td class="xs">${e(r.colour)}</td></tr>`).join('')}</tbody></table></div></section></div>`;
  };
  V.Library = function (S, L) {
    const e = f().esc, q = S.lib;
    const inds = L.industries, subs = L.subIndustries.filter(s => q.ind === 'ALL' || s.industry === q.ind);
    const rows = L.flags.filter(x => (q.ind === 'ALL' || x.industry === q.ind) && (q.sub === 'ALL' || x.sub === q.sub) && (q.applies === 'ALL' || x.applies === q.applies)
      && (!q.q || `${x.id} ${x.name} ${x.formula}`.toLowerCase().includes(q.q.toLowerCase())));
    const opt = (v, cur, l) => `<option value="${e(v)}" ${v === cur ? 'selected' : ''}>${e(l || v)}</option>`;
    return `<section class="sheet"><div class="sheet-h"><h3>Flag Library</h3><span class="xs mute">${rows.length} of ${L.flags.length} flags from ${e(L.source)}</span></div>
      <div class="sheet-b" style="display:flex;gap:8px;flex-wrap:wrap">
        <select class="input sm" id="lInd" style="max-width:220px" aria-label="Industry">${opt('ALL', q.ind, 'All industries')}${inds.map(i => opt(i, q.ind)).join('')}</select>
        <select class="input sm" id="lSub" style="max-width:300px" aria-label="Sub-industry">${opt('ALL', q.sub, 'All sub-industries')}${subs.map(s => opt(s.id, q.sub, s.id + ' ' + s.name)).join('')}</select>
        <select class="input sm" id="lApplies" style="max-width:160px" aria-label="Applies">${opt('ALL', q.applies, 'Applies: any')}${opt('Yes', q.applies, 'Applies: Yes')}${opt('No', q.applies, 'Applies: No')}</select>
        <input class="input sm" id="lQ" placeholder="Search flags" value="${e(q.q)}" style="max-width:260px"></div>
      <div class="scroll"><table class="t"><thead><tr><th>Flag</th><th>Formula</th><th>Green</th><th>Yellow</th><th>Red</th><th>Period basis</th></tr></thead><tbody>
      ${rows.slice(0, 400).map(x => `<tr><td><b>${e(f().publicName(x.name))}</b><div class="xs mute">${e(x.id)} · ${e(x.catName)} · ${x.applies === 'Yes' ? 'Applies' : 'Does not apply'}</div></td><td class="xs">${e(x.formula || '')}</td>
        <td class="xs">${e(x.g || '')}</td><td class="xs">${e(x.y || '')}</td><td class="xs">${e(x.r || '')}</td><td class="xs">${e(x.basis || '')}</td></tr>`).join('')}</tbody></table>
      ${rows.length > 400 ? '<div class="sheet-b xs mute">Showing the first 400. Narrow the filters to see the rest.</div>' : ''}</div></section>`;
  };
  V.ReportError = function (S) {
    const d = S.data, x = S.reportFlag && d ? d.flags.find(q => q.id === S.reportFlag) : null;
    const txt = `Ticker: ${d ? d.ticker : ''}\nFlag: ${x ? x.id + ' ' + x.name : '(general)'}\nPeriod: ${d && S.year ? f().pl(S.year) : ''}\nWhat looks wrong:\n`;
    return `<div class="modal-bg" id="modalBg"><div class="modal" role="dialog" aria-modal="true" aria-labelledby="mT"><h3 id="mT">Report an error</h3>
      <p class="sm mute" style="margin:0">Describe what looks wrong and, if you can, the filing figure you expected. Copy this and send it to the team; it is checked against the filing and corrected.</p>
      <textarea class="input" id="errText">${f().esc(txt)}</textarea><div style="display:flex;gap:8px;justify-content:flex-end"><button class="btn" id="modalClose">Close</button><button class="btn primary" id="errCopy">Copy report</button></div></div></div>`;
  };
})();
