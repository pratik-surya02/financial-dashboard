/* exportAuditPDF(state) — multi-page audit report.
   Page 1: header, company, data freshness, scores for all three years, revenue split, executive summary, notice.
   Page 2+: every selected flag with Year 1–3 colours and values, thresholds, source / Grey reason.
   Uses jsPDF + autoTable from cdnjs; falls back to a print-ready page if they did not load. */
(function () {
  const COL = { G: [23, 132, 90], Y: [183, 134, 11], R: [194, 54, 47], GREY: [140, 153, 169], NA: [170, 180, 192] };
  const strip = h => h.replace(/<[^>]+>/g, '');
  const NOTICE = 'Information is drawn only from public SEC filings and is provided for general information. It is a screen based on calculated ratios and default thresholds, not an accusation, opinion on any company\'s conduct, or investment advice. Figures can be wrong because of data extraction. Check the filing.';

  function flagRows(d) {
    const f = window.RF_FMT;
    return d.flags.map(x => {
      const cells = d.years.map(y => { const r = x.results[y]; return r.status === 'GREY' ? 'Grey' : `${f.WORD[r.status]} ${f.val(r.value, r.unit)}`; });
      const last = x.results[d.years[d.years.length - 1]];
      return [x.id, x.catDisplay, f.publicName(x.name), x.sub, ...cells, `G ${x.g} · R ${x.r}`, last.status === 'GREY' ? last.detail : `${d.form} ${window.RF_FMT.pl(d.years[d.years.length - 1])}`];
    });
  }

  function viaJsPDF(d, summary) {
    const { jsPDF } = window.jspdf, f = window.RF_FMT;
    const doc = new jsPDF({ unit: 'pt', format: 'a4', orientation: 'landscape' });
    const W = doc.internal.pageSize.getWidth(), H = doc.internal.pageSize.getHeight();
    doc.setFillColor(19, 35, 58); doc.rect(0, 0, W, 58, 'F');
    doc.setTextColor(255, 255, 255); doc.setFont('helvetica', 'bold'); doc.setFontSize(17); doc.text('RedFlag Terminal: forensic screen', 36, 36);
    doc.setTextColor(200, 205, 215); doc.setFontSize(9); doc.setFont('helvetica', 'normal');
    doc.text(`Generated ${d.generated.slice(0, 10)} · Year 3 = ${d.periods[d.years[d.years.length - 1]].label} · latest 10-K filed ${d.filed}`, W - 36, 36, { align: 'right' });
    doc.setTextColor(20, 20, 20); doc.setFont('helvetica', 'bold'); doc.setFontSize(18); doc.text(`${d.ticker} — ${d.name}`, 36, 92);
    doc.setFont('helvetica', 'normal'); doc.setFontSize(9.5); doc.setTextColor(90, 90, 90);
    doc.text(`SIC ${d.sic} ${d.sicName || ''} · CIK ${d.cik} · Revenue split: ${d.selection.shares.map(s => `${s.sub} ${(s.share * 100).toFixed(1)}%`).join(', ')}${d.overridden || d.forceSub ? ' (user reclassification)' : ''}`, 36, 108);
    let x = 36;
    d.years.forEach(y => {
      const s = d.scores[y]; const col = s.band === 'Strong' ? COL.G : s.band === 'Watch' ? COL.Y : s.band ? COL.R : COL.GREY;
      doc.setFillColor(...col); doc.roundedRect(x, 122, 150, 64, 6, 6, 'F'); doc.setTextColor(255, 255, 255);
      doc.setFont('helvetica', 'bold'); doc.setFontSize(9); doc.text(`${window.RF_FMT.pl(y)}`, x + 10, 138);
      doc.setFontSize(24); doc.text(s.final == null ? '—' : String(Math.round(s.final)), x + 10, 166);
      doc.setFontSize(9); doc.text(`${s.label || ''}`, x + 60, 160);
      doc.setFont('helvetica', 'normal'); doc.setFontSize(8); doc.text(`${s.graded}/${s.selected} graded${s.capApplied ? ' · cap applied' : ''}`, x + 60, 174);
      x += 160;
    });
    doc.setTextColor(40, 40, 40); doc.setFont('helvetica', 'bold'); doc.setFontSize(12); doc.text('Executive summary', 36, 212);
    doc.setFont('helvetica', 'normal'); doc.setFontSize(9.5); let y = 228;
    summary.forEach(b => { const ln = doc.splitTextToSize('• ' + strip(b), W - 72); doc.text(ln, 36, y); y += ln.length * 12 + 4; });
    doc.autoTable({ startY: y + 6, head: [['Sub-industry', 'Share', 'Kept', ...d.years.map((yy, i) => 'Year ' + (i + 1) + ' score')]],
      body: d.selection.shares.map(s => { const k = d.selection.kept.find(q => q.sub === s.sub);
        return [`${s.sub} ${d.subNames[s.sub]}`, (s.share * 100).toFixed(1) + '%', k ? 'Yes' : 'No (under 20% or not mixed)',
          ...d.years.map(yy => { const p = d.scores[yy].subs.find(q => q.sub === s.sub); return p && p.score != null ? Math.round(p.score) + ` (w ${(p.weight * 100).toFixed(0)}%)` : '—'; })]; }),
      styles: { fontSize: 8 }, headStyles: { fillColor: [19, 35, 58] } });
    doc.setFontSize(7.5); doc.setTextColor(110, 110, 110);
    doc.text(doc.splitTextToSize('Health score: a summary of how many selected flags crossed default thresholds — not a rating, grade or opinion on the company. Information only. Not investment advice. Default thresholds.', W - 72), 36, doc.lastAutoTable.finalY + 16);
    doc.addPage();
    doc.setFont('helvetica', 'bold'); doc.setFontSize(12); doc.setTextColor(20, 20, 20); doc.text('Itemised flags (Year 1 – Year 3)', 36, 36);
    doc.autoTable({ startY: 46, head: [['ID', 'Category', 'Flag', 'From', ...d.years.map(yy => window.RF_FMT.ps(yy)), 'Thresholds', 'Source / Grey reason']],
      body: flagRows(d), styles: { fontSize: 6.8, cellPadding: 3, overflow: 'linebreak' }, headStyles: { fillColor: [19, 35, 58] },
      columnStyles: { 0: { cellWidth: 52 }, 1: { cellWidth: 74 }, 2: { cellWidth: 130 }, 3: { cellWidth: 32 }, 7: { cellWidth: 120 }, 8: { cellWidth: 130 } },
      didParseCell: c => { if (c.section === 'body' && c.column.index >= 4 && c.column.index < 4 + d.years.length) {
        const st = d.flags[c.row.index].results[d.years[c.column.index - 4]].status; c.cell.styles.textColor = COL[st]; c.cell.styles.fontStyle = 'bold'; } } });
    const pages = doc.internal.getNumberOfPages();
    for (let i = 1; i <= pages; i++) { doc.setPage(i); doc.setFontSize(6.5); doc.setTextColor(120, 120, 120);
      doc.text(doc.splitTextToSize(NOTICE, W - 140), 36, H - 22); doc.text(`Page ${i} of ${pages}`, W - 36, H - 14, { align: 'right' }); }
    doc.save(`RedFlag_${d.ticker}_${d.periods[d.years[d.years.length - 1]].end}.pdf`);
  }

  function viaPrint(d, summary) {
    const f = window.RF_FMT, e = f.esc;
    const html = `<!DOCTYPE html><html><head><title>RedFlag ${e(d.ticker)}</title><style>body{font:11px/1.4 Helvetica,Arial,sans-serif;margin:28px;color:#111}
      h1{color:#13233A;margin:0}table{width:100%;border-collapse:collapse;margin-top:8px}th,td{border-bottom:1px solid #ddd;padding:4px;text-align:left;vertical-align:top}
      th{background:#13233A;color:#fff}.G{color:#17845A}.Y{color:#B7860B}.R{color:#C2362F}.GREY{color:#8C99A9}.pb{page-break-before:always}.n{font-size:9px;color:#666;margin-top:18px}</style></head><body>
      <h1>RedFlag Terminal: forensic screen</h1><h2>${e(d.ticker)} — ${e(d.name)}</h2>
      <p>Latest filing: ${e(d.form)} filed ${e(d.filed)} · Generated ${e(d.generated.slice(0, 10))}</p>
      <p>${d.years.map(y => `${window.RF_FMT.pl(y)}: <b>${d.scores[y].final == null ? '—' : Math.round(d.scores[y].final)}</b> ${e(d.scores[y].label || '')}`).join(' · ')}</p>
      <ul>${summary.map(b => '<li>' + b + '</li>').join('')}</ul><div class="pb"></div>
      <table><tr><th>ID</th><th>Category</th><th>Flag</th><th>From</th>${d.years.map(y => '<th>' + window.RF_FMT.ps(y) + '</th>').join('')}<th>Thresholds</th><th>Source</th></tr>
      ${flagRows(d).map((r, i) => '<tr>' + r.map((c, j) => `<td class="${j >= 4 && j < 4 + d.years.length ? d.flags[i].results[d.years[j - 4]].status : ''}">${e(c)}</td>`).join('') + '</tr>').join('')}</table>
      <p class="n">${e(NOTICE)}</p><script>onload=()=>print()<\/script></body></html>`;
    const w = window.open('', '_blank'); if (!w) return false; w.document.write(html); w.document.close(); return true;
  }

  window.exportAuditPDF = function (d, year) {
    if (!d) return { ok: false, msg: 'Analyze a ticker first.' };
    const summary = window.RF_SUMMARY(d, year);
    try { if (window.jspdf && window.jspdf.jsPDF && window.jspdf.jsPDF.API.autoTable) { viaJsPDF(d, summary); return { ok: true, msg: 'PDF downloaded.' }; } }
    catch (err) { console.error(err); }
    return viaPrint(d, summary) ? { ok: true, msg: 'Opened a print-ready report — choose "Save as PDF".' } : { ok: false, msg: 'Pop-up blocked — allow pop-ups to export.' };
  };
})();
