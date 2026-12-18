/* App chrome: top bar, user menu, company header, ledger strip (three-year scores) and tabs. */
(function () {
  const V = window.RFV = window.RFV || {};
  const f = () => window.RF_FMT;
  const ICON_SEARCH = '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#8FA0B6" stroke-width="2.2" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>';

  V.Top = function (S) {
    const e = f().esc, u = S.user || {};
    const nav = [['home', 'Home'], ['dashboard', 'Company'], ['watchlist', 'Watchlist'], ['method', 'How it works'], ['library', 'Flag Library']];
    return `<header class="top"><div class="top-in">
      <div class="brand"><span class="mark" aria-hidden="true"></span><span>RedFlag Terminal</span></div>
      <div class="search" role="search">${ICON_SEARCH}
        <label class="sr" for="q">Search ticker or company</label>
        <input id="q" placeholder="Ticker or company, e.g. MSFT" aria-label="Search a ticker or company" autocomplete="off" spellcheck="false" value="${e(S.query || '')}">
        <div class="suggest hidden" id="suggest" role="listbox"></div></div>
      <nav aria-label="Main">${nav.map(([k, l]) => `<button data-nav="${k}" ${S.view === k ? 'aria-current="page"' : ''} ${k === 'dashboard' && !S.data ? 'disabled' : ''}>${l}</button>`).join('')}</nav>
      <div class="who"><button id="whoBtn" aria-haspopup="true" aria-expanded="${!!S.menu}">${u.email ? `<span class="avatar">${e(f().initials(u.name))}</span><span class="sm">${e((u.name || '').split(' ')[0])}</span>` : '<span class="sm">Menu</span>'}</button>
        ${S.menu ? `<div class="menu" role="menu">${u.email ? `<div class="mh"><b>${e(u.name)}</b><div class="xs mute">${e(u.email)}</div></div>` : ''}
          <button data-nav="watchlist" role="menuitem">Watchlist</button><button id="exportBtn" role="menuitem" ${S.data ? '' : 'disabled'}>Download PDF report</button>
          <button id="clearThr" role="menuitem">Reset all custom thresholds</button>${u.email ? '<button id="logout" role="menuitem">Log out</button>' : ''}</div>` : ''}</div>
    </div></header>`;
  };

  V.Loading = function (t, step) {
    const steps = ['Reading SEC EDGAR XBRL data (10-K and 10-Q figures)', 'Splitting revenue by sub-industry and applying the 20% gate',
      'Building Year 1–3 TTM figures and running the data checks', 'Grading the calculated flags', 'Opening the report (filing text is read next, in the background)'];
    return `<div class="loading" role="status" aria-live="polite"><div class="box"><h3>Screening ${f().esc(t)}</h3>
      <ul class="steps">${steps.map((s, i) => `<li class="${i < step ? 'done' : i === step ? 'on' : ''}">${s}</li>`).join('')}</ul>
      <p class="xs mute" style="margin:12px 0 0">The figures usually appear in 5 to 30 seconds. Text and event flags fill in afterwards while you read.</p></div></div>`;
  };

  V.Footer = () => `<footer class="footer">Information is drawn only from public SEC filings and is provided for general information. It is a screen based on calculated ratios and default thresholds,
    not an accusation, an opinion on any company's conduct, or investment advice. Figures can be wrong because of data extraction: check the filing.
    <a href="#" id="reportBtn">Report an error</a></footer>`;

  V.Company = function (S) {
    const d = S.data, F = f(), e = F.esc, q = d.quote || {};
    const lf = d.latestFilings || {};
    const latest = lf['10-Q'] && (!lf['10-K'] || lf['10-Q'].filed > lf['10-K'].filed) ? ['10-Q', lf['10-Q']] : ['10-K', lf['10-K'] || { filed: d.filed, period: d.fiscalYearEnd }];
    const shares = d.selection.shares, kept = new Set(d.selection.kept.map(k => k.sub));
    const chg = q.change != null ? `<span class="c ${q.change >= 0 ? 'up' : 'dn'}">${q.change >= 0 ? '+' : '−'}${Math.abs(q.change).toFixed(2)} (${Math.abs(q.changePct || 0).toFixed(2)}%)</span>` : '';
    const inWl = (S.prefs.watchlist || []).some(w => w.ticker === d.ticker);
    return `<section class="co" aria-label="Company">
      <div><h1>${e(d.name)}</h1>
        <div class="tk"><b>${e(d.ticker)}</b>${d.exchange ? `<span>${e(d.exchange)}</span>` : ''}<span>SIC ${e(d.sic)} ${e(d.sicName || '')}</span>
          <span>Latest filing: ${latest[0]} for the period ended ${F.date(latest[1].period)}, filed ${F.date(latest[1].filed)}</span></div></div>
      <div style="display:flex;gap:22px;align-items:flex-end;flex-wrap:wrap">
        ${q.price != null ? `<div class="price"><div class="p">$${q.price.toFixed(2)}</div>${chg}<div class="xs mute">${q.marketCap ? 'Market cap ' + F.big(q.marketCap) + ' · ' : ''}Yahoo Finance</div></div>` : ''}
        <div class="co-actions"><button class="btn" id="wlAdd">${inWl ? 'Saved to watchlist' : 'Save to watchlist'}</button><button class="btn" id="exportBtn2">Download PDF</button><button class="btn" id="rerun">Re-run</button></div></div>
    </section>
    <section aria-label="Revenue split" style="margin-bottom:16px">
      <div class="split" role="img" aria-label="Revenue split by sub-industry">${shares.map((s, i) => `<span style="width:${(s.share * 100).toFixed(2)}%;background:${kept.has(s.sub) ? F.SUBCOL[i % 5] : '#C3CCD7'}" title="${e(s.sub)} ${(s.share * 100).toFixed(1)}%"></span>`).join('')}</div>
      <div class="split-legend">${shares.map((s, i) => `<span><i style="background:${kept.has(s.sub) ? F.SUBCOL[i % 5] : '#C3CCD7'}"></i><b>${e(s.sub)}</b> ${e(d.subNames[s.sub] || '')} ${(s.share * 100).toFixed(1)}%${kept.has(s.sub) ? '' : ' <span class="mute">(under 20%, no own flags)</span>'}</span>`).join('')}
        <button class="btn ghost sm" data-tab="classification">Change classification</button></div>
    </section>`;
  };

  V.Ledger = function (S) {
    const d = S.data, F = f(), e = F.esc;
    const cells = d.years.map((y, i) => {
      const s = d.scores[y], c = s.counts, tot = s.selected || 1, p = d.periods[y];
      const prev = i ? d.scores[d.years[i - 1]] : null;
      const delta = prev && prev.final != null && s.final != null ? Math.round(s.final) - Math.round(prev.final) : null;
      return `<button class="yr" data-year="${y}" aria-pressed="${S.year === y}" aria-label="Year ${i + 1}, score ${s.held ? 'calculating' : s.final == null ? 'not scored' : Math.round(s.final)}">
        <div class="lbl"><b>Year ${i + 1}</b><span class="mute">TTM to ${F.date(p.end)}${p.fiscalYearEnd ? ' (fiscal year)' : ''}</span></div>
        <div class="num">${s.held ? `<strong class="calc" aria-label="Score not ready"><span class="spin" aria-hidden="true"></span></strong>
          <span><span class="band" style="color:var(--slate)">Calculating</span><div class="delta">after all flags load</div>` : `<strong style="color:${F.bandColor(s.band)}">${s.final == null ? '—' : Math.round(s.final)}</strong>
          <span><span class="band" style="color:${s.label === 'Low coverage' ? 'var(--slate)' : F.bandColor(s.band)}">${e(s.label || 'Not scored')}</span>`}
          ${delta != null ? `<div class="delta ${delta >= 0 ? 'up' : 'dn'}">${delta >= 0 ? '+' : '−'}${Math.abs(delta)} vs Year ${i}</div>` : ''}</span></div>
        <div class="mix" aria-hidden="true">${['G', 'Y', 'R', 'GREY'].map(k => c[k] ? `<span class="${k}" style="flex:${c[k]}"></span>` : '').join('')}</div>
        <div class="cov">${s.graded} of ${s.selected + (c.PENDING || 0)} flags graded${c.PENDING ? ' so far' : ''}${s.capApplied ? ', capped at ' + d.settings.criticalCap : ''}<br>${c.R} Red, ${c.Y} Yellow, ${c.G} Green, ${c.GREY} Grey${c.NA ? `, ${c.NA} not applicable` : ''}${c.PENDING ? `, ${c.PENDING} reading text` : ''}</div>
      </button>`;
    }).join('');
    const y3 = d.scores[d.years[d.years.length - 1]];
    return `<section class="ledger" aria-label="Health score by year">${cells}
      <div class="ledger-note"><div><b>Health score</b> summarises how many selected flags crossed the default thresholds. It is not a rating or an opinion on the company.</div>
        <div>Each year is the twelve months ending on a quarter-end, so Year 3 moves forward with every 10-Q.</div>
        ${y3.lowConfidence ? `<div><b>Low coverage:</b> fewer than ${Math.round(d.settings.lowConfidence * 100)}% of flags could be graded in Year 3.</div>` : ''}
        ${y3.capApplied ? `<div><b>Cap applied:</b> a critical flag is Red, so the score is held at ${d.settings.criticalCap}.</div>` : ''}</div></section>`;
  };

  V.Tabs = function (S) {
    const d = S.data, y = S.year;
    const nRed = d.flags.filter(x => x.results[y].status === 'R').length;
    const t = [['overview', 'Overview', ''], ['flags', 'Flags', d.flags.length], ['financials', 'Financials', ''], ['classification', 'Classification', ''],
      ['quality', 'Data quality', (d.checks.filter(c => !c.ok).length + (d.alerts || []).length) || '']];
    return `<div class="tabs" role="tablist">${t.map(([k, l, n]) => `<button role="tab" data-tab="${k}" aria-selected="${S.tab === k}">${l}${n !== '' ? `<span class="n">${n}</span>` : ''}${k === 'flags' && nRed ? ` <span class="pill R" style="margin-left:4px">${nRed} Red</span>` : ''}</button>`).join('')}</div>`;
  };
})();
