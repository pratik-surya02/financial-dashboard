"""SEC EDGAR client (stdlib only). SEC asks for a descriptive User-Agent with a contact e-mail
and at most 10 requests/second: set SEC_USER_AGENT="RedFlag Terminal you@example.com"."""
import gzip
import json
import os
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

UA = os.environ.get("SEC_USER_AGENT", "RedFlag Terminal research contact@example.com")
def _writable_dir(preferred: Path) -> Path:
    """Serverless hosts (Vercel, Lambda) only allow writes under /tmp."""
    for d in ([] if os.environ.get("VERCEL") else [preferred]) + [Path("/tmp/redflag-cache")]:
        try:
            d.mkdir(parents=True, exist_ok=True)
            (d / ".w").write_text("ok")
            return d
        except OSError:
            continue
    return Path("/tmp")


CACHE_DIR = _writable_dir(Path(os.environ.get("RF_CACHE_DIR", Path(__file__).resolve().parent.parent / "cache")))
_lock = threading.Lock()
_last = [0.0]


def _get(url: str, ttl: int = 86400, binary: bool = False):
    """GET with on-disk cache and SEC-friendly throttling."""
    key = CACHE_DIR / ("http_" + "".join(c if c.isalnum() else "_" for c in url)[-180:])
    if key.exists() and time.time() - key.stat().st_mtime < ttl:
        data = key.read_bytes()
    else:
        with _lock:
            wait = 0.12 - (time.time() - _last[0])
            if wait > 0:
                time.sleep(wait)
            _last[0] = time.time()
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
        for attempt in range(3):  # rule 2.7: if SEC refuses a request, wait and retry
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    data = r.read()
                    if r.headers.get("Content-Encoding") == "gzip":
                        data = gzip.decompress(data)
                break
            except urllib.error.HTTPError as e:
                if e.code in (403, 429, 500, 502, 503) and attempt < 2:
                    time.sleep(2 * (attempt + 1))
                    continue
                if e.code == 403:
                    raise RuntimeError("SEC EDGAR refused the request (HTTP 403). SEC limits each server to 10 requests a "
                                       "second and blocks it for about 10 minutes when that is exceeded; try again shortly. "
                                       "Also check SEC_USER_AGENT names the site and a contact email.") from None
                raise
        key.write_bytes(data)
    return data if binary else json.loads(data)


def ticker_map() -> dict:
    """{'AAPL': {'cik': '0000320193', 'name': 'Apple Inc.'}, ...} for every SEC-registered ticker."""
    raw = _get("https://www.sec.gov/files/company_tickers.json", ttl=7 * 86400)
    return {v["ticker"].upper(): {"cik": str(v["cik_str"]).zfill(10), "name": v["title"]} for v in raw.values()}


KEEP_FORMS = {"10-K", "10-Q", "8-K", "10-K/A", "10-Q/A", "8-K/A", "NT 10-K", "NT 10-Q", "10-KT", "10-QT", "10-K405",
              "20-F", "40-F", "20-F/A", "40-F/A", "6-K"}
ANNUAL = ("10-K", "10-KT", "10-K405", "20-F", "40-F")


