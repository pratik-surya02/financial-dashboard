/* Live share-price chart (TradingView embed, streams while the market is open). Mounted into #tv-chart. */
(function () {
  const EXCH = { Nasdaq: 'NASDAQ', NASDAQ: 'NASDAQ', NYSE: 'NYSE', 'NYSE American': 'AMEX', 'NYSE Arca': 'AMEX', CBOE: 'CBOE' };
  window.RF_CHART = {
    mount(d) {
      const el = document.getElementById('tv-chart'); if (!el || !d) return;
      const ex = EXCH[d.exchange] || EXCH[(d.exchange || '').toUpperCase()];
      const sym = (ex ? ex + ':' : '') + d.ticker.replace('-', '.');
      if (el.dataset.sym === sym) return;
      el.dataset.sym = sym; el.innerHTML = '';
      const c = document.createElement('div'); c.className = 'tradingview-widget-container'; c.style.height = '100%';
      const w = document.createElement('div'); w.className = 'tradingview-widget-container__widget'; w.style.height = '100%'; c.appendChild(w);
      const sc = document.createElement('script'); sc.src = 'https://s3.tradingview.com/external-embedding/embed-widget-advanced-chart.js'; sc.async = true;
      sc.text = JSON.stringify({ autosize: true, symbol: sym, range: '12M', timezone: 'America/New_York', theme: 'light', style: '3', locale: 'en',
        backgroundColor: 'rgba(255,255,255,1)', gridColor: 'rgba(19,35,58,0.06)', hide_side_toolbar: true, allow_symbol_change: false, save_image: false, calendar: false });
      // if the chart provider is blocked (ad blocker, network), say so instead of leaving a blank box
      sc.onerror = () => { el.innerHTML = `<div class="empty" style="height:auto;padding:28px 18px">The live chart could not load here. <a href="https://finance.yahoo.com/quote/${encodeURIComponent(d.ticker)}" target="_blank" rel="noopener">Open the chart on Yahoo Finance</a>.</div>`; el.style.height = 'auto'; };
      c.appendChild(sc); el.appendChild(c);
    }
  };
})();
