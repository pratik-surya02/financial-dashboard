/* API client: accounts (sign-up / log-in / settings) and the analysis endpoints. Live SEC data only.
   The API base defaults to this site's origin; ?api=https://host overrides it (kept in localStorage). */
(function () {
  const ls = {
    get(k, d) { try { const v = localStorage.getItem(k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} },
    del(k) { try { localStorage.removeItem(k); } catch (e) {} }
  };
  window.RF_LS = ls;
  function defaultBase() {
    const qp = new URLSearchParams(location.search).get('api');
    if (qp) { ls.set('rf:api', qp.replace(/\/$/, '')); return qp.replace(/\/$/, ''); }
    const saved = ls.get('rf:api', null);
    if (saved) return saved;
    return location.protocol.startsWith('http') ? location.origin : 'http://localhost:8000';
  }
  let BASE = defaultBase();
  let token = ls.get('rf:token', null);

  async function req(path, opts = {}, timeout = 45000) {
    const ctl = new AbortController(); const t = setTimeout(() => ctl.abort(), timeout);
    const headers = { 'Content-Type': 'application/json', ...(opts.headers || {}) };
    if (token) headers.Authorization = 'Bearer ' + token;
    try {
      const r = await fetch(BASE + path, { ...opts, headers, signal: ctl.signal });
      const body = await r.json().catch(() => ({}));
      if (!r.ok) throw Object.assign(new Error(typeof body.detail === 'string' ? body.detail : ('Request failed (HTTP ' + r.status + ')')), { status: r.status });
      return body;
    } catch (e) {
      if (e.status) throw e;
      throw Object.assign(new Error(e.name === 'AbortError' ? 'The request took too long. Try again: the second run uses cached filings.'
        : `Can't reach the RedFlag API at ${BASE}. Check that the backend is running.`), { offline: true });
    } finally { clearTimeout(t); }
  }

  window.RF_API = {
    get base() { return BASE; },
    get token() { return token; },
    setToken(t) { token = t; t ? ls.set('rf:token', t) : ls.del('rf:token'); },
    health: () => req('/api/v1/health', {}, 6000),
    signup: (name, email, password) => req('/api/v1/auth/signup', { method: 'POST', body: JSON.stringify({ name, email, password }) }, 20000),
    login: (email, password) => req('/api/v1/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) }, 15000),
    me: () => req('/api/v1/auth/me', {}, 10000),
    savePrefs: prefs => req('/api/v1/auth/prefs', { method: 'PUT', body: JSON.stringify({ prefs }) }, 10000),
    analyze: (ticker, o = {}) => req('/api/v1/analyze', { method: 'POST', body: JSON.stringify({ ticker, tags: o.tags || null, forceSub: o.forceSub || null, thresholds: o.thresholds || null }) }, 120000),
    analyzeFull: (ticker, o = {}) => req('/api/v1/analyze/full', { method: 'POST', body: JSON.stringify({ ticker, tags: o.tags || null, forceSub: o.forceSub || null, thresholds: o.thresholds || null }) }, 295000),
    async quote(t) { try { return await req('/api/v1/quote/' + encodeURIComponent(t), {}, 10000); } catch (e) { return null; } },
    async search(q) { if (!q) return []; try { return await req('/api/v1/search?q=' + encodeURIComponent(q), {}, 6000); } catch (e) { return []; } },
    async library() { if (this._lib) return this._lib; const r = await fetch('data/library.json'); this._lib = await r.json(); return this._lib; }
  };
})();