def submissions(cik: str) -> dict:
    """Filing index for the company, limited to the forms the screen uses (rule B2 / B12).
    Heavy filers (banks issuing thousands of 424B2 notes, companies with many Form 4s) push their 10-Ks out of the
    'recent' block, so older index pages are merged in until four annual reports are found."""
    raw = _get(f"https://data.sec.gov/submissions/CIK{cik}.json", ttl=6 * 3600)
    rec = raw.get("filings", {}).get("recent", {}) or {}
    keys = [k for k in ("accessionNumber", "filingDate", "reportDate", "acceptanceDateTime", "form", "items", "primaryDocument", "size") if k in rec]
    rows = [{k: rec[k][i] for k in keys} for i in range(len(rec.get("form", []))) if rec["form"][i] in KEEP_FORMS]
    n_annual = sum(1 for r in rows if r["form"] in ANNUAL)
    from datetime import date as _date, timedelta as _td
    need_back = (_date.today() - _td(days=int(4.4 * 365))).isoformat()  # Year 1 window + one prior year
    for f in (raw.get("filings", {}).get("files") or [])[:30]:  # banks file thousands of notes a year: go deep enough
        if (f.get("filingTo") or "9999") < need_back and n_annual >= 4:
            break
        oldest = min((r.get("filingDate") or "9999") for r in rows) if rows else "9999"
        if n_annual >= 4 and oldest <= need_back:
            break
        try:
            page = _get("https://data.sec.gov/submissions/" + f["name"], ttl=7 * 86400)
        except Exception:
            break
        if not page.get("form"):
            continue
        oldest = min(oldest, min(page.get("filingDate") or ["9999"]))
        for i in range(len(page.get("form", []))):
            if page["form"][i] in KEEP_FORMS:
                rows.append({k: (page.get(k) or [None] * (i + 1))[i] for k in keys})
                n_annual += page["form"][i] in ANNUAL
    rows.sort(key=lambda r: (r.get("filingDate") or "", r.get("acceptanceDateTime") or ""), reverse=True)
    out = {k: v for k, v in raw.items() if k != "filings"}
    out["filings"] = {"recent": {k: [r.get(k) for r in rows] for k in keys}}
    return out


def companyfacts(cik: str) -> dict:
    return _get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json", ttl=6 * 3600)


def merge_facts(old: dict, new: dict) -> dict:
    """Two registrants' companyfacts as one history (predecessor + successor after a reorganisation)."""
    out = {"cik": new.get("cik") or old.get("cik"), "entityName": new.get("entityName") or old.get("entityName"), "facts": {}}
    for src in (old, new):
        for ns, concepts in (src.get("facts") or {}).items():
            dst = out["facts"].setdefault(ns, {})
            for c, node in concepts.items():
                d = dst.setdefault(c, {"label": node.get("label"), "units": {}})
                for u, rows in (node.get("units") or {}).items():
                    d["units"].setdefault(u, []).extend(rows)
    return out


def merge_subs(a: dict, b: dict) -> dict:
    """Two filing indexes as one list, newest first."""
    ra, rb = a["filings"]["recent"], b["filings"]["recent"]
    keys = [k for k in ra if k in rb]
    rows = [{k: r[k][i] for k in keys} for r in (ra, rb) for i in range(len(r.get("form", [])))]
    rows.sort(key=lambda x: (x.get("filingDate") or "", x.get("acceptanceDateTime") or ""), reverse=True)
    out = dict(a)  # predecessor's profile (SIC history), combined filing list
    out["filings"] = {"recent": {k: [x.get(k) for x in rows] for k in keys}}
    return out


def predecessor_cik(ticker: str, name: str, current: str):
    """When the CIK the ticker maps to has no 10-K yet (a new holding company after a reorganisation, e.g. a successor
    issuer), find the registrant that files the 10-Ks under the same ticker through EDGAR full-text search.
    Returns (cik, display name) or (None, None)."""
    import re as _re
    from collections import Counter
    from datetime import date as _date, timedelta as _td
    from urllib.parse import quote
    base = _re.sub(r"\s*/[A-Z]{2,}/\s*$|[,.]|\b(corp(oration)?|inc(orporated)?|co|company|ltd|plc|holdings?|group|the)\b", " ", name or "", flags=_re.I)
    base = " ".join(base.split())
    if not base:
        return None, None
    start = (_date.today() - _td(days=3 * 365)).isoformat()
    url = (f"https://efts.sec.gov/LATEST/search-index?q={quote(chr(34) + base + chr(34))}&forms=10-K,10-Q"
           f"&dateRange=custom&startdt={start}&enddt={_date.today().isoformat()}")
    try:
        res = _get(url, ttl=86400)
    except Exception:
        return None, None
    votes, names = Counter(), {}
    tok = f"({ticker.upper()}"
    for h in (res.get("hits") or {}).get("hits", []):
        src = h.get("_source") or {}
        for c, dn in zip(src.get("ciks") or [], src.get("display_names") or []):
            if c != current and (tok + ")" in dn or tok + "," in dn):
                votes[c] += 1
                names[c] = dn
    if not votes:
        return None, None
    c = votes.most_common(1)[0][0]
    return c, names[c]


