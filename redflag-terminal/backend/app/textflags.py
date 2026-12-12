"""Critical [GATE] flags read from filings (Text Flag Rules sheet). The code extracts facts; the colour comes from fixed rules.
Every non-Grey result quotes the sentence it came from and links the filing.

c10.mw    material weakness  — 10-K Item 9A / auditor's ICFR report
c10.audit restatement (8-K Item 4.02), going-concern language, auditor change (8-K Item 4.01)
c10.ctrl  worst of material weakness, restatement and going concern
"""
import html
import re
import time
from datetime import date, timedelta

from . import sec

SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z(])")
COND = re.compile(r"\b(could|may|might|would|if|whether|cannot assure|no assurance)\b", re.I)


def _text(raw: bytes) -> str:
    s = raw.decode("utf-8", errors="ignore")
    s = re.sub(r"(?is)<(script|style|ix:header)[^>]*>.*?</\1>", " ", s)
    s = re.sub(r"(?s)<[^>]+>", " ", s)
    s = html.unescape(s).replace("\xa0", " ")
    return re.sub(r"\s+", " ", s)


def _sentences(text, pattern):
    for sent in SENT.split(text):
        if re.search(pattern, sent, re.I):
            yield sent.strip()[:600]


def _item9a(text):
    starts = [m.start() for m in re.finditer(r"item\s*9a\.?\s*[\-–—:]?\s*controls\s+and\s+procedures", text, re.I)]
    if not starts:
        return text
    st = starts[-1] if len(starts) > 1 else starts[0]
    end = re.search(r"item\s*9b", text[st + 50:], re.I)
    return text[st: st + 50 + end.start()] if end else text[st: st + 60000]


def material_weakness(text):
    sec9a = _item9a(text)
    neg = list(_sentences(sec9a, r"(not effective|were ineffective|was ineffective|did not maintain effective|has not maintained effective|adverse opinion)"))
    mw = list(_sentences(sec9a, r"material weakness"))
    if neg:
        return "R", "Internal control reported as not effective / material weakness.", neg[0]
    rem = [s for s in mw if re.search(r"remediat", s, re.I) and not re.search(r"\bno material weakness", s, re.I)]
    sig = list(_sentences(sec9a, r"significant deficienc(y|ies) (was|were|has been) (identified|disclosed)"))
    if rem:
        return "Y", "A material weakness was remediated in the period.", rem[0]
    if sig:
        return "Y", "A significant deficiency was disclosed.", sig[0]
    eff = list(_sentences(sec9a, r"(concluded|conclude|determined)[^.]{0,200}\beffective\b"))
    if eff:
        return "G", "Management concluded internal control is effective.", eff[0]
    return None, "Item 9A conclusion not found.", ""


def going_concern(text):
    for s in _sentences(text, r"substantial doubt[^.]{0,200}going concern"):
        if COND.search(s.split("substantial doubt")[0]):
            continue
        if re.search(r"alleviat", s, re.I) and not re.search(r"not (been )?alleviat", s, re.I):
            return "Y", "Substantial doubt raised but alleviated by management's plans.", s
        return "R", "Substantial doubt about the ability to continue as a going concern.", s
    return "G", "No going-concern doubt stated.", ""


def little_r(text):
    for s in _sentences(text, r"(revised|revision)[^.]{0,250}(immaterial|not material)[^.]{0,250}(prior|previously)"):
        return s
    return None


WORST = {"R": 3, "Y": 2, "G": 1, None: 0}


def worst(*items):
    best = max(items, key=lambda t: WORST[t[0]])
    return best


