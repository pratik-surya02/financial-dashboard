# RedFlag Terminal — forensic screen (Industry Map v2)

Type any SEC-registered ticker. The app reads the company's 10-K data from SEC EDGAR, splits revenue into the 45 sub-industries,
selects the flags with the Industry Map rules, grades Year 1–3 against the Flag Library thresholds and shows a per-year health score.

**Live:** deployed on Vercel from this repo (`public/` = dashboard, `api/index.py` = Python API).

**Vercel setup:** Root Directory `./` (recommended; uses `vercel.json` + `api/index.py`) **or** `backend`
(Vercel's FastAPI preset runs `backend/app/main.py` and serves `backend/public/`). Both work.
`backend/public/` is a copy of `public/` — after editing the dashboard run `python backend/scripts/sync_frontend.py`
(`backend/tests/test_frontend_copy.py` fails if they drift).

## Run locally
```bash
pip install -r requirements.txt
python backend/run_server.py        # then open http://localhost:8000
```
Set `SEC_USER_AGENT="RedFlag Terminal you@yourdomain.com"` (SEC requires a contact e-mail).
Optional: `ANTHROPIC_API_KEY` lets Claude tag revenue lines (forced choice from the 45 IDs, temperature 0); otherwise keyword rules are used.

## Change the rules without touching code
Edit `backend/data/RedFlag_Industry_Map.xlsx` (thresholds, Applies? Yes/No, Fill type, score settings), then run
```bash
python backend/scripts/build_library.py
```
and push. The engine reads thresholds and settings from the regenerated `library.json`.

## Where each rule lives
| Rule | File |
|---|---|
| Input rules (tags in order, Derived, TTM from 10-K + 10-Q + 8-K, latest filing, continuing ops, totals not parts, checks, two Greys, small base) | `backend/app/inputs.py` |
| One evaluator per distinct formula (318 formulas → all 1,569 active flags) | `backend/app/formulas.py` |
| Steps 1–5 (split, 20% gate, Financials/RE alone, categories by name, Sub-industry vs Companywide fill) and the score | `backend/app/engine.py` |
| Critical gate flags from filing text and 8-K items (material weakness, restatement, going concern, auditor change) | `backend/app/textflags.py` |
| Revenue table from the 10-K XBRL instance; tagging | `backend/app/segments.py`, `backend/app/taxonomy.py` |
| SEC / Yahoo clients | `backend/app/sec.py`, `backend/app/yahoo.py` |
| API | `backend/app/main.py` |

Automation status per flag is in the **Automation in the app** column of the Flag Library sheet:
1,264 calculated from XBRL, 62 critical gate flags read from filings, 243 need filing text or operating data and show Grey ("Needs filing text") until a text reader is added.

## API
- `POST /api/v1/analyze` `{"ticker":"PFE","tags":{"<revenue line>":"S4.3"},"forceSub":null}` — full graded report (reclassification optional)
- `GET /api/v1/analyze/{ticker}` · `GET /api/v1/quote/{ticker}` · `GET /api/v1/search?q=` · `GET /api/v1/health`

## Tests
`python backend/tests/test_v2.py` runs the full pipeline offline on Apple FY2021–FY2025 figures (needs fastapi installed).
