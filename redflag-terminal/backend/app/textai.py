"""AI filing reader for [TEXT] flags (rule B12, rule D4 and the Text Flag Rules sheet).

For every year window the reader collects the filings the rule names: the 10-K for that window, the latest 10-Q in the
window, and the 8-Ks filed in the window (including the Exhibit 99.1 earnings release when a non-GAAP flag is selected).
For each selected text flag it pulls the passages that match the flag, then asks Claude to extract the figure or count
and quote the exact sentence it used.

Guards against invented answers (applies to every company):
  * Claude sees only the passages; it must copy the sentence it relied on.
  * The quote is checked against the filing text. A quote that is not in the filing → the answer is rejected (Grey).
  * When Claude returns a number, the code grades it against the Flag Library thresholds itself (rule D1).
  * 'Nothing found' is Green only where the Text Flag Rules sheet says so (e.g. "None disclosed = Green");
    otherwise it is Grey "Needs filing text".
Runs when ANTHROPIC_API_KEY (Claude) or GEMINI_API_KEY (Google Gemini, free tier) is set. Results are cached per filing set, so a re-run is instant."""
import concurrent.futures as cf
import hashlib
import html
import json
import math
import os
import re
import time
import urllib.error
import urllib.request
from datetime import date, timedelta

from . import sec, progress

MODEL = os.environ.get("RF_TEXT_MODEL", "claude-sonnet-5-5")
# Free option: Google Gemini (key from aistudio.google.com, no card). Flash-Lite is the default: on free keys it has the
# larger daily allowance, answers in seconds, and read these filings as well as Flash in our checks; Flash is the fallback.
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-flash-lite-latest")


def provider():
    """Which AI reads the filings: Claude if ANTHROPIC_API_KEY is set, else Gemini if GEMINI_API_KEY is set, else none."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "claude", os.environ["ANTHROPIC_API_KEY"], MODEL
    if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
        return "gemini", os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"), GEMINI_MODEL
    return None, None, None
CACHE = sec.CACHE_DIR / "textai"
CACHE.mkdir(parents=True, exist_ok=True)
VERSION = "t4"

# Text Flag Rules sheet → which flags each rule governs (matched on the flag's [TEXT] description)
RULE_KEYS = [
    ("c04.life", r"useful lives"), ("c10.reg / f.superv", r"government investigations|formal agreements|consent orders"),
    ("h.fda", r"complete response|clinical holds|recalls"), ("c06.nongaap", r"adjusted operating income|earnings release"),
    ("c09.cov", r"covenant"), ("f.reclass", r"AFS to HTM"), ("r.affoadj", r"AFFO"), ("r.leasespread", r"rent spread"),
    ("r.distreq", r"REIT taxable income"), ("c01.pit / c01.catchup", r"catch-up|prior-period sales deductions"),
    ("t.cogsclass", r"cost classification"), ("c11.relparty", r"related.party"), ("c11.cont", r"contingen"),
]
# Rules whose sheet text says that nothing found = Green ("never Grey: no filing means none")
ABSENT_GREEN = {"c04.life", "c10.reg / f.superv", "h.fda", "c09.cov", "f.reclass", "t.cogsclass", "c10.turmoil"}
EIGHTK_ITEMS = {"1.01": "Material agreement", "1.02": "Agreement terminated", "1.03": "Bankruptcy", "2.03": "New debt obligation",
                "2.04": "Debt acceleration trigger", "2.05": "Exit / restructuring costs", "2.06": "Material impairment",
                "3.01": "Delisting notice", "4.01": "Auditor change", "4.02": "Non-reliance on prior financials",
                "5.02": "Officer / director change", "7.01": "Regulation FD", "8.01": "Other events", "2.02": "Earnings release"}
STOP = set("""a an and are as at be by for from has have in into is it its of on or that the their this to with within without
than then there these those was were will would per each any all other total net change changes ratio share shares year years
amount amounts reported disclosed note notes data operating company item items percent percentage type types
based basis period periods current prior used using such include includes including also flag test""".split())


# ------------------------------------------------------------------------------------------- documents ----
def html_to_text(raw: bytes) -> str:
    """Filing HTML → text that keeps table rows on their own lines (cells separated by |)."""
    s = raw.decode("utf-8", errors="ignore")
    s = re.sub(r"(?is)<(script|style|ix:header)[^>]*>.*?</\1>", " ", s)
    s = re.sub(r"(?i)</t[dh]\s*>", " | ", s)
    s = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d|table)\s*>", "\n", s)
    s = re.sub(r"(?s)<[^>]+>", " ", s)
    s = html.unescape(s).replace("\xa0", " ").replace("​", "")
    # Linear-time clean-up. (A nested pattern such as (\s*\|\s*)+ backtracks exponentially on table rows with many empty
    # cells, which froze the reader on real 10-K tables.)
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r"\|(?: ?\|)+", "|", s)          # a run of empty cells → one separator
    s = re.sub(r" ?\n[ |]*", "\n", s)            # spaces and empty-cell pipes at the start of a line
    s = re.sub(r"[ |]+\n", "\n", s)              # pipes and spaces at the end of a line
    s = re.sub(r"\n{2,}", "\n", s)
    return s.strip()


def _doc_text(cik, f, doc=None, cap=1_500_000):
    raw = sec._get(sec.filing_url(cik, f["accessionNumber"], doc or f["primaryDocument"]), ttl=60 * 86400, binary=True)
    return html_to_text(raw)[:cap]


def _exhibit(cik, f, pat, cap=300_000):
    acc = f["accessionNumber"].replace("-", "")
    idx = json.loads(sec._get(f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc}/index.json", ttl=60 * 86400))
    names = [i["name"] for i in idx.get("directory", {}).get("item", []) if re.search(pat, i["name"], re.I) and i["name"].lower().endswith((".htm", ".html"))]
    return _doc_text(cik, f, sorted(names)[0], cap=cap) if names else ""


def _exhibit_991(cik, f):
    """Exhibit 99.1 of an 8-K (the earnings release for Item 2.02)."""
    return _exhibit(cik, f, r"ex[-_]?99")


def filings_list(sub):
    rec = sub.get("filings", {}).get("recent", {})
    return [{k: rec[k][i] for k in ("form", "filingDate", "reportDate", "accessionNumber", "primaryDocument", "items") if k in rec}
            for i in range(len(rec.get("form", [])))]


def window_filings(filings, end):
    """Rule B12: filings for the twelve months ending on the year's end date (10-K for the window, latest 10-Q, 8-Ks)."""
    e = date.fromisoformat(end)
    start = e - timedelta(days=365)
    tenk = next((f for f in filings if f["form"] in ("10-K", "10-KT", "20-F", "40-F") and f.get("reportDate")
                 and date.fromisoformat(f["reportDate"]) <= e + timedelta(days=20)), None)
    tenq = next((f for f in filings if f["form"] in ("10-Q", "10-QT") and f.get("reportDate")
                 and (not tenk or f["reportDate"] > tenk["reportDate"]) and date.fromisoformat(f["reportDate"]) <= e + timedelta(days=5)), None)
    eightk = [f for f in filings if f["form"] in ("8-K", "8-K/A") and start < date.fromisoformat(f["filingDate"]) <= e + timedelta(days=45)]
    late = [f for f in filings if f["form"] in ("NT 10-K", "NT 10-Q") and start < date.fromisoformat(f["filingDate"]) <= e]
    return tenk, tenq, eightk, late


