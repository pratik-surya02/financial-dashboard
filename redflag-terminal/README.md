# RedFlag Terminal — forensic screen (Industry Map v3)

Type any SEC-registered ticker (log-in is switched off for now: `REQUIRE_LOGIN` in `public/src/app.js`), and the app reads the company's 10-K, 10-Q and 8-K filings from SEC EDGAR, splits revenue
into the 45 sub-industries, selects the flags with the Industry Map rules, grades Year 1–3 (each a trailing-twelve-month window
ending on a quarter-end) against the Flag Library thresholds and shows a health score per year.

The rulebook is the **How the AI Uses This** sheet of `backend/data/RedFlag_Industry_Map.xlsx` (Parts A–E). If the code and the
sheet disagree, the sheet wins and the code is changed.

## Deploy on Vercel
Root Directory: `redflag-terminal` (this folder; uses `vercel.json` + `api/index.py`) **or** `redflag-terminal/backend`
(Vercel's FastAPI preset runs `backend/app/main.py` and serves `backend/public/`). Both work.

Environment variables (Project → Settings → Environment Variables):

| Variable | Needed for | Example |
|---|---|---|
| `SEC_USER_AGENT` | SEC requires a contact e-mail | `RedFlag Terminal team@gmail.com` |
| `DATABASE_URL` | **Accounts on Vercel.** Without it, users are kept in SQLite under /tmp and are lost on every cold start. Free Postgres: Vercel → Storage → Neon, which sets this for you. | `postgres://user:pass@host/db?sslmode=require` |
| `AUTH_SECRET` | Signs log-in tokens (any long random string) | `openssl rand -hex 32` |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `MAIL_FROM` | Welcome e-mail. With Gmail: turn on 2-step verification, create an App password, use it as `SMTP_PASS`. | `smtp.gmail.com`, `587`, `team@gmail.com`, `abcd efgh ijkl mnop`, `RedFlag Terminal <team@gmail.com>` |
| `RESEND_API_KEY` | Alternative to SMTP for the welcome e-mail | `re_...` |
| `APP_URL` | Link in the welcome e-mail (defaults to the site that made the request) | `https://redflag.vercel.app` |
| `WELCOME_EMAIL_ALL=1` | Send the welcome e-mail to every sign-up, not only Gmail addresses | |
| `GEMINI_API_KEY` | **Free AI filing reader** (Google AI Studio → Get API key; no card). Used when `ANTHROPIC_API_KEY` is not set. Optional `GEMINI_MODEL` (default `gemini-flash-lite-latest`; free keys allow a limited number of requests a day, and the app uses one request per company). | `AIza...` |
| `ANTHROPIC_API_KEY` | **The AI filing reader (paid, preferred when set).** Reads the 10-K, latest 10-Q and 8-Ks of each window for every [TEXT] flag (and tags revenue lines). Without it those flags stay Grey. | `sk-ant-...` |
| `RF_TEXT_MODEL` | Optional: model for the filing reader (default `claude-sonnet-5-5`) | `claude-haiku-5-5` |

`GET /api/v1/health` shows whether accounts use Postgres and whether the welcome e-mail is configured.

`backend/public/` is a copy of `public/`: after editing the dashboard run `python backend/scripts/sync_frontend.py`
(`backend/tests/test_frontend_copy.py` fails if they drift).

## Run locally
```bash
pip install -r requirements.txt
python backend/run_server.py        # then open http://localhost:8000
```

## Change the rules without touching code
Edit `backend/data/RedFlag_Industry_Map.xlsx` (thresholds, Applies?, Fill type, Period basis, score settings 1–9), then run
`python backend/scripts/build_library.py` and push.

## Where each rule lives
| Rulebook part | File |
|---|---|
| Part B periods (B1 anchor, B3 period lengths, B4 TTM, B6 single quarter, B7 balances, B8 AVG5 / AVG(n) / AVG2, B10 share counts, B11 10-K-only inputs) and Part C inputs (C1 tag order, C2 tag-chain alerts, C3 Derived / Derived (residual), C4 parts, C5 continuing ops, C7 zero rule, C8 Not applicable, C11 checks) | `backend/app/inputs.py` |
| One evaluator per distinct formula | `backend/app/formulas.py` |
| Part A selection, Part D grading (D1 custom thresholds, D3 trend rule), C10 Grey reasons, Part E score (per-year revenue weights, cap, Low coverage) | `backend/app/engine.py` |
| AI filing reader for every [TEXT] flag: collects the 10-K, latest 10-Q and 8-Ks (with Exhibit 99.1 for non-GAAP) of each window, sends the matching passages with the flag's formula, thresholds and Text Flag Rule, rejects any answer whose quote is not in the filing, and grades the value in code | `backend/app/textai.py` |
| B12 / D4 text and event flags: gate flags, and rule-based fallback readers for useful-life changes, regulatory actions, supervisory actions, FDA events, covenant waivers, cost-classification changes, AFS→HTM transfers (each quotes its sentence) | `backend/app/textflags.py` |
| 10-K XBRL instance: revenue table (all fiscal-year columns), Level 3 assets, major-customer concentration | `backend/app/segments.py` |
| Accounts (PBKDF2 passwords, signed tokens, saved watchlist / thresholds / classification) and welcome e-mail | `backend/app/auth.py`, `backend/app/mailer.py` |
| API | `backend/app/main.py` |

**Rule B11 guard:** a 10-K figure is carried into a quarter-end window only for an input the company does not report in its 10-Qs
(checked against the filings) and never for quarterly items such as revenue, receivables or total assets. The value is labelled
"Includes FYxxxx 10-K data".

How each flag is calculated is in the **How the app calculates it** column (R) of the Flag Library sheet.

## API
- `POST /api/v1/auth/signup` `{name, email, password}` · `POST /api/v1/auth/login` · `GET /api/v1/auth/me` · `PUT /api/v1/auth/prefs`
- `POST /api/v1/analyze` `{"ticker":"PFE","tags":{"<revenue line>":"S4.3"},"forceSub":null,"thresholds":{"S4.1-01-1":{"g":"≤ 20%","y":"≤ 35%","r":"> 35%"}}}`
- `GET /api/v1/analyze/{ticker}` · `GET /api/v1/quote/{ticker}` · `GET /api/v1/search?q=` · `GET /api/v1/health`

## Tests
```bash
python backend/tests/test_workbook_sync.py  # fails if a workbook formula changed without its evaluator (then --update)
python backend/tests/test_rulebook_v4.py    # R9, R11, C7, C8, C13, C14, C15, C17, C18, C19, C21 and the rewritten formulas
python backend/tests/test_textai.py    # AI reader: quote check, code grading, 'nothing found' per the sheet, 8-K list, cache
python backend/tests/test_rules.py     # rulebook: B4, B8, B10, B11 (and its guard), C2, C7, D1, D3, Part E worked example 4
python backend/tests/test_values.py    # 15 ratios checked by hand (Beneish, Altman, …)
python backend/tests/test_v2.py        # full pipeline offline (needs fastapi)
```
