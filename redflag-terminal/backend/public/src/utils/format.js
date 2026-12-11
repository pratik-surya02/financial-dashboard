(function () {
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const sign = v => (v > 0 ? '+' : v < 0 ? '−' : '') ;
  const num = (v, dp) => Math.abs(v).toLocaleString(undefined, { minimumFractionDigits: dp, maximumFractionDigits: dp });
  function val(v, unit) {
    if (v == null || !isFinite(v)) return '—';
    switch (unit) {
      case '%': return (v < 0 ? '−' : '') + num(v, 1) + '%';
      case '%chg': return sign(v) + num(v, 1) + '%';
      case 'pp': return sign(v) + num(v, 2) + ' pp';
      case 'pts': return sign(v) + num(v, 1) + ' pts';
      case 'days': return sign(v) + num(v, 1) + ' days';
      case 'bps': return sign(v) + num(v, 0) + ' bps';
      case 'x': return (v < 0 ? '−' : '') + num(v, 2) + 'x';
      case 'qtrs': return v >= 99 ? 'Not burning cash' : num(v, 1) + ' qtrs';
      case 'yrs': return num(v, 1) + ' yrs';
      default: return (v < 0 ? '−' : '') + num(v, 2);
    }
  }
  function money(v) {
    if (v == null || !isFinite(v)) return '—';
    const a = Math.abs(v), s = v < 0 ? '−' : '';
    if (a === 0) return '$0';
    if (a >= 1e6) return s + '$' + (a / 1e6).toFixed(2) + 'T';
    if (a >= 1e3) return s + '$' + (a / 1e3).toFixed(1) + 'B';
    return s + '$' + a.toFixed(a < 10 ? 2 : 0) + 'M';
  }
  function input(v, unit) {
    if (v == null) return '—';
    if (unit === 'shares') return (v).toLocaleString(undefined, { maximumFractionDigits: 0 }) + 'M sh';
    if (unit === 'USD/shares') return '$' + v.toFixed(2);
    return money(v);
  }
  const big = v => { if (v == null || !isFinite(v)) return '—'; const a = Math.abs(v);
    return a >= 1e12 ? '$' + (v / 1e12).toFixed(2) + 'T' : a >= 1e9 ? '$' + (v / 1e9).toFixed(1) + 'B' : '$' + (v / 1e6).toFixed(0) + 'M'; };
  const STATUS = { G: { label: 'GREEN', cls: 'st-g', word: 'Green' }, Y: { label: 'YELLOW', cls: 'st-y', word: 'Yellow' },
    R: { label: 'RED', cls: 'st-r', word: 'Red' }, GREY: { label: 'GREY', cls: 'st-na', word: 'Grey' } };
  const GREY_REASON = { na: 'Not applicable', notfound: 'Not found in filing data', check: 'Data check failed', small: 'Starting amount too small',
    text: 'Needs filing text', nm: 'Not meaningful', history: 'Not enough history', noeval: 'No evaluator' };
  const SUBCOL = ['#3B82F6', '#8B5CF6', '#EC4899', '#14B8A6', '#F59E0B'];
  const labelColor = l => ({ Strong: 'var(--g)', Watch: 'var(--y)', Weak: '#FB923C', Danger: 'var(--r)' }[l] || 'var(--na)');
  /* Public wording: model scores are shown by plain name */
  const publicName = n => n.replace("Earnings-Quality Model Score (Beneish)", "Earnings-quality model score (Beneish M-Score)")
    .replace("Financial-Distress Model Score (Altman Z'')", "Financial-distress model score (Altman Z'')").replace(' [GATE]', '').replace(' [TEXT]', '');
  /* Period label: Year 1–3 are trailing-twelve-month periods (Industry Map Step 6) */
  const pl = y => { const d = window.RF_APP && window.RF_APP.S && window.RF_APP.S.data; const p = d && d.periods && d.periods[y]; return p ? p.short : 'FY' + y; };
  window.RF_FMT = { pl, esc, val, money, input, big, STATUS, GREY_REASON, SUBCOL, labelColor, publicName };
})();