def latest_filing(sub: dict, forms=("10-K", "10-K/A", "20-F", "40-F")) -> dict | None:
    rec = sub.get("filings", {}).get("recent", {})
    for i, form in enumerate(rec.get("form", [])):
        if form in forms:
            return {k: rec[k][i] for k in ("accessionNumber", "filingDate", "reportDate", "primaryDocument", "form")}
    return None


def filing_url(cik: str, acc: str, doc: str) -> str:
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{doc}"


def xbrl_instance(cik: str, acc: str, primary_doc: str) -> bytes | None:
    """The inline-XBRL filing ships an extracted instance named <primary>_htm.xml."""
    base = primary_doc.rsplit(".", 1)[0]
    for name in (f"{base}_htm.xml", f"{base}.xml"):
        try:
            return _get(filing_url(cik, acc, name), ttl=30 * 86400, binary=True)
        except Exception:
            continue
    return None


def _instance_facts(xml_bytes, form, filed, accn, extensions_only=False):
    """Every consolidated (no-dimension) us-gaap / dei fact in a filing's own XBRL instance, in companyfacts shape
    (Agent Pack, Agent 1 step 4: do not rely only on companyfacts)."""
    import xml.etree.ElementTree as ET  # noqa: PLC0415
    root = ET.fromstring(xml_bytes)
    loc = lambda t: t.split("}")[-1]  # noqa: E731
    ctx, units = {}, {}
    for c in root.iter():
        t = loc(c.tag)
        if t == "context":
            start = end = None
            dims = False
            for el in c.iter():
                lt = loc(el.tag)
                if lt in ("explicitMember", "typedMember"):
                    dims = True
                elif lt == "startDate":
                    start = el.text.strip()
                elif lt in ("endDate", "instant"):
                    end = el.text.strip()
            if not dims and end:
                ctx[c.get("id")] = (start, end)
        elif t == "unit":
            ms = [(m.text or "").strip().split(":")[-1].upper() for m in c.iter() if loc(m.tag) == "measure"]
            if ms == ["USD"]:
                units[c.get("id")] = "USD"
            elif ms == ["SHARES"]:
                units[c.get("id")] = "shares"
            elif ms == ["USD", "SHARES"]:
                units[c.get("id")] = "USD/shares"
            elif ms == ["PURE"]:
                units[c.get("id")] = "pure"
    out = {}
    for el in root:
        uri = el.tag.split("}")[0] if "}" in el.tag else ""
        std = ("xbrl.org", "w3.org", "fasb.org/srt", "sec.gov/country", "sec.gov/exch", "sec.gov/currency", "xbrl.sec.gov/stpr")
        ns = "us-gaap" if "us-gaap" in uri else ("dei" if "/dei/" in uri else ("ifrs-full" if "ifrs" in uri else
              (None if (not uri or any(x in uri for x in std)) else "company")))
        if extensions_only and ns != "company":
            continue
        if not ns or el.get("contextRef") not in ctx or el.get("unitRef") not in units:
            continue
        try:
            val = float(el.text)
        except (TypeError, ValueError):
            continue
        start, end = ctx[el.get("contextRef")]
        row = {"end": end, "val": val, "form": form, "filed": filed, "accn": accn}
        if start:
            row["start"] = start
        out.setdefault(ns, {}).setdefault(loc(el.tag), {"units": {}})["units"].setdefault(units[el.get("unitRef")], []).append(row)
    return out