def events_8k(eightk, cik):
    """8-Ks in the window with their item codes (shown on the dashboard; Items 4.01/4.02/5.02 feed the gate flags)."""
    out = []
    for f in eightk:
        items = [i.strip() for i in (f.get("items") or "").split(",") if i.strip()]
        out.append({"filed": f["filingDate"], "form": f["form"], "items": items,
                    "labels": [EIGHTK_ITEMS.get(i, "Item " + i) for i in items if i not in ("9.01",)],
                    "url": sec.filing_url(cik, f["accessionNumber"], f["primaryDocument"])})
    return out


# ------------------------------------------------------------------------------------------- retrieval ----
def _rule_for(spec_what):
    for rid, pat in RULE_KEYS:
        if re.search(pat, spec_what, re.I):
            return rid
    return None


def _keywords(flag, spec_what, rule):
    text = f"{spec_what} {flag['name']} {flag.get('inputs', '')} {(rule or {}).get('extract', '')}"
    words = [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z\-]{3,}", text)]
    kws = [w for w in dict.fromkeys(words) if w not in STOP]
    phrases = [p.lower() for p in re.findall(r"[A-Za-z][A-Za-z\- ]{6,40}", spec_what) if len(p.split()) >= 2]
    return kws[:24], phrases[:6]


def _chunks(text, size=1300):
    paras = [p for p in text.split("\n") if p.strip()]
    buf, out = "", []
    for p in paras:
        if len(buf) + len(p) > size and buf:
            out.append(buf)
            buf = buf[-200:]  # small overlap keeps a table header with its rows
        buf += ("\n" if buf else "") + p
    if buf:
        out.append(buf)
    return out


def _strip_risk(text):
    m = list(re.finditer(r"item\s*1a\.?\s*[\-–—:]?\s*risk\s+factors", text, re.I))
    if not m:
        return text
    st = m[-1].start() if len(m) > 1 else m[0].start()
    end = re.search(r"item\s*(1b|1c|2)\.?\s*[\-–—:]?\s*(unresolved|cybersecurity|properties)", text[st:], re.I)
    return text[:st] + "\n" + text[st + end.start():] if end else text


def retrieve(docs, flag, spec_what, rule, k=5, budget=9000):
    """Top passages for one flag across the window's documents (risk factors left out: hypotheticals are not events).
    Words are weighted by how rare they are in this window's filings (a passage with 'occupancy' beats ten passages
    with 'property'), and words from what the flag needs count double."""
    kws, phrases = _keywords(flag, spec_what, rule)
    core = {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z\-]{3,}", f"{spec_what} {flag.get('name', '')}")} - STOP
    lows = []
    for d in docs:
        if "lc" not in d:
            d["lc"] = [c.lower() for c in d["chunks"]]
        lows.extend(d["lc"])
    n = max(1, len(lows))
    weight = {}
    for w in kws:
        df = sum(1 for c in lows if w in c)
        if df == 0:
            continue
        weight[w] = math.log((n + 1) / df) * (2.0 if w in core else 1.0)
    scored = []
    for d in docs:
        for i, lc in enumerate(d["lc"]):
            hits = [w for w in weight if w in lc]
            ph = sum(1 for p in phrases if p in lc)
            if not hits and not ph:
                continue
            score = sum(weight[w] for w in hits) + 6 * ph + (0.5 if re.search(r"\$\s?\d|\d[\d,]{3,}|\d+(\.\d+)?\s?%", lc) else 0)
            # a word the flag needs standing next to a figure ("occupancy was 98.7%") is the strongest signal
            score += sum(weight[w] for w in hits if w in core and re.search(re.escape(w) + r"[^\n]{0,80}?\d|\d[^\n]{0,80}?" + re.escape(w), lc))
            scored.append((score, d["id"], i, d["chunks"][i]))
    scored.sort(key=lambda t: -t[0])
    by_doc = {d["id"]: d for d in docs}
    out, used, taken = [], 0, set()
    for score, did, i, c in scored:
        if len(out) >= k or (did, i) in taken:
            continue
        nxt = by_doc[did]["chunks"][i + 1] if i + 1 < len(by_doc[did]["chunks"]) else ""
        if nxt and len(out) < 3 and used + len(c) + len(nxt) <= budget:
            c = c + "\n" + nxt  # the next chunk finishes a table or sentence cut at the chunk edge
            taken.add((did, i + 1))
        if used + len(c) > budget:
            continue
        taken.add((did, i))
        out.append({"doc": did, "text": c})
        used += len(c)
    return out


