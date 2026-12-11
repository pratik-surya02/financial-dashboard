"""RedFlag Terminal API (Industry Map v2).

POST /api/v1/analyze {"ticker": "PFE", "tags": {"<line name>": "S4.3", ...}, "forceSub": "S4.1"}
GET  /api/v1/analyze/{ticker}            same, without overrides (handy for links and checks)
GET  /api/v1/quote/{ticker}              live price / change / market cap (Yahoo Finance)
GET  /api/v1/search?q=PF                 ticker autocomplete from SEC's ticker list
GET  /api/v1/health
The dashboard lives in ../public (served by Vercel's CDN, or by this app when run locally)."""
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import engine, extract, sec, segments, store, textflags, yahoo
from .inputs import INPUTS, Resolver
from .taxonomy import SUB_NAMES, sic_anchor

app = FastAPI(title="RedFlag Terminal API", version="2.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

TABLE_INPUTS = ["rev", "cogs", "gp", "sga", "rnd", "ebit", "intexp", "nonop", "pretax", "tax", "ni", "eps", "dil",
                "cfo", "capex", "da", "sbc", "buyb", "div", "acq",
                "cash", "sti", "ar", "inv", "ca", "ppe", "goodwill", "intang", "ta", "cl", "ap", "ltd", "stb", "tl", "eq"]


class AnalyzeRequest(BaseModel):
    ticker: str
    tags: dict | None = None
    forceSub: str | None = None


@app.get("/api/v1/health")
def health():
    return {"ok": True, "version": "2.0.0", "flags": len(engine.FLAGS), "sources": ["SEC EDGAR XBRL", "SEC filing text", "Yahoo Finance"]}


@app.get("/api/v1/search")
def search(q: str = ""):
    q = q.strip().upper()
    if not q:
        return []
    tm = sec.ticker_map()
    hits = [(t, v) for t, v in tm.items() if t.startswith(q)]
    hits += [(t, v) for t, v in tm.items() if q in v["name"].upper() and not t.startswith(q)]
    return [{"ticker": t, "name": v["name"]} for t, v in hits[:10]]


def _lookup(ticker: str):
    """SEC lists class shares with a dash (BRK-B); users type BRK.B or BRK/B."""
    tm = sec.ticker_map()
    for t in (ticker, ticker.replace(".", "-"), ticker.replace("/", "-"), ticker.replace("-", ".")):
        if t in tm:
            return t, tm[t]
    return ticker, None


@app.get("/api/v1/quote/{ticker}")
def get_quote(ticker: str):
    ticker, info = _lookup(ticker.upper())
    shares = None
    if info:
        try:
            shares = extract.shares_outstanding(sec.companyfacts(info["cik"]))
        except Exception:
            shares = None
    try:
        return yahoo.quote(ticker, shares)
    except Exception as e:
        raise HTTPException(502, f"Quote unavailable: {e}")


@app.get("/api/v1/analyze/{ticker}")
def analyze_get(ticker: str):
    return analyze(AnalyzeRequest(ticker=ticker))


@app.post("/api/v1/analyze")
def analyze(req: AnalyzeRequest):
    try:
        return _analyze(req.ticker.strip().upper(), req.tags or {}, req.forceSub)
    except HTTPException:
        raise
    except Exception as e:  # surface a readable reason instead of a bare 500
        raise HTTPException(502, f"Could not analyze {req.ticker.upper()}: {type(e).__name__}: {e}")


def _analyze(ticker: str, tag_overrides: dict, force_sub):
    t0 = time.time()
    ticker, info = _lookup(ticker)
    if not info:
        raise HTTPException(404, f"{ticker} is not an SEC-registered ticker.")
    cik = info["cik"]
    sub = sec.submissions(cik)
    filing = sec.latest_filing(sub)
    if not filing:
        raise HTTPException(422, f"No annual report (10-K / 20-F) found for {ticker}.")
    facts = sec.companyfacts(cik)
    anchor = sic_anchor(sub.get("sic"))

    # ---- Step 1: revenue split, locked per 10-K so every user sees the same tags ----
    locked = store.get_lock(ticker, filing["accessionNumber"])
    cached = locked is not None
    if not locked:
        probe = Resolver(facts)
        table = {"axis": None, "lines": [], "reportedTotal": None, "note": "XBRL instance not available."}
        inst = sec.xbrl_instance(cik, filing["accessionNumber"], filing["primaryDocument"])
        if inst and probe.fy_ends:
            table = segments.revenue_table(segments.parse_instance(inst), probe.fy_ends[-1])
        lines = segments.tag_lines(table["lines"], anchor, info["name"])
        from_table = bool(lines)
        if not lines:
            rv = probe.get("rev", probe.years[-1]) if probe.years else None
            lines = [{"member": None, "name": "Total revenue", "rev": rv.val if rv else 0.0, "op": None, "tag": anchor, "tagger": "sic"}]
        mapping = {"anchorSub": anchor, "revenueLines": lines, "segmentAxis": table["axis"], "segmentNote": table["note"],
                   "reportedTotal": table["reportedTotal"], "fromTable": from_table}
        locked = store.save_lock(ticker, filing["accessionNumber"], mapping)
    mapping, locked_at = locked
    lines = [dict(l) for l in mapping["revenueLines"]]
    overridden = False
    for l in lines:
        if l["name"] in tag_overrides:
            new = tag_overrides[l["name"]] or None
            if new != l.get("tag"):
                l["tag"], l["tagger"], overridden = new, "user", True
    if force_sub and force_sub not in SUB_NAMES:
        force_sub = None

    # ---- Inputs (input rules) and data checks ----
    lines_total = sum(l["rev"] for l in lines) if mapping.get("fromTable") else None
    R = Resolver(facts, revenue_lines_total=lines_total)
    if len(R.years) < 2:
        raise HTTPException(422, f"Not enough annual 10-K history in SEC XBRL for {ticker}.")
    years = R.years[-3:]
    R.run_checks(years)

    # ---- Steps 2–5: selection ----
    sel = engine.select(lines, force_sub)

    # ---- Step 6: run the flags ----
    need_text = any(f["gate"] for f in sel["flags"])
    text_results = textflags.run(cik, sub, R.period_ends[-len(years):], years) if need_text else {}
    C = engine.Calc(R)
    results = {f["id"]: engine.evaluate(f, C, years, text_results) for f in sel["flags"]}
    scores = engine.score(sel, results, years)

    # ---- Financial table (every value carries its tag or 'Derived') ----
    table = {}
    for n in TABLE_INPUTS:
        row = {}
        for y in R.years:
            v = R.get(n, y)
            if v is not None:
                row[y] = {"value": v.val, "tag": v.tag, "derived": v.derived, "method": v.method, "stale": v.stale}
        table[n] = {"label": INPUTS[n].label, "unit": INPUTS[n].unit, "scope": INPUTS[n].scope, "values": row}

    try:
        quote = yahoo.quote(ticker, extract.shares_outstanding(facts))
    except Exception:
        quote = None

    keys = ("id", "name", "sub", "subName", "cat", "catDisplay", "catOrder", "fill", "formula", "inputs",
            "g", "y", "r", "why", "greenMeans", "gate", "text")
    flags_out = [{**{k: f[k] for k in keys}, "results": results[f["id"]]["years"]} for f in sel["flags"]]

    return {
        "ticker": ticker, "name": sub.get("name") or info["name"], "cik": cik, "sic": sub.get("sic"), "sicName": sub.get("sicDescription"),
        "exchange": (sub.get("exchanges") or [None])[0], "form": filing["form"], "filed": filing["filingDate"],
        "fiscalYearEnd": R.fy_ends[-1] if R.fy_ends else None, "latestPeriodEnd": R.latest_end, "filingUrl": sec.filing_url(cik, filing["accessionNumber"], filing["primaryDocument"]),
        "years": years, "allYears": R.years, "fyEnds": dict(zip(R.years, R.period_ends)),
        "periods": {y: {"end": e, "label": "TTM to " + datetime.fromisoformat(e).strftime("%b %Y"), "short": datetime.fromisoformat(e).strftime("TTM %b %Y"),
                        "fiscalYearEnd": any(abs((datetime.fromisoformat(e) - datetime.fromisoformat(f)).days) <= 20 for f in R.fy_ends)}
                    for y, e in zip(R.years, R.period_ends)},
        "latestFilings": _latest_filings(sub),
        "discontinuedOps": R.disc_ops,
        "anchorSub": mapping["anchorSub"], "segmentAxis": mapping["segmentAxis"], "segmentNote": mapping["segmentNote"],
        "reportedTotal": mapping["reportedTotal"], "revenueLines": lines, "overridden": overridden, "forceSub": force_sub,
        "selection": {"total": sel["total"], "untagged": sel["untagged"], "shares": sel["shares"], "kept": sel["kept"],
                      "categories": sel["categories"], "notes": sel["notes"]},
        "flags": flags_out, "scores": scores,
        "checks": [c for c in R.checks.values() if c["year"] in years],
        "table": table, "settings": engine.SET,
        "lock": {"accession": filing["accessionNumber"], "lockedAt": locked_at, "cached": cached},
        "quote": quote, "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "elapsed": round(time.time() - t0, 1),
        "subNames": SUB_NAMES,
        "subInfo": [{"id": x["id"], "name": x["name"], "industry": x["industry"]} for x in engine.LIB["subIndustries"]],
    }


def _latest_filings(sub):
    rec = sub.get("filings", {}).get("recent", {})
    out = {}
    for i, form in enumerate(rec.get("form", [])):
        if form in ("10-K", "10-Q", "8-K") and form not in out:
            out[form] = {"filed": rec["filingDate"][i], "period": rec["reportDate"][i]}
    return out


@app.get("/api/v1/debug/route")
def debug_route(request: Request):
    """Shows the path and query the app actually received (helps diagnose hosting rewrites)."""
    return {"path": request.url.path, "query": str(request.url.query), "frontend": str(FRONTEND) if FRONTEND else None}


# Dashboard files live in /public. backend/public is an identical copy so the site also works when the
# Vercel project's Root Directory is set to `backend` (kept in sync by backend/scripts/sync_frontend.py).
BACKEND = Path(__file__).resolve().parent.parent
ROOT = BACKEND.parent
FRONTEND = next((p for p in (ROOT / "public", BACKEND / "public", ROOT / "frontend") if (p / "index.html").exists()), None)
if FRONTEND:
    app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
else:
    @app.get("/")
    def root():
        return JSONResponse({"detail": "Dashboard files (public/) are not bundled with this function. Open the site root served by the CDN, or check vercel.json includeFiles.",
                             "api": "/api/v1/health"}, status_code=404)
