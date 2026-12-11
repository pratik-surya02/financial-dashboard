/* Flag explorer: filters (year, colour, category, source sub-industry, Grey reason, search, grouping) + detail drawer. */
(function () {
  const F = () => window.RF_FMT;
  const ORDER = { R: 0, Y: 1, G: 2, GREY: 3 };

  function matches(S, x, skip) {
    const fl = S.filters, r = x.results[S.year], f = F();
    if (skip !== 'status' && !fl.status.includes(r.status)) return false;
    if (skip !== 'cat' && fl.cat !== 'ALL' && x.catDisplay !== fl.cat) return false;
    if (skip !== 'src' && fl.src !== 'ALL' && x.sub !== fl.src) return false;
    if (skip !== 'grey' && fl.grey !== 'ALL' && (r.status !== 'GREY' || r.reason !== fl.grey)) return false;
    if (fl.q) {
      const t = (x.id + ' ' + f.publicName(x.name) + ' ' + x.catDisplay + ' ' + (x.formula || '')).toLowerCase();
      if (!t.includes(fl.q.toLowerCase())) return false;
    }
    if (fl.changed && new Set(S.data.years.map(y => x.results[y].status)).size < 2) return false;
    return true;
  }
  window.RFC.flagMatches = matches;

  function thrText(x, r) {
    if (r.status === 'GREY') return F().esc(F().GREY_REASON[r.reason] || 'Not assessable');
    const t = r.status === 'G' ? x.g : r.status === 'Y' ? x.y : x.r;
    return `${F().STATUS[r.status].word}: ${F().esc(t)}`;
  }

  function row(S, x) {
    const f = F(), r = x.results[S.year], d = S.data;
    const kIdx = d.selection.kept.findIndex(k => k.sub === x.sub);
    return `<div class="frow ${S.openFlag === x.id ? 'open' : ''}" data-flag="${x.id}">
      <div class="fid">${x.id}</div>
      <div class="fname">${f.esc(f.publicName(x.name))}${x.gate ? ' <span class="tag gate">critical</span>' : ''}<small>${f.esc(x.catDisplay)} · <span class="tag k${kIdx + 1}" style="padding:0 5px">${x.sub}</span></small></div>
      <div class="fval ${r.status === 'GREY' ? 'mute' : 'tc-' + r.status.toLowerCase()}">${r.status === 'GREY' ? 'Grey' : f.esc(f.val(r.value, r.unit) === '—' ? f.STATUS[r.status].word : f.val(r.value, r.unit))}</div>
      <div class="fthr">${thrText(x, r)}</div>
      <div class="yrdots">${d.years.map((y, i) => `<span class="s-${x.results[y].status}" title="${window.RF_FMT.pl(y)}: ${x.results[y].status}">Y${i + 1}</span>`).join('')}</div>
    </div>`;
  }

  window.RFC.Flags = function (S) {
    const d = S.data, f = F(), fl = S.filters;
    const shown = d.flags.filter(x => matches(S, x));
    const cnt = (key, val) => d.flags.filter(x => matches(S, x, key) && (key === 'status' ? x.results[S.year].status === val : true)).length;
    const cats = [...new Set(d.flags.map(x => x.catDisplay))];
    const greyReasons = [...new Set(d.flags.map(x => x.results[S.year]).filter(r => r.status === 'GREY').map(r => r.reason))];
    const toolbar = `<div class="filters">
      <div class="fgroup"><label>Signal</label>${['R', 'Y', 'G', 'GREY'].map(k => `<button class="chip c-${k} ${fl.status.includes(k) ? 'on' : ''}" data-status="${k}"><span class="dot bg-${k}"></span>${f.STATUS[k].word} <span class="n">${cnt('status', k)}</span></button>`).join('')}</div>
      <div class="fgroup"><label>Category</label><select class="sel" id="fCat"><option value="ALL">All categories</option>${cats.map(c => `<option${fl.cat === c ? ' selected' : ''}>${f.esc(c)}</option>`).join('')}</select></div>
      <div class="fgroup"><label>From</label><select class="sel" id="fSrc"><option value="ALL">All sub-industries</option>${d.selection.kept.map(k => `<option value="${k.sub}"${fl.src === k.sub ? ' selected' : ''}>${k.sub} ${f.esc(d.subNames[k.sub])}</option>`).join('')}</select></div>
      ${greyReasons.length ? `<div class="fgroup"><label>Grey reason</label><select class="sel" id="fGrey"><option value="ALL">Any</option>${greyReasons.map(g => `<option value="${g}"${fl.grey === g ? ' selected' : ''}>${f.esc(f.GREY_REASON[g] || g)}</option>`).join('')}</select></div>` : ''}
      <div class="fgroup"><input class="fsearch" id="fQ" placeholder="Search flags, formulas…" value="${f.esc(fl.q)}"></div>
      <div class="fgroup"><button class="chip ${fl.changed ? 'on' : ''}" data-toggle="changed">Changed colour across years</button></div>
      <div class="fgroup" style="margin-left:auto"><label>Group</label>${[['category', 'Category'], ['colour', 'Colour'], ['none', 'List']].map(([k, l]) => `<button class="chip ${fl.group === k ? 'on' : ''}" data-group="${k}">${l}</button>`).join('')}
        ${(fl.status.length < 4 || fl.cat !== 'ALL' || fl.src !== 'ALL' || fl.grey !== 'ALL' || fl.q || fl.changed) ? '<button class="chip" id="fReset">Clear filters</button>' : ''}</div>
    </div>`;
    let body = '';
    if (!shown.length) body = '<div class="empty">No flags match these filters.</div>';
    else if (fl.group === 'none') body = `<div class="cat">${shown.sort((a, b) => ORDER[a.results[S.year].status] - ORDER[b.results[S.year].status]).map(x => row(S, x)).join('')}</div>`;
    else {
      const groups = fl.group === 'colour' ? ['R', 'Y', 'G', 'GREY'].map(k => [f.STATUS[k].word + ' signals', shown.filter(x => x.results[S.year].status === k), null])
        : cats.map(c => [c, shown.filter(x => x.catDisplay === c), d.selection.categories.find(q => q.name === c)]);
      body = groups.filter(g => g[1].length).map(([name, list, cat]) => {
        const c = k => list.filter(x => x.results[S.year].status === k).length;
        const collapsed = S.collapsedGroups.has(name);
        return `<div class="cat"><div class="cat-h" data-groupname="${f.esc(name)}"><span class="num">${cat ? cat.num : ''}</span><span class="nm">${f.esc(name)}</span>
          ${cat ? `<span class="fill">${f.esc(cat.fill)} · ${cat.taken.join(' + ')}</span>` : ''}
          <span class="cnts">${['R', 'Y', 'G', 'GREY'].map(k => c(k) ? `<span><span class="dot bg-${k}"></span> ${c(k)}</span>` : '').join('')}<span class="mute">${collapsed ? '▸' : '▾'}</span></span></div>
          ${collapsed ? '' : list.sort((a, b) => fl.group === 'category' ? 0 : ORDER[a.results[S.year].status] - ORDER[b.results[S.year].status]).map(x => row(S, x)).join('')}</div>`;
      }).join('');
    }
    return `<div class="card mod"><div class="mod-h"><h3>Flags · ${window.RF_FMT.pl(S.year)}</h3><span class="sub">${shown.length} of ${d.flags.length} selected flags shown · click a flag for figures, formula and source</span></div>${toolbar}${body}</div>`;
  };

  window.RFC.Drawer = function (S) {
    const d = S.data, f = F(), x = d.flags.find(q => q.id === S.openFlag);
    if (!x) return '';
    const r = x.results[S.year];
    const figs = (r.figures || []);
    const kIdx = d.selection.kept.findIndex(k => k.sub === x.sub);
    const statement = r.status !== 'GREY' && r.value != null
      ? `${f.esc(f.publicName(x.name))} = <b>${f.esc(f.val(r.value, r.unit))}</b>. Source: SEC XBRL (10-K / 10-Q), ${f.esc(d.periods && d.periods[S.year] ? d.periods[S.year].label : '')}. ${f.STATUS[r.status].word} threshold: ${f.esc(r.status === 'G' ? x.g : r.status === 'Y' ? x.y : x.r)}.`
      : r.status === 'GREY' ? `Grey: not assessable from the filing — ${f.esc(r.detail)}` : f.esc(r.detail || '');
    return `<div class="drawer-bg" id="drawerBg"></div><aside class="drawer">
      <div style="display:flex;justify-content:space-between;gap:10px"><div><div class="mono mute xs">${x.id}</div><h2>${f.esc(f.publicName(x.name))}</h2></div>
        <button class="icon-btn" id="drawerClose">${window.RFC.icon('x', 16)}</button></div>
      <div class="co-tags"><span class="tag k${kIdx + 1}">${x.sub} ${f.esc(x.subName)}</span><span class="tag">${f.esc(x.catDisplay)}</span><span class="tag">${f.esc(x.fill)}</span>
        ${x.gate ? '<span class="tag gate">Critical flag — caps the score when Red</span>' : ''}</div>
      <div class="sec"><div class="quote">${statement}</div></div>
      <div class="sec"><h4>Year by year</h4><div class="ycards">${d.years.map((y, i) => { const q = x.results[y];
        return `<div class="s-${q.status}"><div class="l">Y${i + 1} · ${window.RF_FMT.pl(y)}</div><div class="v ${q.status === 'GREY' ? 'mute' : 'tc-' + q.status.toLowerCase()}">${q.status === 'GREY' ? 'Grey' : f.esc(q.value != null ? f.val(q.value, q.unit) : f.STATUS[q.status].word)}</div>
          <div class="d">${q.status === 'GREY' ? f.esc(f.GREY_REASON[q.reason] || '') : f.STATUS[q.status].word}</div></div>`; }).join('')}</div></div>
      ${r.quote ? `<div class="sec"><h4>Filing text (quoted)</h4><div class="quote">“${f.esc(r.quote)}”</div>${r.source ? `<div class="xs mute" style="margin-top:6px">${f.esc(r.source.form)} filed ${f.esc(r.source.filed)} · <a href="${r.source.url}" target="_blank" rel="noopener">Open filing ↗</a></div>` : ''}</div>` : ''}
      <div class="sec"><h4>Formula (in SEC filing terms)</h4><div class="formula">${f.esc(x.formula || '')}</div></div>
      <div class="sec"><h4>Default thresholds</h4><div class="thr3"><div class="st-g"><b>GREEN</b>${f.esc(x.g)}</div><div class="st-y"><b>YELLOW</b>${f.esc(x.y)}</div><div class="st-r"><b>RED</b>${f.esc(x.r)}</div></div></div>
      ${figs.length ? `<div class="sec"><h4>Figures used · ${window.RF_FMT.pl(S.year)} calculation</h4><table class="t"><thead><tr><th>Input</th><th>FY</th><th class="num">Value</th><th>Source</th></tr></thead><tbody>
        ${figs.map(g => `<tr><td>${f.esc(g.input)}</td><td class="mono">${g.year}</td><td class="num">${f.esc(f.input(g.value, g.unit))}</td>
          <td class="xs">${g.derived ? `<span class="tag drv">Derived</span> ${f.esc(g.fallback)}` : `<span class="mono">${f.esc(g.tag)}</span>`}${g.stale ? ' <span class="tag drv">earlier balance</span>' : ''}
            <div class="mute">${f.esc(g.method || '')}</div><div class="mute">${f.esc(g.form)}${g.filed ? ' filed ' + f.esc(g.filed) : ''}${g.end ? ' · to ' + f.esc(g.end) : ''}</div></td></tr>`).join('')}</tbody></table></div>` : ''}
      ${r.status === 'GREY' ? `<div class="sec"><h4>Why it is Grey</h4><div class="notes"><div>${f.esc(r.detail)}</div></div></div>` : ''}
      <div class="sec"><h4>Why it matters</h4><p class="small ink2" style="margin:0">${f.esc(x.why || '')}</p></div>
      <div class="sec"><h4>What Green tells you</h4><p class="small ink2" style="margin:0">${f.esc(x.greenMeans || '')}</p></div>
      <div class="sec"><h4>Inputs required</h4><p class="small mute" style="margin:0">${f.esc(x.inputs || '')}</p></div>
      <div class="sec"><button class="btn" data-report="${x.id}">Report an error in this flag</button></div>
    </aside>`;
  };
})();
