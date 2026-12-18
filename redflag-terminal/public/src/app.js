/* RedFlag Terminal — state, routing, accounts and events. All grading happens in the API; this file only displays it. */
(function () {
  const $ = s => document.querySelector(s);
  const V = window.RFV, F = window.RF_FMT, API = window.RF_API, LS = window.RF_LS;
  /* Log-in is switched off for now: the terminal opens straight away and settings are kept in this browser.
     Set REQUIRE_LOGIN = true to bring back the sign-up / log-in screen (the server endpoints are still there). */
  const REQUIRE_LOGIN = false;
  const GUEST = { id: 'local', name: '', email: '', prefs: {} };
  const A = { mode: 'login', error: null, busy: false, email: '', name: '' };
  const S = { user: null, prefs: { watchlist: [], thresholds: {}, tags: {} }, view: 'home', tab: 'overview', data: null, year: null,
    filters: V.DEFAULT_FILTERS(), openFlag: null, draft: {}, error: null, menu: false, modal: false, reportFlag: null, query: '',
    lib: { ind: 'ALL', sub: 'ALL', applies: 'ALL', q: '' }, library: null };
  window.RF_APP = { S };

  /* ------------------------------------------------------------------ rendering */
  function content() {
    if (S.view === 'home' || (S.view === 'dashboard' && !S.data)) return V.Home(S);
    if (S.view === 'watchlist') return V.Watchlist(S);
    if (S.view === 'method' || S.view === 'library') {
      if (!S.library) { loadLibrary(); return '<div class="sheet empty">Loading the Flag Library…</div>'; }
      return S.view === 'method' ? V.Method(S, S.library) : V.Library(S, S.library);
    }
    const d = S.data;
    const nText = d.flags.filter(x => x.kind === 'text').length;
    const banner = (d.registrantNote ? `<div class="banner warn" style="margin-bottom:14px"><span>${F.esc(d.registrantNote)}</span></div>` : '') + (d.phase === 'fast' && S.fullState !== 'failed' ? `<div class="banner info" style="margin-bottom:14px" role="status"><span><b>Provisional — reading the 10-K, 10-Q and 8-K text.</b> The figures below are final; ${d.flags.filter(x => x.results[S.year].status === 'PENDING').length} text and event flags fill in when reading finishes (up to 2 minutes the first time, seconds after that). The health score is shown once they are in.</span></div>` : '')
      + (S.fullState === 'failed' ? `<div class="banner err" style="margin-bottom:14px"><span>Reading the filing text did not finish: ${F.esc(S.fullError || '')}. The calculated flags are complete.</span><button class="btn sm" id="retryFull">Try again</button></div>` : '')
      + ((d.textReader || '').startsWith('AI reader off') && nText && d.phase === 'full' ? `<div class="banner warn" style="margin-bottom:14px"><span>${nText} flag(s) on this screen are read from filing text. The AI reader is off on this server, so they stay Grey. Add GEMINI_API_KEY (free, from aistudio.google.com) in Vercel → Settings → Environment Variables, then redeploy.</span></div>` : '') + (S.error ? `<div class="banner err" style="margin-bottom:14px">${F.esc(S.error)}</div>` : '') +
      (d.overridden || d.forceSub ? `<div class="banner warn" style="margin-bottom:14px"><span>Your classification is active for ${F.esc(d.ticker)}, so this screen does not use the filing's revenue split.</span><button class="btn sm" id="resetTags">Reset to the filing split</button></div>` : '') +
      (Object.keys(S.prefs.thresholds || {}).some(k => d.flags.some(x => x.id === k)) ? `<div class="banner info" style="margin-bottom:14px"><span>Custom thresholds are applied to ${d.flags.filter(x => x.custom).length} flag(s) on this screen.</span><button class="btn sm" data-tab="flags" data-preset="custom">Show them</button></div>` : '');
    const body = { overview: V.Overview, flags: V.Flags, financials: V.Financials, classification: V.Classification, quality: V.Quality }[S.tab](S);
    return `${banner}<div id="coWrap">${V.Company(S)}</div>${V.Ledger(S)}${V.Tabs(S)}<div id="tabBody">${body}</div>`;
  }
  function render() {
    const root = $('#root');
    if (!S.user) { root.innerHTML = V.Auth(A); return; }
    const act = document.activeElement, keep = act && act.id && ['fQ', 'lQ'].includes(act.id) ? [act.id, act.selectionStart] : null;
    const chart = document.getElementById('tv-chart');
    if (chart) chart.remove();
    root.innerHTML = V.Top(S) + `<main class="page" id="main">${content()}</main>` + V.Footer() + (S.modal ? V.ReportError(S) : '');
    const slot = document.getElementById('tv-chart');
    if (slot && chart && chart.dataset.sym) slot.replaceWith(chart);
    if (document.getElementById('tv-chart') && S.data) window.RF_CHART.mount(S.data);
    if (keep) { const n = document.getElementById(keep[0]); if (n) { n.focus(); try { n.setSelectionRange(keep[1], keep[1]); } catch (e) {} } }
  }
  function toast(msg) { const t = document.createElement('div'); t.className = 'toast'; t.setAttribute('role', 'status'); t.textContent = msg; document.body.appendChild(t); setTimeout(() => t.remove(), 3800); }
  async function loadLibrary() { try { S.library = await API.library(); } catch (e) { S.library = { flags: [], industries: [], subIndustries: [], settings: {}, textRules: [], source: '' }; } render(); }

  /* ------------------------------------------------------------------ account */
  let saveTimer = null;
  function savePrefs() {
    LS.set('rf:prefs:' + S.user.id, S.prefs);
    if (!REQUIRE_LOGIN) return;
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => API.savePrefs(S.prefs).catch(() => toast('Could not save your settings to the server; they are kept in this browser.')), 500);
  }
  function enter(user) {
    S.user = user;
    const local = LS.get('rf:prefs:' + user.id, {});
    S.prefs = { watchlist: [], thresholds: {}, tags: {}, ...local, ...(user.prefs || {}) };
    const t = (location.hash || '').replace('#', '');
    if (t) analyze(t); else { S.view = 'home'; render(); }
  }
  function logout() { API.setToken(null); S.user = null; S.data = null; S.menu = false; A.mode = 'login'; A.error = null; history.replaceState(null, '', location.pathname); render(); }
  async function submitAuth(form) {
    const fd = new FormData(form), email = (fd.get('email') || '').trim(), pw = fd.get('password') || '', name = (fd.get('name') || '').trim();
    A.email = email; A.name = name; A.error = null;
    if (A.mode === 'signup' && name.length < 2) { A.error = 'Please enter your full name.'; return render(); }
    if (!/^[^@\s]+@[^@\s]+\.[a-z]{2,}$/i.test(email)) { A.error = 'Please enter a valid email address.'; return render(); }
    if (pw.length < 8) { A.error = 'Password must be at least 8 characters.'; return render(); }
    A.busy = true; render();
    try {
      const r = A.mode === 'signup' ? await API.signup(name, email, pw) : await API.login(email, pw);
      API.setToken(r.token); A.busy = false;
      enter(r.user);
      if (A.mode === 'signup') toast(r.welcomeEmail === 'sent' ? `Account created. We sent a welcome email to ${r.user.email}.` : 'Account created.');
    } catch (e) { A.busy = false; A.error = e.message; render(); }
  }

  /* ------------------------------------------------------------------ analysis */
  let busy = false, quoteTimer = null, fullSeq = 0;
  function loadFull(t, opts) {
    const seq = ++fullSeq; S.fullState = 'running'; S.fullError = null;
    API.analyzeFull(t, { ...opts, thresholds: S.prefs.thresholds }).then(d => {
      if (seq !== fullSeq || !S.data || S.data.ticker !== d.ticker) return;
      S.data = holdScores(d); S.fullState = 'done'; refreshWatch(S.data); render();
    }).catch(e => {
      if (seq !== fullSeq) return;
      S.fullState = 'failed'; S.fullError = e.message; render();
    });
  }
  async function analyze(t, opts) {
    t = (t || '').trim().toUpperCase().replace(/[^A-Z0-9.\-]/g, '');
    if (!t || busy) return;
    busy = true; S.menu = false;
    const same = S.data && S.data.ticker === t;
    const saved = opts !== undefined ? opts : (S.prefs.tags[t] || {});
    let step = 0;
    const ld = document.createElement('div'); ld.innerHTML = V.Loading(t, 0); document.body.appendChild(ld);
    const tick = setInterval(() => { step = Math.min(4, step + 1); ld.innerHTML = V.Loading(t, step); }, 3500);
    try {
      const d = await API.analyze(t, { ...saved, thresholds: S.prefs.thresholds });
      S.data = holdScores(d); S.error = null; S.draft = {}; S.view = 'dashboard';
      if (!same) { S.tab = 'overview'; S.filters = V.DEFAULT_FILTERS(); S.openFlag = null; S.year = d.years[d.years.length - 1]; }
      else if (!d.years.includes(S.year)) S.year = d.years[d.years.length - 1];
      try { history.replaceState(null, '', '#' + d.ticker); } catch (e) {}
      refreshWatch(d);
      S.lastOpts = { ...saved }; S.fullState = null;
      if (d.phase === 'fast') loadFull(d.ticker, saved);
      clearInterval(quoteTimer); quoteTimer = setInterval(refreshQuote, 30000);
    } catch (e) {
      if (e.status === 401) return logout();
      S.error = e.message; if (!same) { S.data = null; S.view = 'home'; }
    } finally { clearInterval(tick); ld.remove(); busy = false; render(); }
  }
  // The health score is given only once every flag is loaded (all text and event flags read). Until then each year
  // shows its counts and "Calculating", never a provisional number.
  function holdScores(d) {
    const pending = d.phase === 'fast' || d.years.some(y => d.flags.some(x => (x.results[y] || {}).status === 'PENDING'));
    d.scoreReady = !pending;
    if (pending) {
      for (const y of d.years) {
        const s = d.scores[y];
        d.scores[y] = { ...s, final: null, raw: null, band: null, label: 'Calculating', capApplied: false, lowConfidence: false, held: true };
      }
    }
    return d;
  }
  function wlEntry(d) {
    const y = d.years[d.years.length - 1], s = d.scores[y];
    return { ticker: d.ticker, name: d.name, score: s.final == null ? null : Math.round(s.final), label: s.label, band: s.band, period: d.periods[y].label, at: new Date().toISOString() };
  }
  function refreshWatch(d) {
    if (!d.scoreReady) return;  // keep the last full score in the watchlist until this one is complete
    const i = (S.prefs.watchlist || []).findIndex(w => w.ticker === d.ticker);
    if (i >= 0) { S.prefs.watchlist[i] = wlEntry(d); savePrefs(); }
  }
  async function refreshQuote() {
    if (!S.data || S.view !== 'dashboard' || document.hidden) return;
    const q = await API.quote(S.data.ticker);
    if (q && q.price != null) { S.data.quote = q; const w = $('#coWrap'); if (w) w.innerHTML = V.Company(S); }
  }
  function setTags(o) {
    const t = S.data.ticker;
    if (!o || (!o.forceSub && !(o.tags && Object.keys(o.tags).length))) delete S.prefs.tags[t]; else S.prefs.tags[t] = o;
    savePrefs();
  }

  /* ------------------------------------------------------------------ events */
  let sugIdx = -1, sugTimer = null;
  function showSuggest(list) {
    const sg = $('#suggest'); if (!sg) return; sugIdx = -1;
    sg.innerHTML = list.map(x => `<div role="option" data-t="${F.esc(x.ticker)}"><b>${F.esc(x.ticker)}</b><span class="mute">${F.esc(x.name)}</span></div>`).join('');
    sg.classList.toggle('hidden', !list.length);
  }
  document.addEventListener('click', e => {
    const el = e.target.closest('[data-auth],[data-nav],[data-tab],[data-year],[data-status],[data-flag],[data-open],[data-wldel],[data-cat],[data-greyreason],[data-report],.suggest div,button,a#reportBtn,#modalBg');
    if (!e.target.closest('.who') && S.menu) { S.menu = false; if (!el || !el.closest('.menu')) render(); }
    if (!el) { const sg = $('#suggest'); if (sg && !e.target.closest('.search')) sg.classList.add('hidden'); return; }
    const ds = el.dataset;
    if (el.id === 'modalBg' && e.target === el) { S.modal = false; return render(); }
    if (ds.auth) { A.mode = ds.auth; A.error = null; return render(); }
    if (el.matches('.suggest div')) { $('#suggest').classList.add('hidden'); return analyze(ds.t); }
    if (ds.nav) { S.view = ds.nav; S.menu = false; return render(); }
    if (ds.tab) {
      S.view = 'dashboard'; S.tab = ds.tab; S.openFlag = null;
      if (ds.preset === 'RY') S.filters = { ...V.DEFAULT_FILTERS(), status: ['R', 'Y'] };
      if (ds.preset === 'custom') S.filters = { ...V.DEFAULT_FILTERS(), custom: true };
      return render();
    }
    if (ds.year) { S.year = +ds.year; return render(); }
    if (ds.status) { const s = S.filters.status; S.filters.status = s.includes(ds.status) ? s.filter(x => x !== ds.status) : [...s, ds.status]; if (!S.filters.status.length) S.filters.status = [ds.status]; return render(); }
    if (ds.cat) { S.tab = 'flags'; S.filters = { ...V.DEFAULT_FILTERS(), cat: ds.cat }; return render(); }
    if (ds.greyreason) { S.tab = 'flags'; S.filters = { ...V.DEFAULT_FILTERS(), status: ['GREY'], grey: ds.greyreason }; return render(); }
    if (ds.flag && !e.target.closest('.detail')) { if (S.tab !== 'flags') { S.tab = 'flags'; S.filters = V.DEFAULT_FILTERS(); } S.openFlag = S.openFlag === ds.flag ? null : ds.flag; render();
      const row = document.querySelector(`tr[data-flag="${ds.flag}"]`); if (row && S.openFlag) row.scrollIntoView({ block: 'nearest' }); return; }
    if (ds.open) { return analyze(ds.open); }
    if (ds.wldel) { e.stopPropagation(); S.prefs.watchlist = S.prefs.watchlist.filter(w => w.ticker !== ds.wldel); savePrefs(); return render(); }
    if (ds.report) { S.reportFlag = ds.report; S.modal = true; return render(); }
    switch (el.id) {
      case 'whoBtn': S.menu = !S.menu; return render();
      case 'logout': return logout();
      case 'pwToggle': { const p = $('#aPw'); p.type = p.type === 'password' ? 'text' : 'password'; el.textContent = p.type === 'password' ? 'Show' : 'Hide'; el.setAttribute('aria-label', p.type === 'password' ? 'Show password' : 'Hide password'); return; }
      case 'exportBtn': case 'exportBtn2': { S.menu = false; const r = window.exportAuditPDF(S.data, S.year); toast(r.msg); return; }
      case 'rerun': return analyze(S.data.ticker);
      case 'retryFull': loadFull(S.data.ticker, S.lastOpts || {}); return render();
      case 'wlAdd': {
        const i = S.prefs.watchlist.findIndex(w => w.ticker === S.data.ticker);
        if (i >= 0) { S.prefs.watchlist.splice(i, 1); toast(`Removed ${S.data.ticker} from your watchlist`); }
        else { S.prefs.watchlist.unshift(wlEntry(S.data)); toast(`Saved ${S.data.ticker} to your watchlist`); }
        savePrefs(); return render();
      }
      case 'clearThr': S.prefs.thresholds = {}; S.menu = false; savePrefs(); toast('Custom thresholds cleared'); return S.data ? analyze(S.data.ticker) : render();
      case 'thrReset': { const id = el.closest('form').dataset.id; delete S.prefs.thresholds[id]; savePrefs(); return analyze(S.data.ticker); }
      case 'fReset': S.filters = V.DEFAULT_FILTERS(); return render();
      case 'applyTags': { const o = { ...(S.prefs.tags[S.data.ticker] || {}) }; o.tags = { ...(o.tags || {}), ...S.draft }; delete o.forceSub; setTags(o); return analyze(S.data.ticker, o); }
      case 'discardTags': S.draft = {}; return render();
      case 'resetTags': setTags(null); return analyze(S.data.ticker, {});
      case 'applyForce': { const v = $('#forceSub').value; if (!v) return toast('Choose a sub-industry first'); const o = { forceSub: v }; setTags(o); return analyze(S.data.ticker, o); }
      case 'modalClose': S.modal = false; return render();
      case 'errCopy': { const t = $('#errText'); try { navigator.clipboard.writeText(t.value); toast('Copied the report'); } catch (err) { t.select(); } return; }
      case 'reportBtn': e.preventDefault(); S.reportFlag = null; S.modal = true; return render();
    }
  });
  document.addEventListener('submit', e => {
    e.preventDefault();
    if (e.target.id === 'authForm') return submitAuth(e.target);
    if (e.target.id === 'thrForm') {
      const fd = new FormData(e.target), id = e.target.dataset.id, x = S.data.flags.find(q => q.id === id);
      const t = { g: fd.get('g').trim(), y: fd.get('y').trim(), r: fd.get('r').trim() };
      if (!/[≤≥<>]\s*[−\-+]?\d/.test(t.g)) return toast('Start the Green limit with ≥, ≤, > or < and a number, for example "≥ 1.00".');
      const def = x.defaults || { g: x.g, y: x.y, r: x.r };
      if (t.g === def.g && t.y === def.y && t.r === def.r) delete S.prefs.thresholds[id]; else S.prefs.thresholds[id] = t;
      savePrefs(); return analyze(S.data.ticker);
    }
  });
  document.addEventListener('change', e => {
    const t = e.target;
    if (t.dataset.line != null) {
      const line = S.data.revenueLines.find(l => l.name === t.dataset.line);
      if (line && (t.value || null) !== (line.tag || null)) S.draft[t.dataset.line] = t.value || null; else delete S.draft[t.dataset.line];
      return render();
    }
    const map = { fCat: 'cat', fSub: 'sub', fBasis: 'basis', fGrey: 'grey' };
    if (map[t.id]) { S.filters[map[t.id]] = t.value; return render(); }
    if (t.id === 'fChanged') { S.filters.changed = t.checked; return render(); }
    if (t.id === 'fCustom') { S.filters.custom = t.checked; return render(); }
    if (t.id === 'lInd') { S.lib.ind = t.value; S.lib.sub = 'ALL'; return render(); }
    if (t.id === 'lSub') { S.lib.sub = t.value; return render(); }
    if (t.id === 'lApplies') { S.lib.applies = t.value; return render(); }
  });
  let qTimer = null;
  document.addEventListener('input', e => {
    const t = e.target;
    if (t.id === 'fQ' || t.id === 'lQ') { clearTimeout(qTimer); qTimer = setTimeout(() => { if (t.id === 'fQ') S.filters.q = t.value; else S.lib.q = t.value; render(); }, 200); }
    if (t.id === 'q') { S.query = t.value; clearTimeout(sugTimer); const v = t.value.trim(); if (!v) return showSuggest([]); sugTimer = setTimeout(() => API.search(v).then(showSuggest), 200); }
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') { if (S.modal) { S.modal = false; render(); } else if (S.menu) { S.menu = false; render(); } else if (S.openFlag) { S.openFlag = null; render(); } const sg = $('#suggest'); if (sg) sg.classList.add('hidden'); }
    if (e.target.id !== 'q') return;
    const items = [...document.querySelectorAll('#suggest div')];
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); sugIdx = Math.max(0, Math.min(items.length - 1, sugIdx + (e.key === 'ArrowDown' ? 1 : -1))); items.forEach((d, i) => d.classList.toggle('on', i === sugIdx)); }
    if (e.key === 'Enter') { e.preventDefault(); const v = sugIdx >= 0 && items[sugIdx] ? items[sugIdx].dataset.t : e.target.value; S.query = ''; analyze(v); }
  });
  document.addEventListener('visibilitychange', refreshQuote);

  /* ------------------------------------------------------------------ boot */
  if (!REQUIRE_LOGIN) { enter(GUEST); return; }
  render();
  if (API.token) API.me().then(r => enter(r.user)).catch(err => { if (err.status === 401) API.setToken(null); A.error = err.status === 401 ? null : err.message; render(); });
})();
