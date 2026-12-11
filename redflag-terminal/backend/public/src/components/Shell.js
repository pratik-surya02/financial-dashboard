(function () {
  window.RFC = window.RFC || {};
  const I = (d, s = 18) => `<svg width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`;
  const ICONS = {
    dashboard: '<rect x="3" y="3" width="7" height="9" rx="1"/><rect x="14" y="3" width="7" height="5" rx="1"/><rect x="14" y="12" width="7" height="9" rx="1"/><rect x="3" y="16" width="7" height="5" rx="1"/>',
    watchlist: '<path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/>',
    method: '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/>',
    library: '<line x1="8" y1="6" x2="21" y2="6"/><line x1="8" y1="12" x2="21" y2="12"/><line x1="8" y1="18" x2="21" y2="18"/><circle cx="4" cy="6" r="1"/><circle cx="4" cy="12" r="1"/><circle cx="4" cy="18" r="1"/>',
    reports: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/>',
    flag: '<path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z"/><line x1="4" y1="22" x2="4" y2="15"/>',
    search: '<circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>',
    download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>',
    menu: '<line x1="3" y1="12" x2="21" y2="12"/><line x1="3" y1="6" x2="21" y2="6"/><line x1="3" y1="18" x2="21" y2="18"/>',
    sparkles: '<path d="m12 3-1.9 5.8a2 2 0 0 1-1.3 1.3L3 12l5.8 1.9a2 2 0 0 1 1.3 1.3L12 21l1.9-5.8a2 2 0 0 1 1.3-1.3L21 12l-5.8-1.9a2 2 0 0 1-1.3-1.3Z"/>',
    star: '<polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/>',
    x: '<line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>',
    link: '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/>'
  };
  window.RFC.icon = (n, s) => I(ICONS[n], s);

  window.RFC.Sidebar = function (S) {
    const live = window.RF_API.live;
    const nav = [['dashboard', 'Dashboard'], ['watchlist', 'Watchlist'], ['method', 'Methodology'], ['library', 'Flag Library'], ['reports', 'Audit Reports']];
    return `<div class="brand"><div class="brand-mark">${I(ICONS.flag, 17)}</div><div class="brand-name">RED<b>FLAG</b> Terminal</div></div>
      <nav class="nav">${nav.map(([k, l]) => `<button data-nav="${k}" class="${S.view === k ? 'active' : ''}" title="${l}">${I(ICONS[k])}<span>${l}</span></button>`).join('')}</nav>
      <div class="side-foot"><div class="feed"><span class="pulse ${live ? '' : 'off'}"></span><span class="txt">${live ? 'SEC EDGAR • Yahoo Finance' : live === false ? 'API not reachable' : 'Connecting…'}</span></div></div>`;
  };

  const POPULAR = [['AAPL', 'Apple Inc.'], ['MSFT', 'Microsoft'], ['NVDA', 'NVIDIA'], ['AMZN', 'Amazon.com'], ['GOOGL', 'Alphabet'], ['META', 'Meta Platforms'],
    ['TSLA', 'Tesla'], ['PFE', 'Pfizer'], ['UNH', 'UnitedHealth Group'], ['JNJ', 'Johnson & Johnson'], ['MDT', 'Medtronic'], ['BIIB', 'Biogen'],
    ['JPM', 'JPMorgan Chase'], ['BAC', 'Bank of America'], ['V', 'Visa'], ['WMT', 'Walmart'], ['COST', 'Costco'], ['KO', 'Coca-Cola'], ['NKE', 'Nike'],
    ['XOM', 'Exxon Mobil'], ['NEE', 'NextEra Energy'], ['BA', 'Boeing'], ['CAT', 'Caterpillar'], ['UPS', 'UPS'], ['O', 'Realty Income'], ['PLD', 'Prologis'],
    ['NFLX', 'Netflix'], ['T', 'AT&T'], ['DIS', 'Walt Disney'], ['MCD', "McDonald's"], ['LLY', 'Eli Lilly'], ['CRM', 'Salesforce'], ['AMD', 'AMD']];

  window.RFC.Topbar = function (S) {
    return `<button class="icon-btn" id="collapse" title="Collapse menu">${I(ICONS.menu)}</button>
      <div class="search"><span class="ico">${I(ICONS.search, 17)}</span>
        <input id="q" placeholder="Search any US-listed ticker…" value="${window.RF_FMT.esc(S.ticker || '')}" autocomplete="off" spellcheck="false">
        <div class="suggest hidden" id="suggest"></div></div>
      <span class="notice-chip">Screen, not advice · Default thresholds</span>
      <span class="spacer"></span>
      ${S.data ? `<button class="btn" id="wlAdd">${I(ICONS.star, 14)} Watch</button>` : ''}
      <button class="cta" id="exportBtn" ${S.data ? '' : 'disabled'}>${I(ICONS.download, 16)} Export PDF Audit</button>`;
  };

  window.RFC.suggestions = function (q, remote) {
    q = (q || '').toUpperCase();
    const local = POPULAR.filter(([t, n]) => t.startsWith(q) || n.toUpperCase().includes(q)).map(([t, n]) => ({ ticker: t, name: n }));
    const seen = new Set(), out = [];
    [...local, ...(remote || [])].forEach(x => { if (!seen.has(x.ticker)) { seen.add(x.ticker); out.push(x); } });
    return (q ? out : local.slice(0, 8)).slice(0, 8);
  };
})();