# ============================================================== readers for [TEXT] flags (Text Flag Rules sheet) ====
MONEY = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)\s*(billion|million|thousand)?", re.I)
READERS = {  # spec "what" text → reader kind
    "useful lives": "life", "government investigations": "reg", "Formal agreements, consent orders": "superv",
    "Complete response letters": "fda", "Covenant waivers": "cov", "cost classification": "cogsclass", "AFS to HTM": "reclass",
}
PATTERNS = {
    "reg": r"\b(subpoena|civil investigative demand|wells notice|consent order|cease[- ]and[- ]desist|deferred prosecution agreement|"
           r"grand jury|formal (order of )?investigation|(sec|department of justice|doj|ftc|attorney general)[^.]{0,80}(investigat|inquir))",
    "superv": r"\b(formal (written )?agreement|consent order|cease[- ]and[- ]desist|memorandum of understanding|capital restriction)",
    "fda": r"\b(complete response letter|clinical hold|warning letter|import alert|(voluntary |product )?recall(ed)? (of|the))",
    "cov": r"\b(waiver|waived|amend(ed|ment))[^.]{0,120}\bcovenant|\bcovenant[^.]{0,120}\b(waiver|waived|amend(ed|ment))|"
           r"\b(event of default (has )?occurred|was not in compliance|were not in compliance|breach(ed)? (of )?(the |its )?(financial )?covenant)",
    "cogsclass": r"reclassif[^.]{0,200}(cost of (revenue|sales|goods)|gross margin)|(cost of (revenue|sales|goods))[^.]{0,200}reclassif|"
                 r"change[^.]{0,40}(classification|presentation)[^.]{0,120}(cost of (revenue|sales)|operating expense)",
    "life": r"(chang|extend|increas|revis|lengthen)[^.]{0,80}(estimated )?useful li(fe|ves)|useful li(fe|ves)[^.]{0,80}(chang|extend|increas|revis)",
    "reclass": r"transferr?(ed|ing)[^.]{0,160}available[- ]for[- ]sale[^.]{0,160}held[- ]to[- ]maturity",
}
BOILER = re.compile(r"\b(could|may|might|would|if we|cannot assure|no assurance|from time to time|in the ordinary course|"
                    r"are reviewed|is reviewed|periodically|we review|reasonably possible|subject to)\b", re.I)


def _strip_risk_factors(text):
    """Drop Item 1A (risk factors): hypothetical events there are not disclosures of events."""
    best = None
    for m in re.finditer(r"item\s*1a\.?\s*[\-–—:]?\s*risk\s+factors", text, re.I):
        end = re.search(r"item\s*(1b|1c|2)\.?\s*[\-–—:]?\s*(unresolved|cybersecurity|properties)", text[m.end():], re.I)
        if end and (best is None or end.start() > best[1] - best[0]):
            best = (m.start(), m.end() + end.start())
    return text[:best[0]] + " " + text[best[1]:] if best else text


def _norm(sent):
    return re.sub(r"[^a-z ]", "", sent.lower())[:220]


def _money_m(sent):
    m = MONEY.search(sent)
    if not m:
        return None
    v = float(m.group(1).replace(",", ""))
    return v * {"billion": 1000, "million": 1, "thousand": 0.001}.get((m.group(2) or "").lower(), 1e-6)


def read_events(kind, text, prior_text):
    """New (not in last year's 10-K), non-hypothetical sentences matching the rule's terms."""
    body = _strip_risk_factors(text)
    prior = {_norm(x) for x in _sentences(_strip_risk_factors(prior_text), PATTERNS[kind])} if prior_text else set()
    found, seen = [], set()
    for sent in _sentences(body, PATTERNS[kind]):
        if BOILER.search(sent) and kind not in ("reclass",):
            continue
        n = _norm(sent)
        if n in seen or n in prior:
            continue
        seen.add(n)
        found.append(sent)
    return found