# ------------------------------------------------------------------------------------------------ Claude ----
SYSTEM = """You are a forensic-accounting analyst reading SEC filings for one company. For each flag you get the flag's
formula, thresholds and the sheet's rule, plus passages copied from the filings for one twelve-month window.
Rules:
1. Use only the passages given. Never use outside knowledge about the company.
2. For every answer copy the exact sentence or table row you relied on into "quote" (verbatim, at most 60 words).
3. If the passages do not contain what the flag needs, set "found": false and leave value and quote empty. Do not guess.
   Read every passage before answering "found": false. A table row that names the item and gives its amounts IS a
   disclosure (quote that row, with the | separators as given), and a statement that there were none is an answer (value 0).
4. Hypothetical or risk-factor language ("may", "could") is not an event.
5. Count only events first disclosed in this window when the rule counts events.
5a. Definitions register (Agent Pack Part E, Active rows) — apply exactly:
   D-01 A government action makes a flag Red on its own ONLY if it is (a) a lawsuit or administrative enforcement
        proceeding filed by a US federal or state agency, (b) a consent order, cease-and-desist or formal supervisory
        agreement, or (c) a fine or settlement of 0.1% or more of TTM operating income. Smaller fines count as one event.
   D-02 "Not material" / "immaterial" with no amount = 0, labelled "Not material per filing", with the quote.
   D-08 No adjusted operating income but adjusted pre-tax income published: compare pre-tax with pre-tax ("Pre-tax basis").
   D-09 Related-party flags measure amounts PAID to related parties; amounts received are context only.
   D-10 Tax-authority notices of proposed adjustment and tax/customs disputes count as one event each, never Red alone.
   D-11 Fines and decisions by non-US regulators count as events; the automatic Red applies only to US agencies (D-01).
   Exhibits that are contracts, merger agreements, credit agreements, indentures (EX-1, EX-2, EX-4, EX-10) or EX-97 are
   never sources for events. Set "status":"R" only when a Red condition above is met, and name it in "calc".
6. Give "value" in the unit the thresholds use (percent as a number like 12.5, counts as integers, $ in millions).
   Use the company figures provided for denominators when the formula needs them, and show the arithmetic in "calc".
7. Answer with JSON only: {"flags":[{"id":..., "found":true|false, "value":number|null, "unit":"%|count|$M|x|days|pp|text",
   "status":"G|Y|R|GREY", "quote":"...", "doc":"D1", "calc":"...", "summary":"one plain sentence"}]}"""


