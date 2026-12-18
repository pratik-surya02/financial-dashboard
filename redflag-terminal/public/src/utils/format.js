/* Formatting and wording helpers (Public Wording sheet: signals, never accusations; Grey = not assessable). */
(function () {
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const sign = v => (v > 0 ? '+' : v < 0 ? '−' : '');
  const num = (v, dp) => Math.abs(v).toLocaleString('en-US', { minimumFractionDigits: dp, maximumFractionDigits: dp });
  function val(v, unit) {
    if (v == null || !isFinite(v)) return '—';
    switch (unit) {
      case '%': return (v < 0 ? '−' : '') + num(v, 1) + '%';
      case '%chg': return sign(v) + num(v, 1) + '%';
      case 'pp': return sign(v) + num(v, 2) + ' pp';
      case 'pts': return sign(v) + num(v, 1) + ' pts';
      case 'days': return sign(v) + num(v, 1) + ' days';
      case 'bps': return sign(v) + num(v, 0) + ' bps';
      case 'x': return (v < 0 ? '−' : '') + num(v, 2) + '×';
      case 'qtrs': return v >= 99 ? 'Not burning cash' : num(v, 1) + ' quarters';
      case 'yrs': return num(v, 1) + ' years';
      case '$M': return money(v);
      case 'count': return num(v, 0) + (v === 1 ? ' event' : ' events');
      default: return (v < 0 ? '−' : '') + num(v, 2);
    }
  }
  function money(m) { /* input in $ millions */
    if (m == null || !isFinite(m)) return '—';
    const a = Math.abs(m), s = m < 0 ? '−' : '';
    if (a >= 1e6) return s + '$' + (a / 1e6).toFixed(2) + 'T';
    if (a >= 1e3) return s + '$' + (a / 1e3).toFixed(1) + 'B';
    if (a === 0) return '$0';
    return s + '$' + a.toFixed(a < 10 ? 2 : 0) + 'M';
  }
  function input(v, unit) {
    if (v == null) return '—';
    if (unit === 'shares') return v.toLocaleString('en-US', { maximumFractionDigits: 1 }) + 'M shares';
    if (unit === 'USD/shares') return '$' + v.toFixed(2);
    if (unit === 'pure') return (v * 100).toFixed(1) + '%';
    return money(v);
  }
  const big = v => { if (v == null || !isFinite(v)) return '—'; const a = Math.abs(v);
    return a >= 1e12 ? '$' + (v / 1e12).toFixed(2) + 'T' : a >= 1e9 ? '$' + (v / 1e9).toFixed(1) + 'B' : '$' + (v / 1e6).toFixed(0) + 'M'; };
  const WORD = { G: 'Green', Y: 'Yellow', R: 'Red', GREY: 'Grey', NA: 'Not applicable', PENDING: 'Reading…' };
  const sig = (st, text) => `<span class="sig ${st}"><i aria-hidden="true"></i>${esc(text == null ? WORD[st] : text)}</span>`;
  const GREY_REASON = { na: 'Not applicable', notfound: 'Not found in filing data', text: 'Needs filing text', small: 'Starting amount too small',
    nm: 'Starting amount too small', check: 'Failed data check', history: 'Not enough filings', noeval: 'Needs filing text' };
  const SUBCOL = ['#1D4ED8', '#7C8FB0', '#0E7490', '#A16207', '#6D28D9'];
  const bandColor = l => ({ Strong: 'var(--g)', Watch: 'var(--y)', Weak: '#C0661B', Danger: 'var(--r)' }[l] || 'var(--slate)');
  const publicName = n => (n || '').replace(/Earnings-Quality Model Score \(Beneish\)/, 'Earnings-quality model score (Beneish M-Score)')
    .replace(/Financial-Distress Model Score \(Altman Z''\)/, "Financial-distress model score (Altman Z'')").replace(' [GATE]', '').replace(' [TEXT]', '');
  const S = () => (window.RF_APP && window.RF_APP.S) || {};
  const yi = y => { const d = S().data; return d ? d.years.indexOf(y) + 1 : 0; };
  const pl = y => { const d = S().data; const p = d && d.periods && d.periods[y]; return p ? `Year ${yi(y)}: ${p.label}` : 'Year ' + y; };
  const ps = y => { const d = S().data; const p = d && d.periods && d.periods[y]; return p ? p.short : String(y); };
  const date = iso => { if (!iso) return '—'; const d = new Date(iso + (iso.length === 10 ? 'T00:00:00' : '')); return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }); };
  const initials = n => (n || '?').split(/\s+/).filter(Boolean).slice(0, 2).map(w => w[0].toUpperCase()).join('');
  // The same flag (same name, same formula) can be selected under two sub-industries; when it gives the same colour and
  // value it is one signal, shown once with both sources.
  const dedupeSignals = (flags, y) => {
    const m = new Map();
    for (const x of flags) {
      const r = x.results[y];
      const k = x.name + '|' + r.status + '|' + (r.value == null ? '' : Number(r.value).toFixed(4));
      if (m.has(k)) m.get(k).subs.push(x.sub); else m.set(k, { ...x, subs: [x.sub] });
    }
    return [...m.values()];
  };
  window.RF_FMT = { dedupeSignals, esc, val, money, input, big, sig, WORD, GREY_REASON, SUBCOL, bandColor, publicName, pl, ps, yi, date, initials };
})();