def reader_result(kind, text, prior_text, fin, src, eightk_204=0):
    """Colour per the Text Flag Rules sheet. fin: {"pretax", "ebit", "eq"} in $M for the year."""
    ev = read_events(kind, text, prior_text)
    where = f"{src['form']} filed {src['filed']} (whole document except Item 1A risk factors)" if src else "10-K"
    base = {"source": src, "sections": where, "events": ev[:5], "value": None}
    if kind == "life":
        if not ev:
            return {**base, "status": "G", "detail": "No change in estimated useful lives disclosed (rule c04.life: never Grey).", "quote": ""}
        amt, pt = _money_m(ev[0]), fin.get("pretax")
        if amt is None or not pt or pt <= 0:
            return {**base, "status": "GREY", "reason": "text", "detail": "Needs filing text: useful-life change disclosed but its effect is not stated as an amount.", "quote": ev[0]}
        pct = amt / pt * 100
        return {**base, "status": "Y" if pct <= 3 else "R", "value": pct, "unit": "%", "quote": ev[0],
                "detail": f"Useful-life change effect ${amt:,.0f}M = {pct:.1f}% of pre-tax income."}
    if kind == "reclass":
        if not ev:
            return {**base, "status": "G", "detail": "No transfer from available-for-sale to held-to-maturity disclosed.", "quote": ""}
        amt, eq = _money_m(ev[0]), fin.get("eq")
        if amt is None or not eq:
            return {**base, "status": "GREY", "reason": "text", "detail": "Needs filing text: transfer disclosed without an amount.", "quote": ev[0]}
        pct = amt / eq * 100
        return {**base, "status": "Y" if pct <= 5 else "R", "value": pct, "unit": "%", "quote": ev[0],
                "detail": f"Securities moved to held-to-maturity ${amt:,.0f}M = {pct:.1f}% of equity."}
    n = len(ev) + (eightk_204 if kind == "cov" else 0)
    severe = False
    if kind in ("reg", "superv"):
        severe = any(re.search(r"consent order|cease[- ]and[- ]desist", e, re.I) for e in ev)
        if kind == "reg" and fin.get("ebit"):
            severe = severe or any((_money_m(e) or 0) > 0.05 * abs(fin["ebit"]) and re.search(r"\b(fine|penalt)", e, re.I) for e in ev)
    if kind == "cov":
        severe = eightk_204 > 0 or any(re.search(r"event of default|not in compliance|breach", e, re.I) for e in ev)
    status = "G" if n == 0 else ("R" if n >= 2 or severe else "Y")
    label = {"reg": "new government investigations, subpoenas, orders or fines", "superv": "supervisory actions",
             "fda": "FDA / regulatory events", "cov": "covenant waivers, amendments or defaults", "cogsclass": "cost-classification changes"}[kind]
    return {**base, "status": status, "value": n, "unit": "count", "quote": ev[0] if ev else "",
            "detail": f"{n} {label} first disclosed in the window" + (" (includes an order, default or large fine)" if severe and n else "") + "."}


