/* Executive summary — 4 bullets built only from the graded results, worded per the Public Wording sheet
   (signals and screens, never accusations; Grey = not assessable from the filing). Same inputs → same text. */
(function () {
  window.RF_SUMMARY = function (d, year) {
    const f = window.RF_FMT, ys = d.years, y1 = ys[0], y3 = ys[ys.length - 1];
    const sc = d.scores[year], s1 = d.scores[y1], s3 = d.scores[y3];
    const kept = d.selection.kept.map(k => `${k.sub} ${d.subNames[k.sub]} (${(k.share * 100).toFixed(0)}%)`).join(' + ');
    const fmtS = s => s.final == null ? '—' : Math.round(s.final);
    const trend = (s1.final != null && s3.final != null) ? ` Year-1 to Year-3 change: ${s3.final - s1.final >= 0 ? '+' : '−'}${Math.abs(Math.round(s3.final - s1.final))}.` : '';
    const b1 = (sc.held ? `<b>Health score for ${window.RF_FMT.pl(year)}: calculating</b> — given once every text and event flag has been read. ${sc.graded} of ${sc.selected + (sc.counts.PENDING || 0)} flags graded so far` : `<b>Health score ${fmtS(sc)} (${sc.band || 'not scorable'}) for ${window.RF_FMT.pl(year)}.</b> ${sc.graded} of ${sc.selected} flags graded`) +
      `${sc.lowConfidence ? ' (<b>Low coverage</b>)' : ''}${sc.capApplied ? `; capped at ${d.settings.criticalCap} because a critical control flag is Red` : ''}. ` +
      `Screen built for ${kept}.${trend}`;
    const T = d.table, v = (k, y) => T[k] && T[k].values[y] ? T[k].values[y].value : null;
    let b2 = '<b>Cash conversion:</b> operating cash flow or net income not available.';
    if (v('cfo', year) != null && v('ni', year)) {
      const c = v('cfo', year) / v('ni', year), c1 = v('cfo', y1) != null && v('ni', y1) ? v('cfo', y1) / v('ni', y1) : null;
      const fcf = v('capex', year) != null ? v('cfo', year) - v('capex', year) : null;
      b2 = `<b>Cash conversion:</b> operating cash flow was ${c.toFixed(2)}x net income in ${window.RF_FMT.pl(year)}${c1 != null && year !== y1 ? ` (${c1.toFixed(2)}x in ${window.RF_FMT.pl(y1)})` : ''}` +
        `${fcf != null ? `; free cash flow (operating cash flow − capex) ${f.money(fcf)}` : ''}.`;
    }
    const hits = f.dedupeSignals(d.flags.filter(x => ['R', 'Y'].includes(x.results[year].status)), year).sort((a, b) => (a.results[year].status === 'R' ? 0 : 1) - (b.results[year].status === 'R' ? 0 : 1));
    const b3 = hits.length ? `<b>Signals:</b> ${hits.slice(0, 4).map(h => `${f.publicName(h.name)} (${h.results[year].status === 'R' ? 'Red' : 'Yellow'}${h.results[year].value != null ? ', ' + f.val(h.results[year].value, h.results[year].unit) : ''})`).join('; ')}${hits.length > 4 ? `; and ${hits.length - 4} more` : ''}.`
      : '<b>Signals:</b> no flag crossed a Yellow or Red default threshold.';
    const greys = d.flags.filter(x => x.results[year].status === 'GREY');
    const failed = d.checks.filter(c => !c.ok && c.year === year);
    const lf = d.latestFilings || {};
    const b4 = `<b>Sources:</b> SEC EDGAR XBRL from 10-K, 10-Q and 8-K filings (latest 10-K filed ${d.filed}${lf['10-Q'] ? `, latest 10-Q filed ${lf['10-Q'].filed}` : ''}); Year 1–3 are trailing-twelve-month periods; ${greys.length} ${greys.length === 1 ? 'flag' : 'flags'} not assessable from the filing` +
      `${failed.length ? `; ${failed.length} data check(s) failed` : '; all data checks passed'}${d.discontinuedOps ? '; continuing-operations basis (discontinued operations reported)' : ''}.`;
    return [b1, b2, b3, b4];
  };
})();
