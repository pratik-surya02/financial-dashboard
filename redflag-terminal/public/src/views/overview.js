/* Overview tab: signals for the selected year, category × year table, executive summary, Grey breakdown, live chart. */
(function () {
  const V = window.RFV = window.RFV || {};
  const f = () => window.RF_FMT;

  V.Overview = function (S) {
    const d = S.data, F = f(), e = F.esc, y = S.year;
    const hits = F.dedupeSignals(d.flags.filter(x => ['R', 'Y'].includes(x.results[y].status)), y)
      .sort((a, b) => (a.results[y].status === 'R' ? 0 : 1) - (b.results[y].status === 'R' ? 0 : 1) || a.catOrder - b.catOrder);
    const sigs = hits.length ? `<div class="siglist">${hits.slice(0, 12).map(x => {
      const r = x.results[y];
      return `<button data-flag="${x.id}"><span>${F.sig(r.status)}</span><span class="nm">${e(F.publicName(x.name))}</span><span class="cell-val">${r.value != null ? F.val(r.value, r.unit) : ''}</span>
        <span class="ds">${e(x.catDisplay)}, from ${e((x.subs || [x.sub]).join(' and '))}. ${r.trend ? e(r.trend) : `${r.status === 'R' ? 'Red' : 'Yellow'} limit ${e(r.status === 'R' ? x.r : x.y)}.`}</span></button>`;
    }).join('')}</div>${hits.length > 12 ? `<div class="sheet-b"><button class="btn sm" data-tab="flags" data-preset="RY">Show all ${hits.length} signals</button></div>` : ''}`
      : `<div class="empty">No flag crossed a Yellow or Red default threshold in ${e(F.pl(y))}.</div>`;

    const cats = [...new Map(d.flags.map(x => [x.catDisplay, x.catOrder])).entries()].sort((a, b) => a[1] - b[1]);
    const heat = `<table class="t heat"><thead><tr><th>Category</th>${d.years.map((yy, i) => `<th class="r">Year ${i + 1}</th>`).join('')}</tr></thead><tbody>
      ${cats.map(([c]) => `<tr class="click" data-cat="${e(c)}"><td>${e(c)}</td>${d.years.map(yy => {
        const st = d.flags.filter(x => x.catDisplay === c).map(x => x.results[yy].status);
        const order = { R: 0, Y: 1, G: 2, GREY: 3, NA: 4, PENDING: 5 };
        return `<td class="r"><span class="hc" aria-label="${st.map(s => F.WORD[s]).join(', ')}">${st.sort((a, b) => order[a] - order[b]).map(s => `<span class="${s}"></span>`).join('')}</span></td>`;
      }).join('')}</tr>`).join('')}</tbody></table>`;

    const gr = d.scores[y].greyReasons || {};
    const greys = Object.entries(gr).sort((a, b) => b[1] - a[1]);
    const summary = window.RF_SUMMARY(d, y);
    return `<div class="cols">
      <div class="stack">
        <section class="sheet"><div class="sheet-h"><h3>Signals in ${e(F.pl(y))}</h3><span class="xs mute">${hits.filter(h => h.results[y].status === 'R').length} Red, ${hits.filter(h => h.results[y].status === 'Y').length} Yellow</span></div>${sigs}</section>
        <section class="sheet"><div class="sheet-h"><h3>Categories by year</h3><span class="xs mute">One square per flag. Select a row to see its flags.</span></div><div style="overflow-x:auto">${heat}</div></section>
      </div>
      <div class="stack">
        <section class="sheet"><div class="sheet-h"><h3>Summary</h3></div><div class="sheet-b"><ul style="margin:0;padding-left:18px;display:grid;gap:8px">${summary.map(b => `<li>${b}</li>`).join('')}</ul></div></section>
        <section class="sheet"><div class="sheet-h"><h3>Not assessable from the filing</h3><span class="xs mute">${d.scores[y].counts.GREY} Grey in this year</span></div>
          ${greys.length ? `<table class="t"><tbody>${greys.map(([k, n]) => `<tr class="click" data-greyreason="${e(k)}"><td>${e(k)}</td><td class="r"><b>${n}</b></td></tr>` +
            d.flags.filter(x => x.results[y].status === 'GREY' && (F.GREY_REASON[x.results[y].reason] || 'Other') === k).map(x => {
              const r = x.results[y];
              return `<tr class="click" data-flag="${x.id}"><td colspan="2" class="xs" style="padding-left:22px"><b>${e(F.publicName(x.name))}</b> <span class="mute">(${e(x.sub)})</span><br>
                <span class="mute">Missing: ${e(r.input || (r.gap && r.gap.input) || 'see flag')}${r.gap && r.gap.places ? ` — checked ${e(r.gap.places.slice(0, 3).join('; '))}` : ''}</span></td></tr>`;
            }).join('')).join('')}</tbody></table>
          <div class="sheet-b xs mute">Grey flags get no points and do not lower the score. Each one lists the input that was missing.</div>` : '<div class="empty">Every selected flag was graded.</div>'}</section>
        <section class="sheet"><div class="sheet-h"><h3>Share price</h3><a class="xs" href="https://finance.yahoo.com/quote/${encodeURIComponent(d.ticker)}" target="_blank" rel="noopener">Open on Yahoo Finance</a></div>
          <div class="sheet-b"><div id="tv-chart"></div></div></section>
      </div></div>`;
  };
})();
