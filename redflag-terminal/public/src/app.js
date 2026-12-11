/* RedFlag Terminal — app state, rendering and events. All grading happens in the API; this file only displays it. */
(function () {
  const $ = s => document.querySelector(s);
  const DEFAULT_FILTERS = () => ({ status: ['R', 'Y', 'G', 'GREY'], cat: 'ALL', src: 'ALL', grey: 'ALL', q: '', group: 'category', changed: false });
  const S = { view: 'dashboard', tab: 'overview', ticker: '', data: null, year: null, filters: DEFAULT_FILTERS(), openFlag: null, draft: {}, error: null,
    collapsedGroups: new Set(), stmtTab: 'Income statement', lib: { ind: 'ALL', sub: 'ALL', cat: 'ALL', applies: 'ALL', q: '' }, library: null, modal: false };
  const overridesKey = t => 'rf:override:' + t;

  /* ---------------- rendering ---------------- */
  function renderShell() {
    $('#sidebar').innerHTML = window.RFC.Sidebar(S);
    $('#topbar').innerHTML = window.RFC.Topbar(S);
    $('#app').classList.toggle('collapsed', !!S.collapsed);
  }
  function renderDashboard() {
    const m = $('#main');
    if (!S.data) {
      m.innerHTML = (S.error ? `<div class="banner err">${window.RF_FMT.esc(S.error)}</div>` : '') +
        `<div class="card empty">${window.RF_API.live === false ? 'The live API is not reachable. <button class="btn" data-open="' + window.RF_FMT.esc(S.ticker || 'AAPL') + '">Retry</button>' : 'Search any US-listed ticker to run the forensic screen.'}</div>`;
      return;
    }
    let dash = $('#dash');
    if (!dash || dash.dataset.ticker !== S.data.ticker) {
      m.innerHTML = `<div id="dash" data-ticker="${S.data.ticker}"><div id="slot-banner"></div><div id="slot-bar"></div><div id="slot-tabs"></div><div id="slot-body"></div></div><div id="slot-drawer"></div>`;
    }
    const d = S.data, f = window.RF_FMT;
    $('#slot-banner').innerHTML = (S.error ? `<div class="banner err">${f.esc(S.error)}</div>` : '') +
      (d.overridden || d.forceSub ? `<div class="banner warn">Your reclassification is active for ${f.esc(d.ticker)} — this screen is not the filing-based split. <button class="btn" id="resetTags2">Reset to filing</button></div>` : '');
    $('#slot-bar').innerHTML = window.RFC.CompanyBar(S);
    $('#slot-tabs').innerHTML = window.RFC.Tabs(S);
    renderBody();
  }
  function renderBody() {
    const b = $('#slot-body'); if (!b) return;
    if (S.tab === 'overview') {
      if (!$('#ov')) {
        b.innerHTML = `<div id="ov"><div id="ov-kpis"></div><div class="grid g-2"><div id="ov-trend"></div><div id="slot-chart">${window.RFC.LiveChart(S)}</div></div>
          <div class="grid g-2"><div id="ov-top"></div><div id="ov-sum"></div></div><div class="grid" id="ov-heat"></div></div>`;
        window.RFC.LiveChart.mount(S);
      }
      $('#ov-kpis').innerHTML = window.RFC.Kpis(S);
      $('#ov-trend').innerHTML = window.RFC.ScoreTrend(S);
      $('#ov-top').innerHTML = window.RFC.TopSignals(S);
      $('#ov-sum').innerHTML = window.RFC.Summary(S);
      $('#ov-heat').innerHTML = window.RFC.Heatmap(S);
    } else if (S.tab === 'flags') b.innerHTML = window.RFC.Flags(S);
    else if (S.tab === 'financials') b.innerHTML = window.RFC.FinCharts(S) + `<div class="grid" id="slot-stmt">${window.RFC.Statements(S)}</div>`;
    else if (S.tab === 'classification') b.innerHTML = `<div class="grid g-2"><div id="slot-class">${window.RFC.Classification(S)}</div><div>${window.RFC.SubScores(S)}</div></div>`;
    else if (S.tab === 'quality') b.innerHTML = `<div class="grid g-2"><div>${window.RFC.Checks(S)}</div><div>${window.RFC.Freshness(S)}</div></div>`;
    $('#slot-drawer').innerHTML = S.openFlag ? window.RFC.Drawer(S) : '';
  }
  function renderFlags() {
    if (S.tab === 'flags') $('#slot-body').innerHTML = window.RFC.Flags(S);
    else if (S.tab === 'overview' && $('#ov-top')) $('#ov-top').innerHTML = window.RFC.TopSignals(S);
    $('#slot-drawer').innerHTML = S.openFlag ? window.RFC.Drawer(S) : '';
  }
  async function renderPage() {
    const m = $('#main');
    if (S.view === 'dashboard') return renderDashboard();
    if (S.view === 'watchlist') m.innerHTML = window.RFC.Watchlist(S);
    if (S.view === 'reports') m.innerHTML = window.RFC.Reports(S);
    if (S.view === 'method' || S.view === 'library') {
      if (!S.library) { m.innerHTML = '<div class="card empty">Loading the Flag Library…</div>'; try { S.library = await window.RF_API.library(); } catch (e) { m.innerHTML = '<div class="card empty">Could not load the Flag Library.</div>'; return; } }
      m.innerHTML = S.view === 'method' ? window.RFC.Methodology(S, S.library) : window.RFC.Library(S, S.library);
    }
  }
  function render() { renderShell(); renderPage(); renderModal(); }
  function renderModal() { const old = $('#modal'); if (old) old.remove(); if (S.modal) document.body.insertAdjacentHTML('beforeend', window.RFC.ReportError(S)); }
  function toast(msg) { const t = document.createElement('div'); t.className = 'toast'; t.textContent = msg; document.body.appendChild(t); setTimeout(() => t.remove(), 4200); }

  /* ---------------- actions ---------------- */
  let quoteTimer = null, busy = false;
  async function analyze(t, opts) {
    t = (t || '').trim().toUpperCase().replace(/[^A-Z0-9.\-]/g, '');
    if (!t || busy) return;
    busy = true;
    const sameTicker = S.data && S.data.ticker === t;
    const saved = opts || (window.RF_LS.get(overridesKey(t), null) || {});
    S.ticker = t; S.error = null; S.view = 'dashboard';
    const ld = document.createElement('div'); ld.className = 'loading';
    ld.innerHTML = `<div class="box">&gt; ${t}: reading SEC EDGAR filings…<br>&gt; revenue split · 20% gate · category routing…<br>&gt; input rules · data checks · grading Year 1–3…<br>&gt; reading Item 9A / auditor signals…<br><span style="color:#64748B">first run of a ticker can take 10–40 s</span></div>`;
    document.body.appendChild(ld);
    try {
      const d = await window.RF_API.analyze(t, saved);
      window.RF_LIBIDX = Object.fromEntries((d.subInfo || []).map(s => [s.id, s.industry]));
      S.data = d; S.draft = {};
      if (!sameTicker) { S.tab = 'overview'; S.filters = DEFAULT_FILTERS(); S.openFlag = null; S.collapsedGroups = new Set(); S.year = d.years[d.years.length - 1]; }
      else if (!d.years.includes(S.year)) S.year = d.years[d.years.length - 1];
      try { history.replaceState(null, '', '#' + t.replace(/[^A-Z0-9-]/g, '')); } catch (e) {}
      clearInterval(quoteTimer);
      quoteTimer = setInterval(refreshQuote, 20000);
    } catch (e) { S.error = e.message; if (!sameTicker) S.data = null; }
    finally { busy = false; ld.remove(); render(); }
  }
  async function refreshQuote() {
    if (!S.data || S.view !== 'dashboard') return;
    const q = await window.RF_API.quote(S.data.ticker);
    if (q && q.price != null) { S.data.quote = q; const top = $('#slot-top'); if (top) top.innerHTML = window.RFC.CompanyHeader(S); }
  }
  function saveOverrides(o) {
    if (!o || (!o.forceSub && (!o.tags || !Object.keys(o.tags).length))) { try { localStorage.removeItem(overridesKey(S.data.ticker)); } catch (e) {} }
    else window.RF_LS.set(overridesKey(S.data.ticker), o);
  }

  /* ---------------- events ---------------- */
  let sugIdx = -1, sugTimer = null;
  function showSuggest(v, remote) {
    const list = window.RFC.suggestions(v, remote), sg = $('#suggest'); if (!sg) return;
    sugIdx = -1;
    sg.innerHTML = list.map(x => `<div data-t="${x.ticker}"><b>${x.ticker}</b><span class="mute">${window.RF_FMT.esc(x.name)}</span></div>`).join('');
    sg.classList.toggle('hidden', !list.length);
  }
  document.addEventListener('click', e => {
    const el = e.target.closest('[data-tab],[data-heat],[data-nav],[data-year],[data-status],[data-group],[data-toggle],[data-flag],[data-groupname],[data-range],[data-open],[data-wldel],[data-stmt],[data-applies],[data-report],.suggest div,button,#drawerBg');
    if (!el) { const sg = $('#suggest'); if (sg && !e.target.closest('.search')) sg.classList.add('hidden'); return; }
    const ds = el.dataset;
    if (el.matches('.suggest div')) return analyze(ds.t);
    if (ds.nav) { S.view = ds.nav; return render(); }
    if (ds.tab) { S.tab = ds.tab; S.openFlag = null; $('#slot-tabs').innerHTML = window.RFC.Tabs(S); return renderBody(); }
    if (ds.heat) { const [c, y] = ds.heat.split('|'); S.year = +y; S.tab = 'flags'; S.filters = DEFAULT_FILTERS(); S.filters.cat = c; return renderDashboard(); }
    if (ds.year) { S.year = +ds.year; $('#slot-bar').innerHTML = window.RFC.CompanyBar(S); $('#slot-tabs').innerHTML = window.RFC.Tabs(S); return renderBody(); }
    if (ds.status) { const s = S.filters.status; S.filters.status = s.includes(ds.status) ? s.filter(x => x !== ds.status) : [...s, ds.status]; if (!S.filters.status.length) S.filters.status = [ds.status]; return renderFlags(); }
    if (ds.group) { S.filters.group = ds.group; return renderFlags(); }
    if (ds.toggle) { S.filters[ds.toggle] = !S.filters[ds.toggle]; return renderFlags(); }
    if (ds.groupname) { const g = ds.groupname; S.collapsedGroups.has(g) ? S.collapsedGroups.delete(g) : S.collapsedGroups.add(g); return renderFlags(); }
    if (ds.flag) { S.openFlag = ds.flag; return renderFlags(); }
    if (ds.range) return window.RFC.LiveChart.setRange(ds.range);
    if (ds.wldel) { e.stopPropagation(); window.RFC.Watchlist.remove(ds.wldel); return renderPage(); }
    if (ds.open) return analyze(ds.open);
    if (ds.stmt) { S.stmtTab = ds.stmt; $('#slot-stmt').innerHTML = window.RFC.Statements(S); return; }
    if (ds.applies) { S.lib.applies = ds.applies; return renderPage(); }
    if (ds.report) { S.reportFlag = ds.report; S.modal = true; return renderModal(); }
    switch (el.id) {
      case 'drawerBg': case 'drawerClose': S.openFlag = null; return renderFlags();
      case 'collapse': S.collapsed = !S.collapsed; return $('#app').classList.toggle('collapsed', S.collapsed);
      case 'fReset': S.filters = DEFAULT_FILTERS(); return renderFlags();
      case 'exportBtn': { const r = window.exportAuditPDF(S.data, S.year); if (r.ok) window.RFC.Reports.log(S.data); return toast(r.msg); }
      case 'wlAdd': window.RFC.Watchlist.add(S); return toast(S.data.ticker + ' saved to your watchlist');
      case 'applyTags': { const o = window.RF_LS.get(overridesKey(S.data.ticker), {}) || {}; o.tags = { ...(o.tags || {}), ...S.draft }; delete o.forceSub; saveOverrides(o); return analyze(S.data.ticker, o); }
      case 'discardTags': S.draft = {}; return renderBody();
      case 'resetTags': case 'resetTags2': saveOverrides(null); return analyze(S.data.ticker, {});
      case 'applyForce': { const v = $('#forceSub').value; if (!v) return toast('Choose a sub-industry first'); const o = { forceSub: v }; saveOverrides(o); return analyze(S.data.ticker, o); }
      case 'modalClose': S.modal = false; return renderModal();
      case 'errCopy': { const t = $('#errText'); try { navigator.clipboard.writeText(t.value); toast('Copied'); } catch (err) { t.select(); } return; }
      case 'reportBtn': S.reportFlag = null; S.modal = true; return renderModal();
    }
  });
  document.addEventListener('change', e => {
    const t = e.target;
    if (t.dataset.line != null) {
      const line = S.data.revenueLines.find(l => l.name === t.dataset.line);
      if (line && (t.value || null) !== (line.tag || null)) S.draft[t.dataset.line] = t.value || null; else delete S.draft[t.dataset.line];
      const sc = $('#slot-class'); if (sc) sc.innerHTML = window.RFC.Classification(S); return;
    }
    if (t.id === 'fCat') { S.filters.cat = t.value; return renderFlags(); }
    if (t.id === 'fSrc') { S.filters.src = t.value; return renderFlags(); }
    if (t.id === 'fGrey') { S.filters.grey = t.value; return renderFlags(); }
    if (t.id === 'lInd') { S.lib.ind = t.value; S.lib.sub = 'ALL'; return renderPage(); }
    if (t.id === 'lSub') { S.lib.sub = t.value; return renderPage(); }
    if (t.id === 'lCat') { S.lib.cat = t.value; return renderPage(); }
  });
  let qTimer = null;
  document.addEventListener('input', e => {
    const t = e.target;
    if (t.id === 'fQ' || t.id === 'lQ') {
      clearTimeout(qTimer);
      qTimer = setTimeout(() => {
        const pos = t.selectionStart;
        if (t.id === 'fQ') { S.filters.q = t.value; renderFlags(); } else { S.lib.q = t.value; renderPage(); }
        const n = $('#' + t.id); if (n) { n.focus(); n.setSelectionRange(pos, pos); }
      }, 180);
    }
    if (t.id === 'q') { const v = t.value; clearTimeout(sugTimer); showSuggest(v, []); sugTimer = setTimeout(() => window.RF_API.search(v).then(r => showSuggest(v, r)), 220); }
  });
  document.addEventListener('focusin', e => { if (e.target.id === 'q') showSuggest(e.target.value, []); });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') { if (S.openFlag) { S.openFlag = null; renderFlags(); } if (S.modal) { S.modal = false; renderModal(); } const sg = $('#suggest'); if (sg) sg.classList.add('hidden'); }
    if (e.target.id !== 'q') return;
    const items = [...document.querySelectorAll('#suggest div')];
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); sugIdx = Math.max(0, Math.min(items.length - 1, sugIdx + (e.key === 'ArrowDown' ? 1 : -1))); items.forEach((d, i) => d.classList.toggle('on', i === sugIdx)); }
    if (e.key === 'Enter') { e.preventDefault(); analyze(sugIdx >= 0 && items[sugIdx] ? items[sugIdx].dataset.t : e.target.value); }
  });

  /* ---------------- boot ---------------- */
  window.RF_APP = { S, analyze };
  render();
  const start = (location.hash || '').replace('#', '') || new URLSearchParams(location.search).get('t') || 'AAPL';
  window.RF_API.health().then(() => { renderShell(); analyze(start); });
})();