def add_recent_instances(facts, cik, sub, max_filings=3):
    """Rule 4.1 / 4.2: the anchor is the latest filed 10-Q or 10-K. When SEC's companyfacts has not yet picked up the
    newest filings, read those filings' own XBRL instances and add their facts (the newest filing wins on overlap)."""
    us = (facts.get("facts") or {}).get("us-gaap") or {}
    latest = ""
    for tag in ("NetIncomeLoss", "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "Assets", "ProfitLoss"):
        for unit in (us.get(tag) or {}).get("units", {}).values():
            for e in unit:
                if str(e.get("form", "")).startswith(("10-Q", "10-K")) and e["end"] > latest:
                    latest = e["end"]
    rec = (sub.get("filings") or {}).get("recent") or {}
    rows = [{k: rec[k][i] for k in ("form", "reportDate", "filingDate", "accessionNumber", "primaryDocument") if k in rec}
            for i in range(len(rec.get("form", [])))]
    newer = [r for r in rows if r.get("form") in ("10-Q", "10-K", "10-Q/A", "10-K/A") and (r.get("reportDate") or "") > latest]
    newer.sort(key=lambda r: r.get("filingDate") or "")
    added = []
    for r in newer[-max_filings:]:
        try:
            inst = xbrl_instance(cik, r["accessionNumber"], r["primaryDocument"])
            if not inst:
                continue
            got = _instance_facts(inst, r["form"], r["filingDate"], r["accessionNumber"])
        except Exception:
            continue
        for ns, tags in got.items():
            dest = facts.setdefault("facts", {}).setdefault(ns, {})
            for tag, node in tags.items():
                for unit, ents in node["units"].items():
                    dest.setdefault(tag, {"units": {}})["units"].setdefault(unit, []).extend(ents)
        added.append(f"{r['form']} for {r['reportDate']} (filed {r['filingDate']})")
    return added


def add_extension_facts(facts, cik, sub, ends=None, max_filings=6):
    """Rule 5.1, last step: the company's own (extension) tags. SEC companyfacts carries only standard taxonomies, so the
    10-K / 10-Q filings for the periods used are read for their consolidated extension facts (namespace 'company')."""
    rec = (sub.get("filings") or {}).get("recent") or {}
    rows = [{k: rec[k][i] for k in ("form", "reportDate", "filingDate", "accessionNumber", "primaryDocument") if k in rec}
            for i in range(len(rec.get("form", [])))]
    if ends is None:  # the periods the report uses: latest 10-Q/10-K, the last four 10-Ks, and the same quarter 1 and 2 years back
        qk = sorted((r for r in rows if r.get("form") in ("10-K", "10-Q") and r.get("reportDate")), key=lambda r: r["reportDate"], reverse=True)
        if not qk:
            return 0
        last = qk[0]["reportDate"]
        ends = {last} | {r["reportDate"] for r in qk if r["form"] == "10-K"}
        ends = sorted(ends, reverse=True)[:4] + [r["reportDate"] for r in qk if r["reportDate"][5:7] == last[5:7] and r["reportDate"] < last][:2]
    want = set(ends)
    picks = []
    for r in sorted(rows, key=lambda r: r.get("filingDate") or "", reverse=True):
        if r.get("form") in ("10-K", "10-Q", "10-K/A", "10-Q/A") and r.get("reportDate") in want and r["reportDate"] not in {p["reportDate"] for p in picks}:
            picks.append(r)
    n = 0
    for r in picks[:max_filings]:
        try:
            inst = xbrl_instance(cik, r["accessionNumber"], r["primaryDocument"])
            got = _instance_facts(inst, r["form"], r["filingDate"], r["accessionNumber"], extensions_only=True) if inst else {}
        except Exception:
            continue
        for tag, node in (got.get("company") or {}).items():
            dest = facts.setdefault("facts", {}).setdefault("company", {}).setdefault(tag, {"units": {}, "label": tag})
            for unit, ents in node["units"].items():
                dest["units"].setdefault(unit, []).extend(ents)
        n += 1
    return n
