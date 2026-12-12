/* Log-in / create-account screen. The left side shows what a flag looks like (Public Wording sheet example). */
(function () {
  const V = window.RFV = window.RFV || {};
  V.Auth = function (A) {
    const e = window.RF_FMT.esc, signup = A.mode === 'signup';
    return `<div class="auth">
      <section class="auth-side" aria-label="About RedFlag Terminal">
        <div class="brand"><span class="mark" aria-hidden="true"></span>RedFlag Terminal</div>
        <div>
          <h1>Read the filings the way a forensic accountant does.</h1>
          <p class="lede">Type a ticker. The terminal pulls the company's 10-K, 10-Q and 8-K filings from SEC EDGAR, picks the red flags that fit its business,
            and grades each one for the last three trailing-twelve-month periods. Every figure links back to the filing it came from.</p>
        </div>
        <figure class="paper" aria-label="Example flag">
          <div class="ph"><b>Operating cash flow vs net income</b><span class="sig R"><i aria-hidden="true"></i>Red</span></div>
          <table><tbody>
            <tr><td>Net cash from operating activities, TTM</td><td>$1,240M<span class="tick" title="Traced to filing">✓</span></td></tr>
            <tr><td>Net income, TTM</td><td>$2,000M<span class="tick" title="Traced to filing">✓</span></td></tr>
            <tr><td>Operating cash flow ÷ net income</td><td>0.62</td></tr>
            <tr><td>Red limit</td><td>below 0.70</td></tr>
          </tbody></table>
          <div class="src">Illustrative figures. Source shown on every flag: 10-K or 10-Q, the period it covers and the XBRL tag read.</div>
        </figure>
        <div class="auth-facts"><div><b>45</b>sub-industries</div><div><b>1,620</b>flags in the library</div><div><b>3</b>years, each a TTM window</div></div>
      </section>
      <main class="auth-main">
        <div class="auth-card">
          <h2>${signup ? 'Create your account' : 'Welcome back'}</h2>
          <p class="mute" style="margin:0">${signup ? 'Save your watchlist and your own thresholds. Gmail sign-ups get a welcome email.' : 'Log in to open the terminal.'}</p>
          <div class="seg" role="tablist" aria-label="Account">
            <button role="tab" aria-selected="${!signup}" data-auth="login">Log in</button>
            <button role="tab" aria-selected="${signup}" data-auth="signup">Create account</button>
          </div>
          <form class="auth-form" id="authForm" novalidate>
            ${A.error ? `<div class="form-err" role="alert">${e(A.error)}</div>` : ''}
            ${signup ? `<div class="field"><label for="aName">Full name</label><input class="input" id="aName" name="name" autocomplete="name" required value="${e(A.name || '')}"></div>` : ''}
            <div class="field"><label for="aEmail">Email</label><input class="input" id="aEmail" name="email" type="email" autocomplete="email" required value="${e(A.email || '')}"></div>
            <div class="field"><label for="aPw">Password</label>
              <div class="pw"><input class="input" id="aPw" name="password" type="password" autocomplete="${signup ? 'new-password' : 'current-password'}" required minlength="8">
              <button type="button" class="btn ghost sm" id="pwToggle" aria-label="Show password">Show</button></div>
              ${signup ? '<span class="xs mute">At least 8 characters, with a letter and a number.</span>' : ''}</div>
            <button class="btn primary" type="submit" ${A.busy ? 'disabled' : ''}>${A.busy ? (signup ? 'Creating account…' : 'Logging in…') : (signup ? 'Create account' : 'Log in')}</button>
          </form>
          <p class="legal-sm">Information only. Not investment advice. RedFlag Terminal screens public SEC filings against default thresholds;
            a signal is not an accusation or an opinion on any company.</p>
        </div>
      </main>
    </div>`;
  };
})();
