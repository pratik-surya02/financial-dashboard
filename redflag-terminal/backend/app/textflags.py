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


def run(cik, submissions, fy_ends, years, deadline_s=35):
    """Returns {"mw": {year: res}, "audit": {...}, "ctrl": {...}}."""
    t0 = time.time()
    rec = submissions.get("filings", {}).get("recent", {})
    filings = [{k: rec[k][i] for k in ("form", "filingDate", "reportDate", "accessionNumber", "primaryDocument", "items") if k in rec}
               for i in range(len(rec.get("form", [])))]
    out = {"mw": {}, "audit": {}, "ctrl": {}}
    for y, end in zip(years, fy_ends):
        e = date.fromisoformat(end)
        start = e - timedelta(days=365)
        # the latest annual report covering the TTM window (its fiscal year ends on or before the period end)
        tenk = next((f for f in filings if f["form"] in ("10-K", "10-K405", "10-KT") and f.get("reportDate")
                     and date.fromisoformat(f["reportDate"]) <= e + timedelta(days=20)), None)
        # 8-K items inside the fiscal year (and up to the 10-K filing date)
        window_end = date.fromisoformat(tenk["filingDate"]) if tenk else e + timedelta(days=90)
        eightk = [f for f in filings if f["form"].startswith("8-K") and start < date.fromisoformat(f["filingDate"]) <= window_end]
        nonrel = [f for f in eightk if "4.02" in (f.get("items") or "")]
        audchg = [f for f in eightk if "4.01" in (f.get("items") or "")]

        def src(f):
            return {"form": f["form"], "filed": f["filingDate"], "url": sec.filing_url(cik, f["accessionNumber"], f["primaryDocument"])}

        text = None
        if tenk and time.time() - t0 < deadline_s:
            try:
                raw = sec._get(sec.filing_url(cik, tenk["accessionNumber"], tenk["primaryDocument"]), ttl=60 * 86400, binary=True)
                text = _text(raw)
            except Exception:
                text = None
        tsrc = src(tenk) if tenk else None

        def res(status, detail, quote, source):
            if status is None:
                return {"status": "GREY", "reason": "text", "detail": detail}
            return {"status": status, "detail": detail, "quote": quote, "source": source, "value": None}

        mw = material_weakness(text) if text else (None, "10-K text not available for this year.", "")
        gc = going_concern(text) if text else (None, "10-K text not available for this year.", "")
        if nonrel:
            rs = ("R", f"8-K Item 4.02 non-reliance notice filed {nonrel[0]['filingDate']} (Big R restatement).", "Item 4.02 — Non-Reliance on Previously Issued Financial Statements", src(nonrel[0]))
        else:
            lr = little_r(text) if text else None
            rs = ("Y", "Immaterial ('little r') revision of prior periods disclosed.", lr, tsrc) if lr else ("G", "No restatement found.", "", tsrc)
        ac = ("Y", f"Auditor change: 8-K Item 4.01 filed {audchg[0]['filingDate']}.", "Item 4.01 — Changes in Registrant's Certifying Accountant", src(audchg[0])) if audchg else ("G", "No auditor change.", "", tsrc)

        out["mw"][y] = res(mw[0], mw[1], mw[2], tsrc)
        if text is None and not nonrel and not audchg:
            out["audit"][y] = res(None, "10-K text not available for this year.", "", None)
            out["ctrl"][y] = res(None, "10-K text not available for this year.", "", None)
            continue
        a = worst((gc[0], gc[1], gc[2], tsrc), rs, ac)
        out["audit"][y] = res(a[0], a[1], a[2], a[3])
        c = worst((mw[0], mw[1], mw[2], tsrc), rs, (gc[0], gc[1], gc[2], tsrc))
        out["ctrl"][y] = res(c[0], c[1], c[2], c[3])
    return out
