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

import json
import re
import os

from .inputs import CORE, NEVER_FROM_TEXT, READ_BEFORE_ZERO, Value
from . import auth, engine, extract, mailer, progress, sec, segments, store, textai, textflags, yahoo
from .inputs import INPUTS, Resolver
from .taxonomy import SUB_NAMES, sic_anchor

app = FastAPI(title="RedFlag Terminal API", version="3.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

TABLE_INPUTS = ["rev", "cogs", "gp", "sga", "rnd", "ebit", "intexp", "nonop", "pretax", "tax", "ni", "eps", "dil",
                "cfo", "capex", "da", "sbc", "buyb", "div", "acq",
                "cash", "sti", "ar", "inv", "ca", "ppe", "goodwill", "intang", "ta", "cl", "ap", "ltd", "stb", "tl", "eq"]


class AnalyzeRequest(BaseModel):
    ticker: str
    tags: dict | None = None
    forceSub: str | None = None
    deadline: int | None = None  # seconds the AI reader may use before returning what it has (diagnostics)
    thresholds: dict | None = None  # {flag id: {"g": "≥ 1.00", "y": "≥ 0.95", "r": "< 0.95"}} — rule D1 custom thresholds

LOCK_VERSION = "v5e"  # bump when the locked mapping gains fields (v3: per-year revenue split + 10-K instance extras)


class SignupRequest(BaseModel):
    name: str
    email: str
    password: str


class LoginRequest(BaseModel):
    email: str
    password: str


class PrefsRequest(BaseModel):
    prefs: dict


def _auth_fail(e):
    raise HTTPException(e.status, e.msg)


def _current(request: Request):
    u = auth.from_header(request.headers.get("authorization"))
    if not u:
        raise HTTPException(401, "Please log in.")
    return u


def _app_url(request: Request):
    if os.environ.get("APP_URL"):
        return os.environ["APP_URL"]
    origin = request.headers.get("origin")
    if origin:
        return origin
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or "localhost:8000"
    proto = request.headers.get("x-forwarded-proto") or ("http" if host.startswith(("localhost", "127.")) else "https")
    return f"{proto}://{host}"


@app.post("/api/v1/auth/signup")
def signup(req: SignupRequest, request: Request):
    try:
        uid, u = auth.signup(req.name, req.email, req.password)
    except auth.AuthError as e:
        _auth_fail(e)
    status = "skipped (not a Gmail address)"
    if mailer.wants_welcome(u["email"]):
        subject, text, body = mailer.welcome_content(u["name"], _app_url(request))
        status = mailer.send(u["email"], subject, text, body)
        auth.set_welcome(uid, status)
    return {"token": auth.make_token(uid), "user": u, "welcomeEmail": status}


@app.post("/api/v1/auth/login")
def login(req: LoginRequest):
    try:
        uid, u = auth.login(req.email, req.password)
    except auth.AuthError as e:
        _auth_fail(e)
    return {"token": auth.make_token(uid), "user": u}


@app.get("/api/v1/auth/me")
def me(request: Request):
    return {"user": _current(request)}


@app.put("/api/v1/auth/prefs")
def prefs(req: PrefsRequest, request: Request):
    u = _current(request)
    try:
        return {"user": auth.save_prefs(u["id"], req.prefs)}
    except auth.AuthError as e:
        _auth_fail(e)


@app.get("/api/v1/health")
def health():
    try:
        store_kind = auth.db().kind
    except Exception as e:  # database unreachable
        store_kind = f"unavailable ({type(e).__name__})"
    return {"ok": True, "version": "5.0.0", "workbook": engine.LIB.get("source"), "rulebook": engine.LIB.get("rulebook"),
            "flagsWithFormula": sum(1 for f in engine.FLAGS if f["formula"]),
            "secUserAgent": "set" if os.environ.get("SEC_USER_AGENT") else "default (set SEC_USER_AGENT to 'RedFlag Terminal your@email')",
            "flags": len(engine.FLAGS), "sources": ["SEC EDGAR XBRL", "SEC filing text", "Yahoo Finance"],
            "accounts": store_kind, "welcomeEmail": "configured" if mailer.configured() else "not configured",
            "textReader": (lambda p: f"on ({p[0]}, {p[2]})" if p[0] else "off: add GEMINI_API_KEY or ANTHROPIC_API_KEY")(textai.provider())}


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
def analyze_get(ticker: str, mode: str = "fast", view: str = "full", deadline: int | None = None):
    """mode=fast (figures, default) or full (with filing text). view=summary returns a short diagnostic summary.
    deadline=N stops the AI reader after N seconds and returns what is done (years read are cached for the next call)."""
    req = AnalyzeRequest(ticker=ticker, deadline=deadline)
    try:
        d = analyze_full(req) if mode == "full" else analyze(req)
    except HTTPException as e:
        if view == "summary":  # diagnostic view: return the reason with HTTP 200
            return {"ticker": ticker.upper(), "error": e.detail, "status": e.status_code}
        raise
    return _summary(json.loads(json.dumps(d, default=str))) if view == "summary" else d


LAST = sec.CACHE_DIR / "last"
LAST.mkdir(parents=True, exist_ok=True)


@app.get("/api/v1/last/{ticker}")
def last_report(ticker: str, part: str = "summary"):
    """The last finished report for a ticker on this server (no new SEC or AI calls). part=summary (default) or full."""
    pth = LAST / f"{ticker.strip().upper()}.json"
    if not pth.exists():
        raise HTTPException(404, f"No finished report for {ticker.upper()} on this server yet. Open it in the dashboard first.")
    d = json.loads(pth.read_text())
    if part == "full":
        return d
    return _summary(d)


def _confidence_counts(flags_out):
    out = {"A": 0, "B": 0, "C": 0}
    for f in flags_out:
        for r in f["results"].values():
            if r.get("confidence") in out:
                out[r["confidence"]] += 1
    return out


def _summary(d):
    ys = [str(y) for y in d["years"]]
    T = d.get("table", {})
    fig = {k: {y: (T.get(k, {}).get("values", {}).get(y) or {}).get("value") for y in ys} for k in ("rev", "ni", "cfo", "ta", "eq")}
    return {"phase": d.get("phase"), "status": d.get("status"), "dataConfidence": d.get("dataConfidence"), "figures_usd_m": fig, "sub": [k["sub"] for k in d["selection"]["kept"]],"ticker": d["ticker"], "generated": d["generated"], "elapsed": d.get("elapsed"), "periods": d["periods"],
            "textReader": d.get("textReader"), "textInputs": d.get("textInputs"),
            "scores": {y: {k: d["scores"][y][k] for k in ("final", "label", "coverage", "counts", "greyReasons")} for y in ys},
            "events8k": {y: len(v) for y, v in (d.get("events8k") or {}).items()},
            "grey": [{"id": f["id"], "name": f["name"], "kind": f.get("kind"),
                      "years": {y: f["results"][y].get("detail") + (f" [AI quote: {f['results'][y]['unmatchedQuote']}]" if f["results"][y].get("unmatchedQuote") else "")
                                for y in ys if (f["results"].get(y) or {}).get("status") == "GREY"}}
                     for f in d["flags"] if any((f["results"].get(y) or {}).get("status") == "GREY" for y in ys)],
            "notApplicable": [{"id": f["id"], "name": f["name"]} for f in d["flags"] if f["results"][ys[-1]]["status"] == "NA"],
            "aiRead": [{"id": f["id"], "name": f["name"], "status": f["results"][ys[-1]]["status"], "quote": (f["results"][ys[-1]].get("quote") or "")[:160]}
                       for f in d["flags"] if f["results"][ys[-1]].get("ai")],
            "c9": [{"id": f["id"], "figure": g["input"], "method": g["method"][:200]} for f in d["flags"] for g in (f["results"][ys[-1]].get("figures") or [])
                   if (g.get("method") or "").startswith("Read from filing text")],
            "checks": [c for c in d.get("checks", []) if not c.get("ok")]}


@app.post("/api/v1/analyze")
def analyze(req: AnalyzeRequest):
    """Step 1 (fast): XBRL figures, TTM periods and every calculated flag. Text and event flags come back as PENDING."""
    return _run(req, "fast")


@app.post("/api/v1/analyze/full")
def analyze_full(req: AnalyzeRequest):
    """Step 2: the same report plus the filing text (10-K, latest 10-Q, 8-Ks): gate flags, the AI reader for [TEXT] flags
    and untagged inputs (rule C9). The dashboard calls this in the background after step 1."""
    return _run(req, "full")


def _run(req, mode):
    try:
        out = _analyze(req.ticker.strip().upper(), req.tags or {}, req.forceSub, req.thresholds or {}, mode=mode, deadline=req.deadline)
        try:
            if mode == "full" and not req.tags and not req.forceSub and not req.thresholds:
                (LAST / f"{out['ticker']}.json").write_text(json.dumps(out, default=str))
        except Exception:
            pass
        return out
    except HTTPException:
        raise
    except Exception as e:  # surface a readable reason instead of a bare 500
        raise HTTPException(502, f"Could not analyze {req.ticker.upper()}: {type(e).__name__}: {e}")


def _analyze(ticker: str, tag_overrides: dict, force_sub, thresholds=None, mode="full", deadline=None):
    thresholds = thresholds or {}
    t0 = time.time()
    if mode == "full":
        progress.start(f"{ticker} full")
    ticker, info = _lookup(ticker)
    if not info:
        raise HTTPException(404, f"{ticker} is not an SEC-registered ticker.")
    cik = info["cik"]
    sub = sec.submissions(cik)
    registrant_note = None
    if not sec.latest_filing(sub, forms=("10-K", "10-K/A", "10-KT")):
        pred, pname = sec.predecessor_cik(ticker, sub.get("name") or info.get("name"), cik)
        if pred:  # e.g. a new holding company with no 10-K yet: history from the registrant that filed the 10-Ks, plus the new one's filings
            succ_cik, succ_sub = cik, sub
            cik = pred
            sub = sec.merge_subs(sec.submissions(pred), succ_sub)
            registrant_note = (f"The SEC maps {ticker} to a registrant with no 10-K yet (for example a new holding company); "
                               f"figures come from {pname}, which files the 10-K and 10-Q reports.")
    forms_ = (sub.get("filings", {}).get("recent", {}) or {}).get("form", [])
    if not any(f in ("10-K", "10-Q", "10-K/A", "10-Q/A", "10-KT") for f in forms_):  # rule C20
        if any(f in ("20-F", "40-F", "20-F/A", "40-F/A") for f in forms_):
            raise HTTPException(422, f"{ticker} files annual reports on Form 20-F or 40-F (a foreign private issuer). The Industry Map is built for "
                                     "10-K and 10-Q filers, so this company is out of scope (rule C20).")
        raise HTTPException(422, f"{ticker} has no 10-K or 10-Q filings on SEC EDGAR (for example a fund, trust or recently listed company), "
                                 "so the screen cannot run (rule B14).")
    filing = sec.latest_filing(sub)
    if not filing:
        raise HTTPException(422, f"No annual report (10-K / 20-F) found for {ticker}.")
    facts = sec.companyfacts(cik)
    if registrant_note:
        try:
            facts = sec.merge_facts(facts, sec.companyfacts(succ_cik))
        except Exception:
            pass
    try:  # companyfacts can lag the newest 10-Q / 10-K: read those filings' own XBRL instances (Agent Pack, Agent 1)
        instances_added = sec.add_recent_instances(facts, cik, sub)
    except Exception:
        instances_added = []
    if mode == "full":
        try:  # rule 5.1 last step: the company's own extension tags, read from the filings' XBRL
            sec.add_extension_facts(facts, cik, sub)
        except Exception:
            pass
    anchor = sic_anchor(sub.get("sic"))
    # Rule 3.1a: a company that reports as an investment company (net asset value, net investment income, a Schedule of
    # Investments) is S6.6 Business Development Companies & Credit Funds, 100%.
    _gaap = (facts.get("facts") or {}).get("us-gaap") or {}
    is_inv_co = ("NetAssetValuePerShare" in _gaap and ("NetInvestmentIncome" in _gaap or "InvestmentOwnedAtFairValue" in _gaap))
    if is_inv_co:
        anchor = "S6.6"

    # ---- Step 1: revenue split, locked per 10-K so every user sees the same tags ----
    lock_key = filing["accessionNumber"] + ":" + LOCK_VERSION
    locked = store.get_lock(ticker, lock_key)
    cached = locked is not None
    if not locked:
        probe = Resolver(facts)
        table = {"axis": None, "lines": [], "reportedTotal": None, "note": "XBRL instance not available."}
        inst = sec.xbrl_instance(cik, filing["accessionNumber"], filing["primaryDocument"])
        extras = {}
        if inst and probe.fy_ends:
            parsed = segments.parse_instance(inst)
            table = segments.revenue_table(parsed, probe.fy_ends[-1])
            extras = segments.extras(parsed)
        lines = [] if is_inv_co else segments.tag_lines(table["lines"], anchor, info["name"])
        from_table = bool(lines)
        if not lines:
            rv = probe.get("rev", probe.years[-1]) if probe.years else None
            lines = [{"member": None, "name": "Total revenue", "rev": rv.val if rv else 0.0, "op": None, "tag": anchor, "tagger": "sic"}]
        mapping = {"anchorSub": anchor, "revenueLines": lines, "segmentAxis": table["axis"], "segmentNote": table["note"],
                   "reportedTotal": table["reportedTotal"], "fromTable": from_table, "extras": extras}
        locked = store.save_lock(ticker, lock_key, mapping)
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
        raise HTTPException(422, f"Not enough filings in SEC XBRL for {ticker} (rule B14).")
    years = R.years[-3:]
    ex = mapping.get("extras") or {}
    for k in ("level3", "majorCustPct", "largestLinePct"):
        if ex.get(k):
            R.extra[k] = ex[k]
    # largest product line ÷ revenue, from the same 10-K revenue table (each fiscal-year column)
    if mapping.get("fromTable") and len(lines) > 1:
        ends = sorted({e for l in lines for e in (l.get("hist") or {})})
        llp = {}
        for e in ends:
            vals = [(l.get("hist") or {}).get(e) for l in lines]
            if all(v is not None for v in vals) and sum(vals):
                llp[e] = max(vals) / sum(vals)
        if llp and not R.extra.get("largestLinePct"):
            R.extra["largestLinePct"] = llp
    R.run_checks(years)

    # ---- Steps 2–5: selection ----
    sel = engine.select(lines, force_sub)

    # ---- Part E rule 3: each year's own revenue shares (10-K revenue columns) ----
    year_shares = {}
    if mapping.get("fromTable"):
        for y in years:
            fye = R._last_fye(R.end_of[y]) if y in R.end_of else None
            if not fye:
                continue
            tot, by = 0.0, {}
            for l in lines:
                h = l.get("hist") or {}
                v = next((h[e] for e in h if abs((datetime.fromisoformat(e) - datetime.fromisoformat(fye)).days) <= 10), None)
                if v is None:
                    tot = None
                    break
                tot += v
                if l.get("tag"):
                    by[l["tag"]] = by.get(l["tag"], 0.0) + v
            if tot:
                year_shares[y] = {k: v / tot for k, v in by.items()}

    # ---- Step 6: run the flags ----
    readers = {}
    for f in sel["flags"]:
        sp = engine.SPEC_OF.get(f["id"])
        if sp is not None and sp.kind == "text":
            kind = next((k for w, k in textflags.READERS.items() if w in sp.what), None)
            if kind:
                readers[f["id"]] = kind
    need_text = any(f["gate"] for f in sel["flags"]) or bool(readers)
    fin, fin_ai = {}, {}
    AI_FIG = [("rev", "Revenue"), ("ebit", "Operating income"), ("pretax", "Pre-tax income"), ("ni", "Net income"), ("cfo", "Operating cash flow"),
              ("ta", "Total assets"), ("eq", "Total equity"), ("cogs", "Cost of revenue"), ("sga", "SG&A"), ("inv", "Inventory"),
              ("ltd", "Long-term debt"), ("cash", "Cash"), ("loans", "Loans"), ("deposits", "Deposits")]
    for y in years:
        g = lambda n: (R.get(n, y).val if R.get(n, y) is not None else None)  # noqa: E731
        fin[y] = {"pretax": g("pretax"), "ebit": g("ebit"), "eq": g("eq")}
        fin_ai[y] = {label: round(g(k), 1) for k, label in AI_FIG if k in engine.INPUTS and g(k) is not None}
    pe = R.period_ends[-len(years):]
    text_results = None  # fast mode: text and event flags are PENDING until step 2
    if mode == "full":
        progress.mark("figures done; gate readers start")
        try:
            text_results = textflags.run(cik, sub, pe, years, readers=readers, fin=fin) if need_text else {}
        except Exception as e:  # filing text unreadable: gate flags go Grey, the numeric report still loads
            text_results = {"_error": str(type(e).__name__)}
    if mode == "full":
        progress.mark("gate readers done")
    # ---- First pass: every calculated and gate flag (they do not depend on the AI reader) ----
    text_flags = [f for f in sel["flags"] if engine.SPEC_OF.get(f["id"]) is not None and engine.SPEC_OF[f["id"]].kind == "text"]
    text_ids = {f["id"] for f in text_flags}
    C = engine.Calc(R)
    results = {f["id"]: engine.evaluate(f, C, years, text_results, thresholds.get(f["id"])) for f in sel["flags"] if f["id"] not in text_ids}

    if mode != "full":  # step 1: an input missing from XBRL may still be in the filing text → pending, not Grey yet
        for res_ in results.values():
            for y in years:
                r_ = res_["years"][y]
                if r_["status"] == "GREY" and r_.get("reason") in ("notfound", "text") and r_.get("inputKey") in engine.INPUTS and r_.get("inputKey") not in NEVER_FROM_TEXT:
                    res_["years"][y] = {**r_, "status": "PENDING", "detail": f"{r_.get('input')} is not in the XBRL data; reading the filing text for it…"}
    # ---- Rule C9 inputs to read: untagged numeric inputs that left a calculated flag Grey ----
    needs = {}
    for fid, res_ in results.items():
        for y in years:
            r_ = res_["years"][y]
            k = r_.get("inputKey")
            if r_["status"] == "GREY" and r_.get("reason") in ("notfound", "text") and k in engine.INPUTS and k not in NEVER_FROM_TEXT:
                needs.setdefault(y, [])
                if k not in needs[y] and len(needs[y]) < 30:
                    needs[y].append(k)
            # Rule 5.7: an item counted as 0 because no tag reported it must be read for (8-Ks, notes) before the 0 stands
            for fig in r_.get("figures") or []:
                zk = fig.get("key")
                if fig.get("zero") and zk in engine.INPUTS and zk not in NEVER_FROM_TEXT:
                    needs.setdefault(y, [])
                    if zk not in needs[y] and len(needs[y]) < 30:
                        needs[y].append(zk)
    labels = {k: (engine.INPUTS[k].label, engine.INPUTS[k].kind) for ks in needs.values() for k in ks}
    where = {k: READ_BEFORE_ZERO.get(k, "") or engine.INPUTS[k].scope for k in labels}

    # ---- AI reader: [TEXT] flags and C9 inputs together, one call per year (10-K, latest 10-Q, 8-Ks of each window) ----
    ai_status, events, c9_status, got = "AI reader off", {}, "off", {}
    try:
        filings_ = textai.filings_list(sub)
        events = {y: textai.events_8k(textai.window_filings(filings_, e)[2], cik) for y, e in zip(years, pe)}
    except Exception:
        events = {}
    if mode != "full":
        ai_status = "pending" if textai.provider()[0] else "AI reader off (no ANTHROPIC_API_KEY or GEMINI_API_KEY set)"
    try:
        if mode != "full":
            raise StopIteration
        ai, events, ai_status, got = textai.read(
            cik, ticker, sub, years, pe, [{**f, **(thresholds.get(f["id"]) or {})} for f in text_flags],
            {f["id"]: engine.SPEC_OF[f["id"]] for f in text_flags}, engine.LIB.get("textRules", []), fin_ai,
            lambda fl, v: engine.grade_value(fl, engine.Spec(kind="calc"), v, None, 0, custom=True),
            deadline_s=(max(5, deadline - (time.time() - t0)) if deadline else max(30, 230 - (time.time() - t0))), needs=needs, labels=labels, where=where, with_inputs=True)
        for fid, by_year in ai.items():
            cur = text_results.setdefault(fid, {})
            for y, r in by_year.items():
                if r["status"] != "GREY" or not cur.get(y) or cur[y].get("status") == "GREY":
                    cur[y] = r
    except StopIteration:
        pass
    except Exception as e:
        ai_status = f"AI reader failed ({type(e).__name__}); rule-based readers used"
    if mode == "full" and not textai.provider()[0]:
        for f in text_flags:
            for y in years:
                r = text_results.get(f["id"], {}).get(y)
                if r is None or (r.get("status") == "GREY" and "not automated" not in r.get("detail", "")):
                    text_results.setdefault(f["id"], {})[y] = r or {"status": "GREY", "reason": "text",
                        "detail": "Needs filing text: add GEMINI_API_KEY (free) or ANTHROPIC_API_KEY on the server so the AI reader can read the 10-K, 10-Q and 8-Ks for this flag."}

    if mode == "full":
        progress.mark("AI reader done: " + str(ai_status))
    # ---- Rule C9: inject the values read from text, recalculate the flags that were Grey ----
    if got:
        for (k, y), g in got.items():
            R.text_values[(k, y)] = Value(g["val"], "Filing text", False, [], (g.get("src") or {}).get("form", ""), (g.get("src") or {}).get("filed", ""),
                                          g.get("asOf") or R.end_of.get(y, ""), f"Read from filing text (rule C9): “{g['quote']}”" + (" (fiscal-year figure)" if g.get("annual") else ""))
        for k in [k for k in R._cache if k and k[0] == "v"]:
            del R._cache[k]
        got_keys = {k for (k, _y) in got}
        for fid in list(results):
            used_zero = any(fg.get("zero") and fg.get("key") in got_keys for y in years for fg in (results[fid]["years"][y].get("figures") or []))
            if used_zero or any(results[fid]["years"][y]["status"] == "GREY" for y in years):
                f = next(x for x in sel["flags"] if x["id"] == fid)
                results[fid] = engine.evaluate(f, C, years, text_results, thresholds.get(fid))
    if needs:
        c9_status = f"read {len(got)} of {sum(len(v) for v in needs.values())} untagged inputs from filing text" if textai.provider()[0] else "off"
    for f in text_flags:
        results[f["id"]] = engine.evaluate(f, C, years, text_results, thresholds.get(f["id"]))
    # Rule C8 after the text has been read: an input still missing that has never appeared in five years of filings
    # (XBRL or text) means the item does not exist for this company → Not applicable, not Grey.
    # Rule 5.7 point 4 / rule 5.8 (strict), after the text has been read: an item that has not appeared in five years of
    # filings (data or text) counts as 0, labelled "None reported (5 years)", and the flag is graded. Only when that item
    # is the bottom of the ratio or the base the flag tests (the 0 leaves nothing to measure against) is the flag Not
    # applicable (case a). Items that cannot be zero (rule 5.2) stay Grey.
    reader_on = mode == "full"
    zero_keys = set()
    for fid, res_ in results.items():
        for y in years:
            r_ = res_["years"][y]
            k = r_.get("inputKey")
            if (reader_on and r_["status"] == "GREY" and r_.get("reason") == "notfound" and k in engine.INPUTS and k not in CORE
                    and not R.appeared_recently(k) and not any((k, yy) in R.text_values for yy in years)):
                zero_keys.add(k)
    if zero_keys:
        for k in zero_keys:
            for yy in R.years:
                R._cache[("v", k, yy)] = Value(0.0, "None reported (5 years)", False, [], "", "", R.end_of.get(yy, ""),
                                               f"None reported (5 years): {engine.INPUTS[k].label} has not appeared in any filing in the last five years, "
                                               f"in the data or in the text read ({READ_BEFORE_ZERO.get(k) or engine.INPUTS[k].scope}) — counts as 0 (rule 5.7)", zero=True)
        for fid in list(results):
            if not any(results[fid]["years"][y].get("inputKey") in zero_keys and results[fid]["years"][y]["status"] == "GREY" for y in years):
                continue
            f = next(x for x in sel["flags"] if x["id"] == fid)
            old = results[fid]
            new = engine.evaluate(f, C, years, text_results, thresholds.get(fid))
            for y in years:
                o, n_ = old["years"][y], new["years"][y]
                k = o.get("inputKey")
                if not (o["status"] == "GREY" and k in zero_keys):
                    new["years"][y] = o
                elif n_["status"] in ("G", "Y", "R"):
                    n_.setdefault("notes", []).append("None reported (5 years) — counted as 0 (rule 5.7)")
                else:  # the 0 is the bottom or the base: nothing to measure against
                    new["years"][y] = {"status": "NA", "reason": "na", "input": o.get("input"), "inputKey": k,
                                       "detail": f"Not applicable (rule 5.8 a): {o.get('input')} — the item this flag is measured against — "
                                                 f"has not appeared in any filing in the last five years. Checked: tagged data, financial "
                                                 f"statements, {READ_BEFORE_ZERO.get(k) or engine.INPUTS[k].scope}, and the filing text."}
            results[fid] = new
    scores = engine.score(sel, results, years, year_shares)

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
            "g", "y", "r", "why", "greenMeans", "gate", "text", "basis", "note")
    flags_out = []
    for f in sel["flags"]:
        sp = engine.SPEC_OF.get(f["id"])
        o = {**{k: f.get(k) for k in keys}, "results": results[f["id"]]["years"], "custom": results[f["id"]]["custom"],
             "kind": sp.kind if sp is not None else "text"}
        if o["custom"]:
            o.update({k: thresholds[f["id"]][k] for k in ("g", "y", "r") if thresholds[f["id"]].get(k)})
            o["defaults"] = {k: f[k] for k in ("g", "y", "r")}
        flags_out.append(o)

    return {
        "ticker": ticker, "name": sub.get("name") or info["name"], "cik": cik, "sic": sub.get("sic"), "sicName": sub.get("sicDescription"),
        "exchange": (sub.get("exchanges") or [None])[0], "form": filing["form"], "filed": filing["filingDate"],
        "fiscalYearEnd": R.fy_ends[-1] if R.fy_ends else None, "latestPeriodEnd": R.latest_end, "filingUrl": sec.filing_url(cik, filing["accessionNumber"], filing["primaryDocument"]),
        "years": years, "allYears": R.years, "fyEnds": dict(zip(R.years, R.period_ends)),
        "periods": {y: {"end": e, "label": "TTM to " + _dlabel(e), "short": datetime.fromisoformat(e).strftime("TTM %b %Y"),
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
        "events8k": events,
        "phase": mode,
        # Agent Pack, Agent 6: "Provisional" until every step has finished (text read, no flag pending)
        "status": "Final" if mode == "full" and not any(r["status"] == "PENDING" for f in flags_out for r in f["results"].values()) else "Provisional",
        "dataConfidence": _confidence_counts(flags_out),
        "registrantNote": registrant_note,
        "instancesAdded": instances_added,
        "textReader": ai_status,
        "textInputs": c9_status,
        "alerts": [{"input": k[0], "year": k[1], "text": v} for k, v in R.alerts.items() if k[1] in years],
        "yearShares": year_shares,
        "anchorDate": R.latest_end,
        "table": table, "settings": engine.SET,
        "lock": {"accession": filing["accessionNumber"], "lockedAt": locked_at, "cached": cached},
        "quote": quote, "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "elapsed": round(time.time() - t0, 1),
        "subNames": SUB_NAMES,
        "subInfo": [{"id": x["id"], "name": x["name"], "industry": x["industry"]} for x in engine.LIB["subIndustries"]],
    }


def _dlabel(iso):
    d = datetime.fromisoformat(iso)
    return f"{d.day} {d:%b %Y}"


def _latest_filings(sub):
    rec = sub.get("filings", {}).get("recent", {})
    out = {}
    for i, form in enumerate(rec.get("form", [])):
        if form in ("10-K", "10-Q", "8-K") and form not in out:
            out[form] = {"filed": rec["filingDate"][i], "period": rec["reportDate"][i]}
    return out


@app.get("/api/v1/debug/full/{ticker}")
def debug_full(ticker: str, wait: int = 20):
    """Starts a full run in the background on this server and reports its stage timings after `wait` seconds."""
    import threading
    box = {}

    def job():
        try:
            box["out"] = _summary(json.loads(json.dumps(_run(AnalyzeRequest(ticker=ticker), "full"), default=str)))
        except Exception as e:
            box["error"] = f"{type(e).__name__}: {getattr(e, 'detail', e)}"
        progress.mark("finished")

    th = threading.Thread(target=job, daemon=True)
    th.start()
    th.join(timeout=max(1, min(wait, 250)))
    return {"done": not th.is_alive(), "stages": list(progress.LOG), **box}


@app.get("/api/v1/accuracy/{ticker}")
def accuracy_check(ticker: str, mode: str = "fast"):
    """Agent Pack Part H acceptance test for one company: independent recomputation of every tagged input (four
    discrete quarters / exact-date balances), independent regrading of every colour, and the must-be-zero checks.
    mode=last uses the last finished full report on this server (text flags graded) when there is one."""
    from . import accuracy  # noqa: PLC0415
    t = ticker.strip().upper()
    d = None
    if mode == "last" and (LAST / f"{t}.json").exists():
        d = json.loads((LAST / f"{t}.json").read_text())
    if d is None:
        try:
            d = json.loads(json.dumps(_run(AnalyzeRequest(ticker=t), "fast"), default=str))
        except HTTPException as e:
            return {"ticker": t, "error": e.detail}
    try:
        cf = sec.companyfacts(d["cik"])
        sec.add_recent_instances(cf, d["cik"], sec.submissions(d["cik"]))
    except Exception as e:
        return {"ticker": t, "error": f"companyfacts: {type(e).__name__}"}
    out = accuracy.check_payload(d, cf)
    out.update({"phase": d.get("phase"), "anchorDate": d.get("anchorDate"), "subs": [k["sub"] for k in d["selection"]["kept"]],
                "selected": len(d["flags"])})
    return out


@app.get("/api/v1/debug/ai")
def debug_ai(chars: int = 0, model: str | None = None, think: int | None = None):
    """Times one small call to the AI reader (chars=N pads the prompt to about N characters) and reports any error."""
    prov, key, model0 = textai.provider()
    model = model or model0
    if think is not None:
        textai._THINK_AT[model] = think
    if not prov:
        return {"provider": None}
    t = time.time()
    try:
        pad = ("Revenue increased due to higher volume. " * (chars // 40 + 1))[:chars]
        prompt = pad + '\nReturn {"flags":[{"id":"X","found":false}]} as JSON.'
        if prov == "gemini":  # one raw attempt, no retries, so the real status shows within seconds
            import urllib.error
            try:
                ans = textai._gemini_once(prompt, key, model, 200, "Answer with JSON only.")
                ans = {"text": "".join(p.get("text", "") for p in ((ans.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])[:300],
                       "modelVersion": ans.get("modelVersion"), "thinking": textai.THINK_OPTIONS[min(textai._THINK_AT.get(model, 0), len(textai.THINK_OPTIONS) - 1)]}
            except urllib.error.HTTPError as he:
                return {"provider": prov, "model": model, "seconds": round(time.time() - t, 1), "http": he.code,
                        "error": (he.read() or b"")[:600].decode("utf-8", "ignore")}
        else:
            ans = textai._ask(prov, prompt, key, model, system="Answer with JSON only.")
        return {"provider": prov, "model": model, "seconds": round(time.time() - t, 1), "answer": ans,
                "thinkingOffRejected": sorted(getattr(textai, "_NO_THINK_CFG", set()))}
    except Exception as e:
        return {"provider": prov, "model": model, "seconds": round(time.time() - t, 1), "error": f"{type(e).__name__}: {e}"}


@app.get("/api/v1/debug/passages/{ticker}")
def debug_passages(ticker: str, flag: str, end: str, grep: str | None = None):
    """The passages the AI reader would get for one [TEXT] flag in the window ending `end` (YYYY-MM-DD)."""
    _, info = _lookup(ticker.strip().upper())
    cik = info["cik"]
    sub = sec.submissions(cik)
    f = next(x for x in engine.FLAGS if x["id"] == flag)
    sp = engine.SPEC_OF[flag]
    rules = engine.LIB.get("textRules", [])
    by_id = {i: r for r in rules for i in r.get("ids", [])}
    rule = by_id.get(flag) or next((r for r in rules if r["flag"] == textai._rule_for(sp.what)), None)
    jobs, texts = textai.gather(cik, sub, [0], [end])
    docs = textai._docs(cik, jobs[0], texts)
    kws, phrases = textai._keywords(f, sp.what, rule)
    ps = textai.retrieve(docs, f, sp.what, rule)
    hits = []
    if grep:
        for d in docs:
            for c in d["chunks"]:
                for m in re.finditer(grep, c, re.I):
                    hits.append({"doc": d["id"], "text": c[max(0, m.start() - 150): m.end() + 150]})
                    if len(hits) >= 12:
                        break
    return {"grep": hits,
            "docs": [{"id": d["id"], "label": d["label"], "chunks": len(d["chunks"]), "chars": sum(len(c) for c in d["chunks"])} for d in docs],
            "what": sp.what, "rule": rule, "keywords": kws, "phrases": phrases,
            "passages": [{"doc": p["doc"], "text": p["text"][:700]} for p in ps]}


@app.get("/api/v1/debug/progress")
def debug_progress():
    return {"stages": list(progress.LOG)}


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