def run(cik, submissions, fy_ends, years, deadline_s=35, readers=None, fin=None):
    """Returns {"mw": {year: res}, "audit": {...}, "ctrl": {...}, <flag id>: {year: res}}.
    readers: {flag id: reader kind}; fin: {year: {"pretax", "ebit", "eq"}} in $M."""
    readers, fin = readers or {}, fin or {}
    t0 = time.time()
    rec = submissions.get("filings", {}).get("recent", {})
    filings = [{k: rec[k][i] for k in ("form", "filingDate", "reportDate", "accessionNumber", "primaryDocument", "items") if k in rec}
               for i in range(len(rec.get("form", [])))]
    out = {"mw": {}, "audit": {}, "ctrl": {}}
    for fid in readers:
        out[fid] = {}
    texts = {}

    def tenk_for(e):
        return next((f for f in filings if f["form"] in ("10-K", "10-K405", "10-KT") and f.get("reportDate")
                     and date.fromisoformat(f["reportDate"]) <= e + timedelta(days=20)), None)

    def text_of(f):
        if f is None:
            return None
        k = f["accessionNumber"]
        if k not in texts:
            texts[k] = None
            if time.time() - t0 < deadline_s:
                try:
                    texts[k] = _text(sec._get(sec.filing_url(cik, k, f["primaryDocument"]), ttl=60 * 86400, binary=True))
                except Exception:
                    texts[k] = None
        return texts[k]

    for y, end in zip(years, fy_ends):
        e = date.fromisoformat(end)
        start = e - timedelta(days=365)
        tenk = tenk_for(e)
        prev_tenk = tenk_for(date.fromisoformat(tenk["reportDate"]) - timedelta(days=200)) if tenk else None
        window_end = date.fromisoformat(tenk["filingDate"]) if tenk else e + timedelta(days=90)
        eightk = [f for f in filings if f["form"].startswith("8-K") and start < date.fromisoformat(f["filingDate"]) <= window_end]
        nonrel = [f for f in eightk if "4.02" in (f.get("items") or "")]
        audchg = [f for f in eightk if "4.01" in (f.get("items") or "")]
        trig = [f for f in eightk if "2.04" in (f.get("items") or "")]

        def src(f):
            return {"form": f["form"], "filed": f["filingDate"], "url": sec.filing_url(cik, f["accessionNumber"], f["primaryDocument"])}

        text = text_of(tenk)
        tsrc = src(tenk) if tenk else None

        # ---- [TEXT] readers
        if readers:
            prior_text = text_of(prev_tenk) if any(k != "life" for k in readers.values()) else None
            for fid, kind in readers.items():
                if text is None:
                    out[fid][y] = {"status": "GREY", "reason": "text", "detail": "Needs filing text: the 10-K for this window could not be read."}
                else:
                    r = reader_result(kind, text, prior_text, fin.get(y, {}), tsrc, len(trig))
                    if prior_text is None and r.get("status") not in ("GREY",) and kind not in ("life",):
                        r["detail"] += " (earlier 10-K not read, so events already disclosed before the window may be included)"
                    out[fid][y] = r

        def res(status, detail, quote, source):
            if status is None:
                return {"status": "GREY", "reason": "text", "detail": detail}
            return {"status": status, "detail": detail, "quote": quote, "source": source, "value": None,
                    "sections": "10-K Item 9A, auditor's report, going-concern note; 8-K Items 4.01 / 4.02 index"}

        mw = material_weakness(text) if text else (None, "Needs filing text: 10-K not available for this year.", "")
        gc = going_concern(text) if text else (None, "Needs filing text: 10-K not available for this year.", "")
        if nonrel:
            rs = ("R", f"8-K Item 4.02 non-reliance notice filed {nonrel[0]['filingDate']} (Big R restatement).", "Item 4.02 — Non-Reliance on Previously Issued Financial Statements", src(nonrel[0]))
        else:
            lr = little_r(text) if text else None
            rs = ("Y", "Immaterial ('little r') revision of prior periods disclosed.", lr, tsrc) if lr else ("G", "No restatement found (never Grey: no filing means none).", "", tsrc)
        ac = ("Y", f"Auditor change: 8-K Item 4.01 filed {audchg[0]['filingDate']}.", "Item 4.01 — Changes in Registrant's Certifying Accountant", src(audchg[0])) if audchg else ("G", "No auditor change.", "", tsrc)

        out["mw"][y] = res(mw[0], mw[1], mw[2], tsrc)
        if text is None and not nonrel and not audchg:
            out["audit"][y] = res(None, "Needs filing text: 10-K not available for this year.", "", None)
            out["ctrl"][y] = res(None, "Needs filing text: 10-K not available for this year.", "", None)
            continue
        a = worst((gc[0], gc[1], gc[2], tsrc), rs, ac)
        out["audit"][y] = res(a[0], a[1], a[2], a[3])
        c = worst((mw[0], mw[1], mw[2], tsrc), rs, (gc[0], gc[1], gc[2], tsrc))
        out["ctrl"][y] = res(c[0], c[1], c[2], c[3])
    return out