def _call_claude(prompt, key, max_tokens=4000, system=None):
    body = json.dumps({"model": MODEL, "max_tokens": max_tokens, "temperature": 0, "system": system or SYSTEM,
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, headers={
        "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=150) as r:
        out = json.loads(r.read())
    text = "".join(b.get("text", "") for b in out.get("content", []) if b.get("type") == "text")
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0)) if m else {"flags": []}


class AIError(Exception):
    pass


# Thinking settings tried in order per model; a 400 from a model moves it to the next one (Gemini 2.5 takes
# thinkingBudget 0, Gemini 3 takes thinkingLevel; None = the model's default).
THINK_OPTIONS = [{"thinkingLevel": "low"}, {"thinkingBudget": 2048}, {"thinkingLevel": "minimal"}, None]
_THINK_AT = {}
import collections
IN_STATS = collections.Counter()  # C9 answers by outcome (diagnostics, shown in the status line)
USED = {}  # requested model alias → model that actually answered (after quota or setting fallbacks)
_NO_THINK_CFG = set()  # models that rejected every thinking setting (kept for diagnostics)


def _gemini_once(prompt, key, model, max_tokens, system):
    gen = {"temperature": 0, "maxOutputTokens": max_tokens, "responseMimeType": "application/json"}
    opt = THINK_OPTIONS[min(_THINK_AT.get(model, 0), len(THINK_OPTIONS) - 1)]
    if opt:
        # Reading quoted passages needs little reasoning; minimal thinking makes each call several times faster.
        gen["thinkingConfig"] = opt
    body = json.dumps({"system_instruction": {"parts": [{"text": system or SYSTEM}]},
                       "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                       "generationConfig": gen}).encode()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    req = urllib.request.Request(url, data=body, headers={"x-goog-api-key": key, "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=150) as r:
        return json.loads(r.read())


def _call_gemini(prompt, key, model, max_tokens=8000, system=None):
    """Gemini generateContent with JSON output. Free-tier keys allow a few requests a minute: on 429/503 wait the
    retryDelay Google states (or 20–40 s) and retry; an unknown model name falls back to the Flash-Lite alias."""
    models = [model] + [m for m in ("gemini-flash-lite-latest", "gemini-flash-latest") if m != model]
    last = None
    for m_ in models:
        busy = 0  # 429/5xx retries on this model
        for attempt in range(8):
            try:
                out = _gemini_once(prompt, key, m_, max_tokens, system)
                parts = ((out.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
                text = "".join(p.get("text", "") for p in parts)
                mt = re.search(r"\{.*\}", text, re.S)
                if not mt:
                    fin = (out.get("candidates") or [{}])[0].get("finishReason", "")
                    raise AIError(f"Gemini returned no JSON (finishReason {fin or 'unknown'})")
                USED[model] = out.get("modelVersion") or m_
                return json.loads(mt.group(0))
            except urllib.error.HTTPError as e:
                try:
                    err = json.loads(e.read() or b"{}").get("error", {})
                except Exception:
                    err = {}
                msg = (err.get("message") or str(e))[:180]
                last = AIError(f"Gemini HTTP {e.code}: {msg}")
                if e.code == 404:
                    break  # model name not available on this key: try the next alias
                if e.code == 400 and _THINK_AT.get(m_, 0) < len(THINK_OPTIONS) - 1:
                    _THINK_AT[m_] = _THINK_AT.get(m_, 0) + 1  # try the next thinking setting (does not use up an attempt)
                    if THINK_OPTIONS[_THINK_AT[m_]] is None:
                        _NO_THINK_CFG.add(m_)
                    continue
                if e.code == 429 and re.search(r"per ?day|PerDay|daily", json.dumps(err), re.I):
                    last = AIError(f"Gemini daily free quota used up on {m_}: {msg}")
                    break  # waiting will not help today: try the next model, which has its own quota
                if e.code in (429, 500, 503) and busy < 2:
                    busy += 1
                    delay = 20 * busy
                    for d in err.get("details", []) or []:
                        rd = str(d.get("retryDelay", ""))
                        if rd.endswith("s"):
                            try:
                                delay = min(40.0, float(rd[:-1]) + 1)
                            except ValueError:
                                pass
                    time.sleep(delay)
                    continue
                if e.code == 400:
                    break  # this model rejects the request with every setting: try the next model
                raise last from None
            except AIError as e:
                last = e
                if attempt < 1:
                    continue
                raise
    raise last or AIError("Gemini call failed")


def _ask(prov, prompt, key, model, system=None, max_tokens=None):
    if prov == "gemini":
        return _call_gemini(prompt, key, model, system=system, max_tokens=max_tokens or 8000)
    return _call_claude(prompt, key, system=system, max_tokens=max_tokens or 4000)


def _norm(s):
    return re.sub(r"[^a-z0-9%$.]+", " ", (s or "").lower()).strip()


def quote_ok(quote, docs_text):
    """The quote must come from the filing: the whole quote after normalising, or (allowing for table spacing and an
    ellipsis) a verbatim run of at least 8 words with 90% of its distinct words present in the passages."""
    q = _norm(quote)
    if len(q) < 12:
        return False
    if q in docs_text:
        return True
    segs = [_norm(x) for x in re.split(r"\.\.\.|…|\[\.\.\.\]", quote or "")]
    segs = [x for x in segs if len(x.split()) >= 3]
    if len(segs) > 1 and all(x in docs_text for x in segs) and sum(len(x.split()) for x in segs) >= 6:
        return True  # an ellipsis joins exact pieces of the filing
    words = q.split()
    if len(words) < 4:
        return False
    pad = f" {docs_text} "
    share = sum(1 for w in set(words) if f" {w} " in pad) / len(set(words))
    if len(words) >= 8 and any(" ".join(words[i:i + 8]) in docs_text for i in range(len(words) - 7)) and share >= 0.9:
        return True
    # Table rows and lightly re-spaced sentences: every figure in the quote is in the filing, a 4-word run is exact,
    # and 85% of the words are there.
    nums = [w for w in set(words) if re.search(r"\d", w)]
    run4 = any(" ".join(words[i:i + 4]) in docs_text for i in range(len(words) - 3))
    return bool(nums) and all(f" {n} " in pad for n in nums) and run4 and share >= 0.85


# ---------------------------------------------------------------------------------------------- entry point ----
def read(cik, ticker, sub, years, period_ends, flags, specs, text_rules, fin, grade, deadline_s=200, needs=None, labels=None, where=None,
         with_inputs=False):
    """flags: selected [TEXT] flags. specs: {flag id: spec}. fin: {year: {label: $M}}.
    needs/labels/where: untagged numeric inputs to read in the SAME call (rule C9) — one AI call per year keeps free-tier
    rate limits. Returns ({flag id: {year: result}}, {year: [8-K events]}, status text[, {(input, year): value}])."""
    needs, labels, where = needs or {}, labels or {}, where or {}
    got_inputs = {}
    errors = []
    IN_STATS.clear()
    prov, key, model = provider()
    t0 = time.time()
    filings = filings_list(sub)
    rules = {r["flag"]: r for r in text_rules}
    rules_by_id = {i: r for r in text_rules for i in r.get("ids", [])}
    windows = {y: window_filings(filings, e) for y, e in zip(years, period_ends)}
    events = {y: events_8k(w[2], cik) for y, w in windows.items()}
    if not key or not (flags or any(needs.values())):
        msg = "AI reader off (no ANTHROPIC_API_KEY or GEMINI_API_KEY set)" if not key else "no text flags selected"
        return ({}, events, msg, {}) if with_inputs else ({}, events, msg)

    need_991 = any("Non-GAAP" in (rule_of(f["id"], rules_by_id) or {}).get("flag", "") or _rule_for(specs[f["id"]].what) == "c06.nongaap" for f in flags)
    progress.mark(f"AI reader: fetching filings ({sum(1 for _ in years)} windows)")
    need_991 = need_991 or bool(needs)  # amounts for inputs (impairments, restructuring…) are often only in the earnings release
    all_jobs, texts = gather(cik, sub, years, period_ends, need_991)
    progress.mark(f"AI reader: {sum(len(v) for v in all_jobs.values())} documents fetched")
    t_fetch = time.time() - t0
    done_at = {}

    def run_year(y, collect=None):
        docs = []
        for n, (label, f, kind) in enumerate(all_jobs[y], 1):
            t = texts.get((f["accessionNumber"], kind))
            if t:
                docs.append({"id": f"D{n}", "label": f"{label} filed {f['filingDate']}" + (f" (items {f.get('items')})" if label == "8-K" else ""),
                             "src": {"form": label, "filed": f["filingDate"], "url": sec.filing_url(cik, f["accessionNumber"], f["primaryDocument"])},
                             "chunks": _chunks(t)})
        if not docs:
            return y, {f["id"]: {"status": "GREY", "reason": "text", "detail": "Needs filing text: no 10-K, 10-Q or 8-K could be read for this window."} for f in flags}
        in_keys = needs.get(y) or []
        sig = hashlib.sha1(json.dumps([VERSION, model, [d["label"] for d in docs], sorted((f["id"], f["g"], f["y"], f["r"]) for f in flags),
                                       sorted(in_keys)]).encode()).hexdigest()
        cpath = CACHE / f"{ticker}_{y}_{sig}.json"
        packs, prompt_parts = {}, []
        for f in flags:
            sp = specs[f["id"]]
            rule = rule_of(f["id"], rules_by_id) or (rules.get(_rule_for(sp.what)) if _rule_for(sp.what) else None)
            rid = rule["flag"] if rule else None
            ps = retrieve(docs, f, sp.what, rule)
            packs[f["id"]] = (rid, ps)
            prompt_parts.append(json.dumps({
                "id": f["id"], "flag": f["name"], "needs": sp.what, "formula": f["formula"], "inputs": f.get("inputs", ""),
                "green": f["g"], "yellow": f["y"], "red": f["r"],
                "rule": ({"where": rule["where"], "extract": rule["extract"], "when_grey": rule.get("grey", "")} if rule else None),
                "passages": [{"doc": p["doc"], "text": p["text"]} for p in ps]}, ensure_ascii=False))
        in_packs, in_parts = {}, []
        end = period_ends[years.index(y)]
        for k in in_keys:
            lab, kind = labels[k]
            ps = retrieve(docs, {"name": lab, "inputs": where.get(k, ""), "formula": ""}, lab, {"extract": where.get(k, "")}, k=4, budget=5000)
            in_packs[k] = ps
            in_parts.append(json.dumps({"key": k, "input": lab, "type": "twelve-month flow" if kind == "flow" else f"balance on {end}",
                                        "where": where.get(k, ""), "passages": ps}, ensure_ascii=False))
        if cpath.exists():
            ans = json.loads(cpath.read_text())
        else:
            if time.time() - t0 > deadline_s:
                return y, {f["id"]: {"status": "GREY", "reason": "text", "detail": "Needs filing text: reading did not finish in time. Re-run to complete it."} for f in flags}
            head = (f"Window: twelve months ending {end}.\nDocuments: " + "; ".join(f"{d['id']} = {d['label']}" for d in docs)
                    + f"\nCompany figures for this window ($ millions, from XBRL): {json.dumps(fin.get(y, {}))}\n\nFlags:\n")
            body = head + ("\n".join(prompt_parts) if prompt_parts else "(none)")
            if in_parts:
                body += "\n\nInputs (Part 2):\n" + "\n".join(in_parts)
            if collect is not None:  # batch mode: hand the prompt back, the caller asks once for all years
                collect[y] = (body, cpath, bool(in_parts))
                return y, None
            try:
                t1 = time.time()
                progress.mark(f"AI call {y} start ({len(body)} chars)")
                ans = _ask(prov, body, key, model, system=SYSTEM + ("\n\nPart 2 — " + INPUT_SYSTEM.replace('Answer with JSON only: {"inputs"', 'Put these in the same JSON object as the flags, as {"flags": [...], "inputs"') if in_parts else ""))
                cpath.write_text(json.dumps(ans))
                done_at[y] = round(time.time() - t1, 1)
                progress.mark(f"AI call {y} done")
            except Exception as e:
                why = str(e) if isinstance(e, AIError) else type(e).__name__
                errors.append(why)
                progress.mark(f"AI call {y} failed: {why}")
                return y, {f["id"]: {"status": "GREY", "reason": "text", "detail": f"Needs filing text: the AI reader failed ({why}). Re-run to try again."} for f in flags}
        by_id = {a.get("id"): a for a in ans.get("flags", []) if isinstance(a, dict)}
        docmap = {d["id"]: d for d in docs}
        whole = []  # the full text of this window's filings, for quotes taken from outside the flag's own passages

        def in_filings(q):
            if not whole:
                whole.append(_norm(" \n ".join(c for d in docs for c in d["chunks"])))
            return quote_ok(q, whole[0])
        scale = max([abs(v) for v in (fin.get(y) or {}).values() if isinstance(v, (int, float))] or [0])
        ins = ans.get("inputs") or []
        if isinstance(ins, dict):  # {"key": {...}} instead of a list
            ins = [{"key": k_, **v_} for k_, v_ in ins.items() if isinstance(v_, dict)]
        for a in ins:
            k = a.get("key") if isinstance(a, dict) else None
            val = a.get("value") if isinstance(a, dict) else None
            if isinstance(val, str):
                try:
                    val = float(val.replace(",", "").replace("$", "").strip("() ")) * (-1 if val.strip().startswith("(") else 1)
                except ValueError:
                    val = None
            if k not in in_packs and isinstance(a, dict):  # the model answered with the input's name instead of its key
                nm = _norm(str(a.get("key") or a.get("input") or ""))
                k = next((kk for kk in in_packs if _norm(labels.get(kk, ("", ""))[0]) == nm or _norm(kk) == nm), k)
            if k not in in_packs:
                IN_STATS["unknown key"] += 1
                continue
            if not a.get("found") or not isinstance(val, (int, float)):
                IN_STATS["not found"] += 1
                continue
            if not (quote_ok(a.get("quote", ""), _norm(" \n ".join(p["text"] for p in in_packs[k]))) or in_filings(a.get("quote", ""))):
                IN_STATS["quote not in filing"] += 1
                continue
            v = float(val)
            if scale and abs(v) > 5 * scale:  # rule T4 sanity check
                IN_STATS["failed size check"] += 1
                continue
            IN_STATS["used"] += 1
            d = docmap.get(a.get("doc")) or (docmap.get(in_packs[k][0]["doc"]) if in_packs[k] else None)
            got_inputs[(k, y)] = {"val": v, "quote": a["quote"], "src": d["src"] if d else None, "annual": bool(a.get("annual")), "asOf": a.get("as_of")}
        res = {}
        for f in flags:
            a = by_id.get(f["id"]) or {}
            rid, ps = packs[f["id"]]
            ptext = _norm(" \n ".join(p["text"] for p in ps))
            read_list = ", ".join(d["label"] for d in docs)
            base = {"sections": f"AI reader ({USED.get(model, model)}) over: {read_list}", "rule": rid}
            rule = rules.get(rid) if rid else None
            quote0 = (a.get("quote") or "").strip()
            if a.get("found") and not (quote_ok(quote0, ptext) or in_filings(quote0)) and a.get("value") in (0, 0.0, None) \
                    and (a.get("status") in ("G", None) or re.search(r"\b(no|none|not)\b", quote0, re.I)):
                a = {**a, "found": False}  # 'nothing to report' written in the model's own words: same as not found
            if not a.get("found"):
                if rule and re.search(r"Not applicable if", rule.get("grey", ""), re.I):
                    res[f["id"]] = {**base, "status": "NA", "reason": "na", "detail": f"Not applicable: {rule['grey']}"}
                elif (rule and rule.get("neverGrey")) or rid in ABSENT_GREEN:
                    res[f["id"]] = {**base, "status": "G", "value": 0 if "count" in (a.get("unit") or "count") else None, "unit": "count",
                                    "detail": "None disclosed in the filings read for this window (the rule treats no disclosure as none)."}
                else:
                    res[f["id"]] = {**base, "status": "GREY", "reason": "text",
                                    "detail": f"Needs filing text: {sp_what(specs, f)} was not found in the filings read ({read_list})."}
                continue
            quote = (a.get("quote") or "").strip()
            if not (quote_ok(quote, ptext) or in_filings(quote)):
                res[f["id"]] = {**base, "status": "GREY", "reason": "text",
                                "detail": "Needs filing text: the AI answer could not be matched to a sentence in the filing, so it was not used.",
                                "unmatchedQuote": quote[:300]}
                continue
            val = a.get("value")
            val = float(val) if isinstance(val, (int, float)) else None
            st = grade_text(f, val, a.get("status")) if val is not None else None
            if st is None and val is None and a.get("status") in ("G", "Y", "R"):
                st = a.get("status")  # thresholds are words only (e.g. 'Pressure and no impairment'): the model's reading, with its quote
            if st is None:
                res[f["id"]] = {**base, "status": "GREY", "reason": "text", "quote": quote,
                                "detail": "Needs filing text: the filing mentions this item but the value could not be graded."}
                continue
            d = docmap.get(a.get("doc")) or (docmap.get(ps[0]["doc"]) if ps else None)
            res[f["id"]] = {**base, "status": st, "value": val, "unit": _unit(a.get("unit")), "quote": quote, "source": d["src"] if d else None,
                            "detail": (a.get("summary") or "").strip() + (f" Calculation: {a['calc']}" if a.get("calc") else ""), "ai": True}
        return y, res

    out = {}
    if prov == "gemini":
        # Free Gemini keys allow only a few requests a day (20 on Flash), so every year of a company goes in ONE request.
        collect = {}
        for y in years:
            run_year(y, collect)
        if len(collect) > 1:
            parts = [f"=== WINDOW {y} ===\n{b}" for y, (b, _, _) in sorted(collect.items())]
            any_in = any(v[2] for v in collect.values())
            sysm = (SYSTEM + ("\n\nPart 2 — " + INPUT_SYSTEM.replace('Answer with JSON only: {"inputs"', 'Put these in the same JSON object as the flags, as {"flags": [...], "inputs"') if any_in else "")
                    + "\n\nThis request holds several windows (one per year); document ids (D1, D2...) are local to each window. "
                    "Answer with JSON only: {\"years\": {\"<year>\": <the JSON object described above for that window>}}.")
            try:
                t1 = time.time()
                progress.mark(f"AI call for {len(collect)} years start ({sum(len(p) for p in parts)} chars)")
                ans = _ask(prov, "\n\n".join(parts), key, model, system=sysm, max_tokens=24000)
                for y, (_, cpath, _) in collect.items():
                    one = (ans.get("years") or {}).get(str(y))
                    if isinstance(one, dict):
                        cpath.write_text(json.dumps(one))
                done_at["all years"] = round(time.time() - t1, 1)
                progress.mark("AI call for all years done")
            except Exception as e:
                why = str(e) if isinstance(e, AIError) else type(e).__name__
                errors.append(why)
                progress.mark(f"AI call failed: {why}")
                if isinstance(e, AIError) and "quota" in why.lower():
                    res = {f["id"]: {"status": "GREY", "reason": "text", "detail": f"Needs filing text: the AI reader's free daily quota is used up ({why}). Re-run later."} for f in flags}
                    for y in years:
                        for fid, r in res.items():
                            out.setdefault(fid, {})[y] = r
                    status = f"AI reader on ({model}); errors: {why}"
                    return (out, events, status, got_inputs) if with_inputs else (out, events, status)
    # Years run in parallel (cache hits after the batch call above).
    with cf.ThreadPoolExecutor(max_workers=3) as ex:
        for y, res in ex.map(run_year, years):
            for fid, r in res.items():
                out.setdefault(fid, {})[y] = r
    status = (f"AI reader on ({USED.get(model, model)}); filings fetched in {t_fetch:.0f}s"
              + (f"; AI time per year: " + ", ".join(f"{y} {t}s" for y, t in sorted(done_at.items())) if done_at else "")
              + (f"; inputs: " + ", ".join(f"{k} {v}" for k, v in IN_STATS.items()) if IN_STATS else "")
              + (f"; errors: {errors[0]}" if errors else ""))
    return (out, events, status, got_inputs) if with_inputs else (out, events, status)


def _tcond(t):
    """Text-flag threshold → (op, number). Handles 'None disclosed', 'No transfers', '0', '1 change', '≥ 2 events', '≤ 3%'."""
    from .engine import _cond  # noqa: PLC0415
    t = (t or "").strip()
    if re.match(r"^(none|no\b|0\b|0 changes|zero)", t, re.I):
        return ("=", 0.0)
    m = re.match(r"^(\d+)\s*(events?|changes?|waivers?|amendments?|orders?)?\b(?!\s*[%.x])", t, re.I)
    if m and not re.match(r"^\d+\s*%", t):
        return ("=", float(m.group(1)))
    return _cond(t)


def grade_text(flag, val, model_status=None):
    """Grade a text-flag value with the library thresholds (rule D1). The model's colour is used only where the Red
    limit adds a condition the number cannot show (", or any default / consent order / fine above …") and the model says Red."""
    from .engine import _ok  # noqa: PLC0415
    if val is None:
        return None
    g, y, r = _tcond(flag.get("g")), _tcond(flag.get("y")), _tcond(flag.get("r"))
    if not (g or y or r):
        return None
    ok = lambda c: c is not None and (abs(val - c[1]) < 1e-9 if c[0] == "=" else _ok(val, c))  # noqa: E731
    if model_status == "R" and re.search(r",\s*or\b", flag.get("r") or ""):
        return "R"
    if ok(g):
        return "G"
    if ok(y):
        return "Y"
    if r is None or ok(r) or (g and y):
        return "R"
    return None


_TEXTS = {}


def rule_of(fid, rules_by_id):
    return rules_by_id.get(fid)


def gather(cik, sub, years, period_ends, need_991=False):
    """Documents for each year window (rule B12 / T3), fetched in parallel and memoised per process."""
    filings = filings_list(sub)
    windows = {y: window_filings(filings, e) for y, e in zip(years, period_ends)}
    all_jobs = {}
    for y in years:
        tenk, tenq, eightk, late = windows[y]
        jobs = []
        if tenk:
            jobs.append(("10-K", tenk, None))
        if tenq:
            jobs.append(("10-Q", tenq, None))
        keep = [f for f in eightk if set((f.get("items") or "").split(",")) - {"9.01", "2.02", "7.01", "5.07", ""}]
        # Event 8-Ks first (agreements, acquisitions, impairments, restructuring, auditor, officers), then the rest;
        # up to 20 a window, so a company that files many 8-Ks still has every event 8-K read.
        prio = ("4.01", "4.02", "2.05", "2.06", "1.01", "1.02", "2.01", "2.03", "2.04", "3.01", "5.02", "1.05", "8.01")
        keep.sort(key=lambda f: min((prio.index(i.strip()) for i in (f.get("items") or "").split(",") if i.strip() in prio), default=99))
        for f in keep[:20]:
            jobs.append(("8-K", f, None))
        if need_991:
            er = [f for f in eightk if "2.02" in (f.get("items") or "")]
            if er:
                jobs.append(("8-K Ex.99.1", er[0], "991"))
        all_jobs[y] = jobs

    def fetch(job):
        label, f, kind = job
        k = (f["accessionNumber"], kind)
        if k in _TEXTS:
            return
        for attempt in range(2):  # one retry: SEC occasionally drops a connection under load
            try:
                t1 = time.time()
                t = _exhibit_991(cik, f) if kind == "991" else _doc_text(cik, f, cap=300_000 if label == "8-K" else 1_500_000)
                if label == "10-K" and not re.search(r"item\s*8\.?\s*financial statements", t[200000:] if len(t) > 400000 else t, re.I):
                    # some companies (many banks) file the annual report itself as Exhibit 13: read it too
                    try:
                        t = t + "\n\n[Exhibit 13]\n" + (_exhibit(cik, f, r"ex[-_]?13", cap=1_500_000) or "")
                    except Exception:
                        pass
                if label == "8-K" and kind != "991" and len(t) < 8000:
                    # a short 8-K cover usually puts the amounts in its press-release exhibit: read that too
                    try:
                        t = t + "\n\n[Exhibit 99.1]\n" + (_exhibit_991(cik, f) or "")
                    except Exception:
                        pass
                _TEXTS[k] = _strip_risk(t) if label in ("10-K", "10-Q") else t
                progress.mark(f"read {label} {f['filingDate']} in {time.time() - t1:.1f}s ({len(t) // 1000}k chars)")
                return
            except Exception as e:
                _TEXTS.pop(k, None)  # a failed download is retried on the next run, not remembered
                progress.mark(f"could not read {label} {f['filingDate']}: {type(e).__name__}")
                time.sleep(1)

    with cf.ThreadPoolExecutor(max_workers=6) as ex:
        list(ex.map(fetch, [j for js in all_jobs.values() for j in js]))
    return all_jobs, _TEXTS


def _docs(cik, jobs, texts):
    docs = []
    for n, (label, f, kind) in enumerate(jobs, 1):
        t = texts.get((f["accessionNumber"], kind))
        if t:
            docs.append({"id": f"D{n}", "label": f"{label} filed {f['filingDate']}" + (f" (items {f.get('items')})" if label == "8-K" else ""),
                         "src": {"form": label, "filed": f["filingDate"], "url": sec.filing_url(cik, f["accessionNumber"], f["primaryDocument"])},
                         "chunks": _chunks(t)})
    return docs


INPUT_SYSTEM = """You read SEC filings to find single numeric inputs that are not tagged in XBRL (rule C9 of the rulebook).
For each requested input you get its name, whether it is a twelve-month flow or a balance on a date, where the rulebook says
to read, and passages copied from the filings for one window.
Rules: use only the passages; copy the exact sentence or table row you used into "quote" (verbatim, at most 60 words);
give the value in US$ millions with its natural sign (expenses and payments as positive amounts); for a flow give the amount
for the twelve months ending on the window's end date, or for the fiscal year if only an annual figure is stated (then set
"annual": true); for a balance give the amount on the end date or the latest date stated. If the passages state that the
item is zero or none, return 0 with that sentence. If the filing gives the item only in parts (for example long-term
debt shown separately for each business, or current and non-current portions), add the parts, quote the rows you added
(separated by " ... ") and show the sum in "calc". If you cannot find it, "found": false. Never estimate.
Answer with JSON only: {"inputs":[{"key":..., "found":true|false, "value":number|null, "annual":true|false, "as_of":"YYYY-MM-DD"|null,
"quote":"...", "doc":"D1", "calc":"..."}]}"""


def read_inputs(cik, ticker, sub, years, period_ends, needs, labels, where, fin, deadline_s=120):
    """Rule C9: read untagged numeric inputs from the filing text. needs: {year: [input key]}; labels: {key: (label, kind)};
    where: {key: 'where to read'}. Returns {(key, year): {"val", "quote", "src", "annual"}}."""
    prov, key, model = provider()
    if not key or not any(needs.values()):
        return {}
    t0 = time.time()
    all_jobs, texts = gather(cik, sub, years, period_ends)
    out = {}

    def run_year(y):
        keys = needs.get(y) or []
        docs = _docs(cik, all_jobs.get(y, []), texts)
        if not keys or not docs:
            return y, {}
        end = period_ends[years.index(y)]
        sig = hashlib.sha1(json.dumps([VERSION, "inputs", model, [d["label"] for d in docs], sorted(keys)]).encode()).hexdigest()
        cpath = CACHE / f"{ticker}_{y}_in_{sig}.json"
        packs, parts = {}, []
        for k in keys:
            lab, kind = labels[k]
            fake = {"name": lab, "inputs": where.get(k, ""), "formula": ""}
            ps = retrieve(docs, fake, lab, {"extract": where.get(k, "")}, k=4, budget=5000)
            packs[k] = ps
            parts.append(json.dumps({"key": k, "input": lab, "type": "twelve-month flow" if kind == "flow" else f"balance on {end}",
                                     "where": where.get(k, ""), "passages": ps}, ensure_ascii=False))
        if cpath.exists():
            ans = json.loads(cpath.read_text())
        else:
            if time.time() - t0 > deadline_s:
                return y, {}
            head = (f"Window: twelve months ending {end}. Documents: " + "; ".join(f"{d['id']} = {d['label']}" for d in docs)
                    + f"\nCompany figures ($M): {json.dumps(fin.get(y, {}))}\n\nInputs:\n")
            try:
                ans = _ask_inputs(prov, head + "\n".join(parts), key, model)
                cpath.write_text(json.dumps(ans))
            except Exception:
                return y, {}
        docmap = {d["id"]: d for d in docs}
        res = {}
        scale = max([abs(v) for v in (fin.get(y) or {}).values() if isinstance(v, (int, float))] or [0])
        for a in ans.get("inputs", []):
            k = a.get("key")
            if k not in packs or not a.get("found") or not isinstance(a.get("value"), (int, float)):
                continue
            ptext = _norm(" \n ".join(p["text"] for p in packs[k]))
            if not quote_ok(a.get("quote", ""), ptext):
                continue
            v = float(a["value"])
            if scale and abs(v) > 5 * scale:  # rule T4 sanity check: cannot be larger than the totals it belongs to
                continue
            d = docmap.get(a.get("doc")) or (docmap.get(packs[k][0]["doc"]) if packs[k] else None)
            res[(k, y)] = {"val": v, "quote": a["quote"], "src": d["src"] if d else None, "annual": bool(a.get("annual")), "asOf": a.get("as_of")}
        return y, res

    with cf.ThreadPoolExecutor(max_workers=3) as ex:
        for y, res in ex.map(run_year, years):
            out.update(res)
    return out


def _ask_inputs(prov, prompt, key, model):
    return _ask(prov, prompt, key, model, system=INPUT_SYSTEM)


def sp_what(specs, f):
    w = specs[f["id"]].what
    return w[0].lower() + w[1:] if w else "the item"


def _unit(u):
    return {"%": "%", "count": "count", "$M": "$M", "x": "x", "days": "days", "pp": "pp"}.get((u or "").strip(), None)
