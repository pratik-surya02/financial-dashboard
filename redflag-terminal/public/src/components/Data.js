/* Data checks (input rule 7) and the statements table with Derived markers. */
(function () {
  const F = () => window.RF_FMT;
  const GROUPS = {
    'Income statement': ['rev', 'cogs', 'gp', 'sga', 'rnd', 'ebit', 'intexp', 'nonop', 'pretax', 'tax', 'ni', 'eps', 'dil'],
    'Balance sheet': ['cash', 'sti', 'ar', 'inv', 'ca', 'ppe', 'goodwill', 'intang', 'ta', 'cl', 'ap', 'ltd', 'tl', 'eq'],
    'Cash flow': ['cfo', 'capex', 'da', 'sbc', 'buyb', 'div', 'acq']
  };

  window.RFC.Checks = function (S) {
    const d = S.data, f = F();
    const derived = Object.entries(d.table).flatMap(([k, row]) => Object.entries(row.values).filter(([y, v]) => v.derived && d.years.includes(+y)).map(([y]) => `${row.label} ${window.RF_FMT.pl(y)}`));
    const byYear = d.years.map(y => [y, d.checks.filter(c => c.year === y)]);
    return `<div class="card mod"><div class="mod-h"><h3>Data checks</h3><span class="sub">a failed check turns every flag using that input Grey</span></div>
      <table class="t"><thead><tr><th>Check</th>${d.years.map(y => `<th>${window.RF_FMT.pl(y)}</th>`).join('')}</tr></thead><tbody>
      ${[...new Set(d.checks.map(c => c.check))].map(name => `<tr><td class="small">${f.esc(name)}</td>${byYear.map(([y, list]) => {
        const c = list.find(q => q.check === name);
        return `<td title="${c ? f.esc(c.detail) : 'Not run (inputs not reported)'}">${c ? (c.ok ? '<span class="pill st-g">PASS</span>' : '<span class="pill st-r">FAIL</span>') : '<span class="mute xs">not run</span>'}</td>`; }).join('')}</tr>`).join('')}
      </tbody></table>
      <div class="notes">${derived.length ? `<div><span class="tag drv">Derived</span> No tag had a value, so the fallback formula was used: ${f.esc(derived.join(', '))}.</div>` : '<div>Every core figure came from a reported XBRL tag (no Derived values).</div>'}
        <div>Year 1–3 are trailing-twelve-month periods to the latest quarter (10-Q / 10-K); flows are the sum of the last four quarters; the latest filing wins when a figure is reported more than once${d.discontinuedOps ? '; continuing-operations figures used because discontinued operations were reported' : ''}.</div></div></div>`;
  };

  window.RFC.Freshness = function (S) {
    const d = S.data, f = F(), y = d.years[d.years.length - 1], s = d.scores[y];
    const greys = {}; d.flags.forEach(x => { const r = x.results[y]; if (r.status === 'GREY') greys[r.reason] = (greys[r.reason] || 0) + 1; });
    return `<div class="card mod"><div class="mod-h"><h3>Data freshness & coverage</h3><span class="sub">re-run after each new 10-K</span></div>
      <div class="kv"><div>Latest period</div><div>${f.esc(d.periods[y] ? d.periods[y].label : '')} (period end ${f.esc(d.latestPeriodEnd || '')})</div>
        <div>Latest filings</div><div>${Object.entries(d.latestFilings || {}).map(([k, v]) => `${k} filed ${f.esc(v.filed)}`).join(' · ')}</div>
        <div>Report generated</div><div>${f.esc(d.generated.replace('T', ' '))} UTC (${d.elapsed}s)</div>
        <div>Revenue split locked</div><div>${f.esc(d.lock.accession)}${d.lock.cached ? ' · cached' : ' · new'}</div>
        <div>Coverage ${window.RF_FMT.pl(y)}</div><div>${s.graded} of ${s.selected} graded (${Math.round(s.coverage * 100)}%)${s.lowConfidence ? ' — low confidence' : ''}</div>
        <div>Grey ${window.RF_FMT.pl(y)}</div><div>${Object.entries(greys).map(([k, n]) => `${n} ${f.esc(f.GREY_REASON[k] || k)}`).join(' · ') || 'none'}</div>
        <div>Thresholds</div><div>Default thresholds from the Flag Library</div></div></div>`;
  };

  window.RFC.Statements = function (S) {
    const d = S.data, f = F(), tab = S.stmtTab || 'Income statement';
    const ys = d.allYears;
    const rows = GROUPS[tab].map(k => {
      const row = d.table[k]; if (!row) return '';
      return `<tr><td>${f.esc(row.label)}</td>${ys.map(y => { const v = row.values[y];
        return `<td class="num ${d.years.includes(y) ? '' : 'mute'}">${v ? f.esc(f.input(v.value, row.unit)) + (v.derived ? ' <span class="tag drv" title="Derived from fallback formula">D</span>' : '') + (v.stale ? ' <span class="tag" title="' + f.esc(v.method) + '">E</span>' : '') : '—'}</td>`; }).join('')}</tr>`;
    }).join('');
    return `<div class="card mod"><div class="mod-h"><h3>Financial statements (trailing twelve months)</h3><span class="sub">flows = sum of last 4 quarters from 10-K / 10-Q · balances at period end · greyed columns are base periods for year-on-year changes</span>
      <div class="right">${Object.keys(GROUPS).map(t => `<button class="chip ${t === tab ? 'on' : ''}" data-stmt="${t}">${t}</button>`).join('')}</div></div>
      <div style="overflow-x:auto"><table class="t"><thead><tr><th>Line</th>${ys.map(y => `<th class="num">${window.RF_FMT.pl(y)}</th>`).join('')}</tr></thead><tbody>${rows}</tbody></table></div>
      <div class="xs mute" style="margin-top:6px">$ millions unless shown. D = Derived (no reported tag; fallback formula used). E = earlier balance (none reported at that quarter-end).</div></div>`;
  };
})();
