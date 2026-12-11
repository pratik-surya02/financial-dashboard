/* Methodology, Flag Library browser, Watchlist, Audit Reports, Report-an-error dialog. */
(function () {
  const F = () => window.RF_FMT;
  const ls = { get(k, d) { try { return JSON.parse(localStorage.getItem(k)) || d; } catch (e) { return d; } }, set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} } };
  window.RF_LS = ls;

  window.RFC.Methodology = function (S, lib) {
    const f = F(), set = lib ? lib.settings : null;
    return `<div class="card mod method"><div class="mod-h"><h3>Methodology</h3><span class="sub">from RedFlag_Industry_Map.xlsx — code does every calculation; the AI only tags revenue lines and reads filing text</span></div>
      <h4>Choosing the flags</h4><ol>
        <li><b>Revenue split.</b> Each 10-K revenue line gets a sub-industry ID (45 fixed IDs). Lines sharing an ID are added together; share = sub-industry total ÷ total revenue of all lines.</li>
        <li><b>20% gate</b> on sub-industry totals (never single lines). Under 20% = no own flags, but the revenue still counts. If none reaches 20%, only the largest is kept.</li>
        <li><b>Financials / Real Estate.</b> If the largest sub-industry is a bank, insurer, lender or REIT it is used alone (12 categories × 3). Otherwise such a sub-industry is ignored.</li>
        <li><b>Categories.</b> The 12 categories of each kept main industry, combined by name (a Tech + Healthcare company has 13).</li>
        <li><b>Fill.</b> Sub-industry categories take 3 flags from every kept sub-industry whose Applies? says Yes; Companywide categories take 3 flags from the kept sub-industry with the larger revenue share.</li>
        <li><b>Grade</b> Year 1, 2 and 3 (trailing-twelve-month periods) against the Green / Yellow / Red thresholds. Missing input = Grey (never guessed).</li></ol>
      <h4>How every number is obtained (input rules)</h4><ul>
        <li>Tags are tried in order; the first with a value wins. If none, the fallback formula is used and the value is labelled <b>Derived</b>. Reported always wins.</li>
        <li><b>TTM basis (Step 6):</b> Year 3 = trailing twelve months to the latest reported quarter; Year 2 = 12 months earlier; Year 1 = 24 months earlier. Income-statement and cash-flow figures are the sum of the last four quarters (latest year-to-date + last fiscal year − prior-year year-to-date), from 10-K, 10-Q and 8-K XBRL. Balances are taken at the period end; AVG5 = average of the five quarter-end balances.</li>
        <li>When a year appears in several filings, the most recent filing's value is used.</li>
        <li>If discontinued operations appear in any year used, income-statement and cash-flow figures come from continuing operations for all years.</li>
        <li>Totals, never parts (SG&A is never G&A alone). A part that has not appeared in five years of filings counts as zero.</li>
        <li>Only audited figures: free cash flow = operating cash flow − gross capex; no adjusted EBITDA or adjusted earnings.</li>
        <li>Checks: revenue = sum of line items (±0.5%); operating income + non-operating = pre-tax (±1%); net income = pre-tax − tax (±3%); net income ÷ diluted shares = diluted EPS (±2%); assets = liabilities + equity. A failed check turns every flag using that input Grey.</li>
        <li>Two kinds of Grey: <b>Not applicable</b> (item absent from five years of filings) and <b>Not found in filing data</b>. Growth flags with a starting amount under 1% of revenue or total assets are Grey: <b>Starting amount too small</b>.</li></ul>
      <h4>Health score</h4>${set ? `<div class="kv">
        <div>Points</div><div>Green ${set.pointsGreen} · Yellow ${set.pointsYellow} · Red ${set.pointsRed}; Grey flags get no points and are left out of every count.</div>
        <div>Sub-industry score</div><div>Average points of its graded flags (Companywide flags belong to the sub-industry that supplied them).</div>
        <div>Weight</div><div>Revenue share ÷ combined share of kept sub-industries. If a kept sub-industry has no graded flag in a year, its weight is shared out among the others.</div>
        <div>Critical-flag cap</div><div>${set.criticalCap} when material weakness, restatement / going concern / auditor change, or the combined controls flag is Red.</div>
        <div>Confidence</div><div>Low confidence when graded ÷ selected is below ${Math.round(set.lowConfidence * 100)}%.</div>
        <div>Labels</div><div>Strong ≥ ${set.bandStrong} · Watch ≥ ${set.bandWatch} · Weak ≥ ${set.bandWeak} · Danger below.</div></div>` : ''}
      <h4>Public wording</h4><ul>${lib ? lib.publicWording.map(w => `<li><b>${f.esc(w.area)}:</b> ${f.esc(w.rule)}</li>`).join('') : ''}</ul></div>`;
  };

  window.RFC.Library = function (S, lib) {
    const f = F();
    if (!lib) return '<div class="card empty">Loading the Flag Library…</div>';
    const L = S.lib;
    const subs = lib.subIndustries.filter(s => L.ind === 'ALL' || s.industry === L.ind);
    const rows = lib.flags.filter(x => (L.ind === 'ALL' || x.industry === L.ind) && (L.sub === 'ALL' || x.sub === L.sub) && (L.cat === 'ALL' || String(x.cat) === L.cat)
      && (L.applies === 'ALL' || x.applies === L.applies)
      && (!L.q || (x.id + ' ' + (x.name || '') + ' ' + (x.formula || '') + ' ' + x.catName).toLowerCase().includes(L.q.toLowerCase())));
    return `<div class="card mod"><div class="mod-h"><h3>Flag Library</h3><span class="sub">${lib.flags.length} flags · ${lib.subIndustries.length} sub-industries · ${lib.industries.length} main industries · source ${f.esc(lib.source)}</span></div>
      <div class="filters">
        <div class="fgroup"><label>Industry</label><select class="sel" id="lInd"><option value="ALL">All</option>${lib.industries.map(i => `<option${L.ind === i ? ' selected' : ''}>${f.esc(i)}</option>`).join('')}</select></div>
        <div class="fgroup"><label>Sub-industry</label><select class="sel" id="lSub"><option value="ALL">All</option>${subs.map(s => `<option value="${s.id}"${L.sub === s.id ? ' selected' : ''}>${s.id} ${f.esc(s.name)}</option>`).join('')}</select></div>
        <div class="fgroup"><label>Category #</label><select class="sel" id="lCat"><option value="ALL">All</option>${Array.from({ length: 12 }, (_, i) => `<option${L.cat === String(i + 1) ? ' selected' : ''}>${i + 1}</option>`).join('')}</select></div>
        <div class="fgroup"><label>Applies?</label>${['ALL', 'Yes', 'No'].map(a => `<button class="chip ${L.applies === a ? 'on' : ''}" data-applies="${a}">${a === 'ALL' ? 'All' : a}</button>`).join('')}</div>
        <div class="fgroup"><input class="fsearch" id="lQ" placeholder="Search name, formula, ID…" value="${f.esc(L.q)}"></div>
        <span class="small mute" style="margin-left:auto">${rows.length} match${rows.length === 1 ? '' : 'es'}</span></div>
      <div class="lib-wrap"><table class="t"><thead><tr><th>ID</th><th>Sub-industry</th><th>Category</th><th>Fill</th><th>Red flag</th><th>Formula</th><th>Green</th><th>Yellow</th><th>Red</th></tr></thead><tbody>
      ${rows.slice(0, 400).map(x => `<tr class="${x.applies === 'No' ? 'dim' : ''}"><td class="mono xs">${x.id}</td><td class="xs">${x.sub} ${f.esc(x.subName)}</td><td class="xs">${x.cat} ${f.esc(x.catName)}</td>
        <td class="xs">${f.esc(x.fill)}${x.applies === 'No' ? ' · No' : ''}</td><td>${x.name ? f.esc(f.publicName(x.name)) : `<span class="mute">${f.esc(x.note || 'Does not apply')}</span>`}</td>
        <td class="xs mono">${f.esc(x.formula || '')}</td><td class="xs tc-g">${f.esc(x.g || '')}</td><td class="xs tc-y">${f.esc(x.y || '')}</td><td class="xs tc-r">${f.esc(x.r || '')}</td></tr>`).join('')}
      </tbody></table>${rows.length > 400 ? '<div class="empty">Showing the first 400 — narrow the filters.</div>' : ''}</div></div>`;
  };

  window.RFC.Watchlist = function (S) {
    const f = F(), wl = ls.get('rf:watchlist2', []);
    return `<div class="card mod"><div class="mod-h"><h3>Watchlist</h3><span class="sub">saved in this browser · click to open</span></div>
      ${wl.length ? `<table class="t"><thead><tr><th>Ticker</th><th>Company</th><th>Screen</th>${['Y1', 'Y2', 'Y3'].map(y => `<th class="num">${y}</th>`).join('')}<th>Saved</th><th></th></tr></thead><tbody>
      ${wl.map(w => `<tr data-open="${f.esc(w.ticker)}" style="cursor:pointer"><td class="mono"><b>${f.esc(w.ticker)}</b></td><td>${f.esc(w.name)}</td><td class="xs">${f.esc(w.profile)}</td>
        ${w.scores.map(s => `<td class="num" style="color:${f.labelColor(s.label)}">${s.final == null ? '—' : Math.round(s.final)}</td>`).join('')}
        <td class="xs mute">${new Date(w.at).toLocaleDateString()}</td><td><button class="btn ghost" data-wldel="${f.esc(w.ticker)}">Remove</button></td></tr>`).join('')}</tbody></table>`
        : '<div class="empty">Nothing saved yet — analyze a ticker and press Watch.</div>'}</div>`;
  };
  window.RFC.Watchlist.add = function (S) {
    const d = S.data, wl = ls.get('rf:watchlist2', []).filter(w => w.ticker !== d.ticker);
    wl.unshift({ ticker: d.ticker, name: d.name, profile: d.selection.kept.map(k => `${k.sub} ${Math.round(k.share * 100)}%`).join(' + '),
      scores: d.years.map(y => ({ final: d.scores[y].final, label: d.scores[y].label })), at: Date.now() });
    ls.set('rf:watchlist2', wl.slice(0, 100));
  };
  window.RFC.Watchlist.remove = t => ls.set('rf:watchlist2', ls.get('rf:watchlist2', []).filter(w => w.ticker !== t));

  window.RFC.Reports = function () {
    const f = F(), rep = ls.get('rf:reports2', []);
    return `<div class="card mod"><div class="mod-h"><h3>Audit reports</h3><span class="sub">PDFs exported from this browser · click to reopen</span></div>
      ${rep.length ? `<table class="t"><thead><tr><th>Ticker</th><th>Fiscal years</th><th class="num">Latest score</th><th>Exported</th></tr></thead><tbody>
      ${rep.map(r => `<tr data-open="${f.esc(r.ticker)}" style="cursor:pointer"><td class="mono"><b>${f.esc(r.ticker)}</b></td><td>${f.esc(r.fy)}</td><td class="num">${r.score == null ? '—' : r.score}</td><td class="xs mute">${new Date(r.at).toLocaleString()}</td></tr>`).join('')}</tbody></table>`
        : '<div class="empty">No reports exported yet.</div>'}</div>`;
  };
  window.RFC.Reports.log = d => { const r = ls.get('rf:reports2', []); const y = d.years[d.years.length - 1];
    r.unshift({ ticker: d.ticker, fy: `${window.RF_FMT.pl(d.years[0])}–${window.RF_FMT.pl(y)}`, score: d.scores[y].final == null ? null : Math.round(d.scores[y].final), at: Date.now() }); ls.set('rf:reports2', r.slice(0, 50)); };

  window.RFC.ReportError = function (S) {
    const f = F(), d = S.data;
    const text = `Ticker: ${d ? d.ticker : ''}\nFlag: ${S.reportFlag || '(whole report)'}\nFiscal year: ${window.RF_FMT.pl(S.year || '')}\nFiling: ${d ? d.form + ' filed ' + d.filed : ''}\n\nWhat looks wrong (and the figure in the filing):\n`;
    return `<div class="modal" id="modal"><div class="box"><div class="mod-h"><h3>Report an error</h3><div class="right"><button class="icon-btn" id="modalClose">${window.RFC.icon('x', 14)}</button></div></div>
      <p class="small ink2" style="margin-top:0">Every report is logged, checked against the filing and corrected with a correction date. Copy the text below and open an issue.</p>
      <textarea id="errText">${f.esc(text)}</textarea>
      <div style="display:flex;gap:8px;margin-top:10px"><button class="btn" id="errCopy">Copy text</button>
      <a class="btn primary" href="https://github.com/PURIISCUTE/red-flag/issues/new" target="_blank" rel="noopener" style="text-decoration:none">Open an issue ↗</a></div></div></div>`;
  };
})();
