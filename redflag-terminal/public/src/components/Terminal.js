/* Financial-terminal layout pieces: company bar, tab bar, KPI strip, score trend, signal heatmap, top signals, financial charts.
   Charts are plain SVG (no external libraries) so they render anywhere. */
(function () {
  const F = () => window.RF_FMT;
  const T = (d, k, y) => (d.table[k] && d.table[k].values[y]) ? d.table[k].values[y].value : null;
  const div = (a, b) => (a == null || b == null || b === 0) ? null : a / b;

  /* ---------- derived metrics for KPIs and charts (from the same TTM inputs the flags use) ---------- */
  const M = {
    rev: (d, y) => T(d, 'rev', y),
    gm: (d, y) => { const r = div(T(d, 'gp', y), T(d, 'rev', y)); return r == null ? null : r * 100; },
    om: (d, y) => { const r = div(T(d, 'ebit', y), T(d, 'rev', y)); return r == null ? null : r * 100; },
    nm: (d, y) => { const r = div(T(d, 'ni', y), T(d, 'rev', y)); return r == null ? null : r * 100; },
    fcf: (d, y) => T(d, 'cfo', y) != null && T(d, 'capex', y) != null ? T(d, 'cfo', y) - T(d, 'capex', y) : null,
    conv: (d, y) => T(d, 'ni', y) > 0 ? div(T(d, 'cfo', y), T(d, 'ni', y)) : null,
    nde: (d, y) => { const debt = (T(d, 'ltd', y) || 0) + (T(d, 'stb', y) || 0); const e = T(d, 'ebit', y) != null && T(d, 'da', y) != null ? T(d, 'ebit', y) + T(d, 'da', y) : null;
      if (T(d, 'cash', y) == null || !e || e <= 0) return null; return (debt - T(d, 'cash', y) - (T(d, 'sti', y) || 0)) / e; },
    dil: (d, y) => T(d, 'dil', y),
  };
  const yoy = (d, fn, y) => { const a = fn(d, y), b = fn(d, y - 1); return a != null && b ? (a / b - 1) * 100 : null; };
  const chg = (d, fn, y) => { const a = fn(d, y), b = fn(d, y - 1); return a != null && b != null ? a - b : null; };

  function spark(vals, w = 96, h = 26, color) {
    const pts = vals.map((v, i) => [i, v]).filter(p => p[1] != null && isFinite(p[1]));
    if (pts.length < 2) return `<svg width="${w}" height="${h}"></svg>`;
    const ys = pts.map(p => p[1]), lo = Math.min(...ys), hi = Math.max(...ys), rng = hi - lo || 1, n = vals.length - 1 || 1;
    const xy = pts.map(([i, v]) => [i / n * (w - 4) + 2, h - 3 - (v - lo) / rng * (h - 6)]);
    const c = color || (ys[ys.length - 1] >= ys[0] ? '#10B981' : '#EF4444');
    return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}"><polyline fill="none" stroke="${c}" stroke-width="1.8" points="${xy.map(p => p.join(',')).join(' ')}"/>
      <circle cx="${xy[xy.length - 1][0]}" cy="${xy[xy.length - 1][1]}" r="2.4" fill="${c}"/></svg>`;
  }

  window.RFC.CompanyBar = function (S) {
    const d = S.data, f = F(), q = d.quote, y3 = d.years[d.years.length - 1], s = d.scores[S.year];
    const price = q && q.price != null ? `<div class="cb-price"><span class="p">$${q.price.toFixed(2)}</span>
      ${q.change != null ? `<span class="${q.change >= 0 ? 'tc-g' : 'tc-r'}">${q.change >= 0 ? '▲' : '▼'} ${Math.abs(q.change).toFixed(2)} (${Math.abs(q.changePct).toFixed(2)}%)</span>` : ''}</div>` : '';
    return `<div class="cobar card">
      <div class="cb-id"><div class="cb-tk">${f.esc(d.ticker)}<span class="ex">${f.esc(d.exchange || '')}</span></div><div class="cb-name">${f.esc(d.name)}</div></div>
      ${price}
      <div class="cb-stats">
        <div><label>Market cap</label><b>${q && q.marketCap ? f.big(q.marketCap) : '—'}</b></div>
        <div><label>Revenue (${f.pl(y3)})</label><b>${f.money(M.rev(d, y3))}</b></div>
        <div><label>Screen</label><b>${d.selection.kept.map(k => k.sub).join(' + ')}</b></div>
        <div><label>Latest 10-Q / 10-K</label><b>${f.esc((d.latestFilings && d.latestFilings['10-Q'] ? d.latestFilings['10-Q'].filed : '—'))} / ${f.esc(d.filed)}</b></div>
      </div>
      <div class="cb-score" title="Health score for ${f.pl(S.year)}">
        <div class="ring-sm" style="--v:${s.final == null ? 0 : s.final};--c:${f.labelColor(s.label)}"><span>${s.final == null ? '—' : Math.round(s.final)}</span></div>
        <div><div class="lab lab-${s.label}">${(s.label || 'Not scorable').toUpperCase()}</div><div class="xs mute">${f.pl(S.year)} · ${s.graded}/${s.selected} graded${s.lowConfidence ? ' · low confidence' : ''}</div></div>
      </div></div>`;
  };

  const TABS = [['overview', 'Overview'], ['flags', 'Red flags'], ['financials', 'Financials'], ['classification', 'Classification & score'], ['quality', 'Data quality']];
  window.RFC.Tabs = function (S) {
    const d = S.data, y = S.year;
    const r = d.flags.filter(x => x.results[y].status === 'R').length, yl = d.flags.filter(x => x.results[y].status === 'Y').length;
    const failed = d.checks.filter(c => !c.ok).length;
    return `<div class="tabsbar">${TABS.map(([k, l]) => `<button class="${S.tab === k ? 'on' : ''}" data-tab="${k}">${l}
      ${k === 'flags' ? `<span class="badge r">${r}</span><span class="badge y">${yl}</span>` : ''}${k === 'quality' && failed ? `<span class="badge r">${failed}</span>` : ''}</button>`).join('')}
      <span class="spacer"></span><div class="yearsw">${d.years.map((yy, i) => `<button class="${yy === S.year ? 'on' : ''}" data-year="${yy}">Y${i + 1} · ${F().pl(yy)}</button>`).join('')}</div></div>`;
  };

  window.RFC.Kpis = function (S) {
    const d = S.data, f = F(), y = S.year, all = d.allYears;
    const card = (label, val, delta, series, note) => `<div class="kpi" title="Change shown vs the same TTM period a year earlier"><div class="kl">${label}</div><div class="kv">${val}</div>
      <div class="kd">${delta || '&nbsp;'}</div><div class="ks">${spark(series)}</div>${note ? `<div class="kn">${note}</div>` : ''}</div>`;
    const dl = (v, unit, good = 1) => v == null ? '' : `<span class="${(v * good) >= 0 ? 'tc-g' : 'tc-r'}">${v >= 0 ? '▲' : '▼'} ${f.val(Math.abs(v), unit).replace(/^\+/, '')}</span> `;
    return `<div class="kpis">
      ${card('Revenue (TTM)', f.money(M.rev(d, y)), dl(yoy(d, M.rev, y), '%'), all.map(yy => M.rev(d, yy)))}
      ${card('Gross margin', f.val(M.gm(d, y), '%'), dl(chg(d, M.gm, y), 'pp'), all.map(yy => M.gm(d, yy)))}
      ${card('Operating margin', f.val(M.om(d, y), '%'), dl(chg(d, M.om, y), 'pp'), all.map(yy => M.om(d, yy)))}
      ${card('Free cash flow', f.money(M.fcf(d, y)), dl(yoy(d, M.fcf, y), '%'), all.map(yy => M.fcf(d, yy)), 'Operating cash flow − capex')}
      ${card('Cash conversion', M.conv(d, y) == null ? '—' : f.val(M.conv(d, y), 'x'), dl(chg(d, M.conv, y), 'x'), all.map(yy => M.conv(d, yy)), 'Operating cash flow ÷ net income')}
      ${card('Net debt / EBITDA', M.nde(d, y) == null ? '—' : f.val(M.nde(d, y), 'x'), dl(chg(d, M.nde, y), 'x', -1), all.map(yy => M.nde(d, yy)))}
      ${card('Diluted shares', T(d, 'dil', y) == null ? '—' : (T(d, 'dil', y) / 1000).toFixed(2) + 'B', dl(yoy(d, M.dil, y), '%', -1), all.map(yy => M.dil(d, yy)))}
    </div>`;
  };

  window.RFC.ScoreTrend = function (S) {
    const d = S.data, f = F(), W = 520, H = 200, pad = { l: 34, r: 60, t: 26, b: 30 };
    const ys = d.years, xs = i => pad.l + i * (W - pad.l - pad.r) / Math.max(1, ys.length - 1), yv = v => pad.t + (100 - v) / 100 * (H - pad.t - pad.b);
    const bands = [[80, 100, 'rgba(16,185,129,.08)', 'Strong'], [60, 80, 'rgba(245,158,11,.07)', 'Watch'], [40, 60, 'rgba(251,146,60,.07)', 'Weak'], [0, 40, 'rgba(239,68,68,.08)', 'Danger']];
    const pts = ys.map((y, i) => [xs(i), d.scores[y].final == null ? null : yv(d.scores[y].final), d.scores[y]]);
    const line = pts.filter(p => p[1] != null).map(p => p[0] + ',' + p[1]).join(' ');
    const svg = `<svg viewBox="0 0 ${W} ${H}" width="100%" preserveAspectRatio="none" style="max-height:220px">
      ${bands.map(([lo, hi, c, l]) => `<rect x="${pad.l}" y="${yv(hi)}" width="${W - pad.l - pad.r}" height="${yv(lo) - yv(hi)}" fill="${c}"/><text x="${W - pad.r + 6}" y="${(yv(hi) + yv(lo)) / 2 + 3}" font-size="10" fill="#64748B">${l}</text>`).join('')}
      ${[0, 40, 60, 80, 100].map(v => `<text x="${pad.l - 6}" y="${yv(v) + 3}" text-anchor="end" font-size="10" fill="#64748B">${v}</text>`).join('')}
      <polyline fill="none" stroke="#E6E9EF" stroke-width="2" points="${line}"/>
      ${pts.map((p, i) => p[1] == null ? '' : `<circle cx="${p[0]}" cy="${p[1]}" r="${ys[i] === S.year ? 6 : 4.5}" fill="${f.labelColor(p[2].label)}" stroke="#0F131C" stroke-width="2"/>
        <text x="${p[0]}" y="${p[1] - 10}" text-anchor="middle" font-size="12" font-weight="700" fill="#E6E9EF">${Math.round(p[2].final)}</text>`).join('')}
      ${ys.map((y, i) => `<text x="${xs(i)}" y="${H - 8}" text-anchor="${i === 0 ? 'start' : i === ys.length - 1 ? 'end' : 'middle'}" font-size="10.5" fill="#A7B0C0">Y${i + 1} · ${f.pl(y)}</text>`).join('')}
    </svg>`;
    const s = d.scores[S.year];
    return `<div class="card mod"><div class="mod-h"><h3>Health score trend</h3><span class="sub">share of selected flags inside default thresholds — not a rating</span></div>${svg}
      <div class="score-foot">${ys.map((y, i) => { const q = d.scores[y], n = q.counts;
        return `<div class="${y === S.year ? 'on' : ''}" data-year="${y}"><b style="color:${f.labelColor(q.label)}">${q.final == null ? '—' : Math.round(q.final)}</b> <span class="xs mute">Y${i + 1}</span>
          <div class="mini">${['R', 'Y', 'G', 'GREY'].map(k => `<span class="tc-${k === 'GREY' ? 'na' : k.toLowerCase()}">${n[k] || 0}${k === 'GREY' ? ' grey' : k}</span>`).join(' ')}</div>
          ${q.capApplied ? `<div class="xs tc-r">capped at ${d.settings.criticalCap}</div>` : ''}${q.lowConfidence ? '<div class="xs tc-y">low confidence</div>' : ''}</div>`; }).join('')}</div>
      ${s.capApplied ? `<div class="notes"><div>A critical control flag is Red in ${f.pl(S.year)}, so the score is capped at ${d.settings.criticalCap} (raw ${Math.round(s.raw)}).</div></div>` : ''}</div>`;
  };

  window.RFC.Heatmap = function (S) {
    const d = S.data, f = F(), cats = [...new Set(d.flags.map(x => x.catDisplay))];
    const worst = list => list.some(x => x === 'R') ? 'R' : list.some(x => x === 'Y') ? 'Y' : list.some(x => x === 'G') ? 'G' : 'GREY';
    return `<div class="card mod"><div class="mod-h"><h3>Signal map</h3><span class="sub">worst signal per category and year · click a cell to open those flags</span></div>
      <table class="heat"><thead><tr><th>Category</th>${d.years.map((y, i) => `<th>Y${i + 1}<div class="xs mute">${f.pl(y)}</div></th>`).join('')}</tr></thead><tbody>
      ${cats.map(c => { const fl = d.flags.filter(x => x.catDisplay === c);
        return `<tr><td>${f.esc(c)}</td>${d.years.map(y => { const st = fl.map(x => x.results[y].status), w = worst(st);
          const n = k => st.filter(s => s === k).length;
          return `<td><button class="hc h-${w}" data-heat="${f.esc(c)}|${y}" title="${n('R')} red · ${n('Y')} yellow · ${n('G')} green · ${n('GREY')} grey">${n('R') ? n('R') + 'R ' : ''}${n('Y') ? n('Y') + 'Y ' : ''}${n('G') ? n('G') + 'G' : ''}${!n('R') && !n('Y') && !n('G') ? 'grey' : ''}</button></td>`; }).join('')}</tr>`; }).join('')}
      </tbody></table></div>`;
  };

  window.RFC.TopSignals = function (S) {
    const d = S.data, f = F(), y = S.year;
    const list = d.flags.filter(x => ['R', 'Y'].includes(x.results[y].status)).sort((a, b) => (a.results[y].status === 'R' ? 0 : 1) - (b.results[y].status === 'R' ? 0 : 1) || (b.gate - a.gate));
    return `<div class="card mod"><div class="mod-h"><h3>Signals to review · ${f.pl(y)}</h3><span class="sub">Red first · click for figures and source</span>
      <div class="right"><button class="btn ghost" data-tab="flags">All flags →</button></div></div>
      ${list.length ? list.slice(0, 8).map(x => { const r = x.results[y];
        return `<div class="sig" data-flag="${x.id}"><span class="pill ${r.status === 'R' ? 'st-r' : 'st-y'}">${r.status === 'R' ? 'RED' : 'YELLOW'}</span>
          <div class="sn"><b>${f.esc(f.publicName(x.name))}</b>${x.gate ? ' <span class="tag gate">critical</span>' : ''}<div class="xs mute">${f.esc(x.catDisplay)} · ${x.sub}</div></div>
          <div class="sv mono">${r.value != null ? f.esc(f.val(r.value, r.unit)) : ''}</div></div>`; }).join('') + (list.length > 8 ? `<div class="xs mute" style="padding:8px 4px">+ ${list.length - 8} more in Red flags</div>` : '')
        : '<div class="empty">No flag crossed a Yellow or Red default threshold in this period.</div>'}</div>`;
  };

  /* ---------- Financials tab charts ---------- */
  function bars(series, labels, opts = {}) {
    const W = 560, H = 220, pad = { l: 56, r: 40, t: 14, b: 30 };
    const all = series.flatMap(s => s.vals).filter(v => v != null);
    const hi = Math.max(0, ...all), lo = Math.min(0, ...all), rng = (hi - lo) || 1;
    const yv = v => pad.t + (hi - v) / rng * (H - pad.t - pad.b);
    const gw = (W - pad.l - pad.r) / labels.length, bw = Math.min(26, (gw - 10) / series.length);
    let out = `<svg viewBox="0 0 ${W} ${H}" width="100%" style="max-height:240px">`;
    [hi, (hi + lo) / 2, lo].forEach(v => { out += `<line x1="${pad.l}" x2="${W - pad.r}" y1="${yv(v)}" y2="${yv(v)}" stroke="rgba(255,255,255,.06)"/><text x="${pad.l - 6}" y="${yv(v) + 3}" text-anchor="end" font-size="10" fill="#64748B">${F().money(v)}</text>`; });
    labels.forEach((l, i) => {
      series.forEach((s, j) => { const v = s.vals[i]; if (v == null) return; const x = pad.l + i * gw + (gw - bw * series.length) / 2 + j * bw;
        out += `<rect x="${x}" y="${Math.min(yv(v), yv(0))}" width="${bw - 3}" height="${Math.abs(yv(v) - yv(0))}" rx="2" fill="${s.color}"><title>${s.name} ${l}: ${F().money(v)}</title></rect>`; });
      out += `<text x="${pad.l + i * gw + gw / 2}" y="${H - 10}" text-anchor="middle" font-size="10" fill="#A7B0C0">${l}</text>`;
    });
    if (opts.line) { const L = opts.line, lh = Math.max(...L.vals.filter(v => v != null), 1), ll = Math.min(0, ...L.vals.filter(v => v != null));
      const ly = v => pad.t + (lh - v) / ((lh - ll) || 1) * (H - pad.t - pad.b);
      const pts = L.vals.map((v, i) => v == null ? null : [pad.l + i * gw + gw / 2, ly(v)]).filter(Boolean);
      out += `<polyline fill="none" stroke="${L.color}" stroke-width="2" points="${pts.map(p => p.join(',')).join(' ')}"/>` + pts.map((p, i) => `<circle cx="${p[0]}" cy="${p[1]}" r="3" fill="${L.color}"/>`).join('');
      out += `<text x="${W - pad.r + 4}" y="${ly(lh) + 4}" font-size="10" fill="${L.color}">${lh.toFixed(0)}%</text>`; }
    out += '</svg>';
    return out + `<div class="legend">${series.map(s => `<span><i style="background:${s.color}"></i>${s.name}</span>`).join('')}${opts.line ? `<span><i style="background:${opts.line.color}"></i>${opts.line.name} (right axis)</span>` : ''}</div>`;
  }
  window.RFC.FinCharts = function (S) {
    const d = S.data, ys = d.allYears, labels = ys.map(y => F().pl(y));
    const g = k => ys.map(y => T(d, k, y));
    return `<div class="grid g-2">
      <div class="card mod"><div class="mod-h"><h3>Revenue & profit (TTM)</h3></div>${bars([{ name: 'Revenue', vals: g('rev'), color: '#3B82F6' }, { name: 'Operating income', vals: g('ebit'), color: '#8B5CF6' }, { name: 'Net income', vals: g('ni'), color: '#14B8A6' }], labels, { line: { name: 'Gross margin', vals: ys.map(y => M.gm(d, y)), color: '#F59E0B' } })}</div>
      <div class="card mod"><div class="mod-h"><h3>Cash generation (TTM)</h3></div>${bars([{ name: 'Operating cash flow', vals: g('cfo'), color: '#10B981' }, { name: 'Net income', vals: g('ni'), color: '#14B8A6' }, { name: 'Free cash flow', vals: ys.map(y => M.fcf(d, y)), color: '#3B82F6' }, { name: 'Buybacks + dividends', vals: ys.map(y => (T(d, 'buyb', y) || 0) + (T(d, 'div', y) || 0) || null), color: '#EF4444' }], labels)}</div>
    </div>`;
  };
  window.RF_METRICS = M;
})();
