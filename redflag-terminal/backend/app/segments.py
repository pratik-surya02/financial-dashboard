"""Mapper: read the 10-K XBRL instance, find the revenue table to map (ASC 280 segments, or the
product/service disaggregation when segments are purely geographic), and tag each line with one
of the 24 fixed sub-industry IDs. Optional LLM tagger (forced choice, temperature 0) when
ANTHROPIC_API_KEY is set; otherwise the deterministic keyword tagger in taxonomy.py."""
import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date

from .taxonomy import SUB_NAMES, humanize, llm_prompt, tag_line

REV_CONCEPTS = {"Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
                "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet"}
OP_CONCEPTS = {"OperatingIncomeLoss", "SegmentReportingInformationOperatingIncomeLoss"}
# Extra facts read from the same 10-K instance (not in companyfacts, which has no dimensions)
CONC_CONCEPTS = {"ConcentrationRiskPercentage1"}
FV_CONCEPTS = {"AssetsFairValueDisclosure", "AssetsFairValueDisclosureRecurring", "FairValueAssetsMeasuredOnRecurringBasisAssets",
               "InvestmentsFairValueDisclosure", "AvailableForSaleSecuritiesDebtSecurities", "DebtSecuritiesAvailableForSaleExcludingAccruedInterest",
               "EquitySecuritiesFvNi", "MarketableSecurities", "FairValueAssetsMeasuredOnRecurringBasis"}
EXTRA_CONCEPTS = CONC_CONCEPTS | FV_CONCEPTS
SEG_AXIS = "StatementBusinessSegmentsAxis"
PROD_AXIS = "ProductOrServiceAxis"
OK_SECOND_DIM = {"ConsolidationItemsAxis": {"OperatingSegmentsMember"}}
GEO = re.compile(r"americas|europe|china|japan|asia|pacific|international|north america|latin|emea|apac|"
                 r"domestic|foreign|united states|u\.s\.|canada|mexico|india|rest of|region|greater", re.I)


def _local(tag):
    return tag.split("}")[-1]


def parse_instance(xml_bytes: bytes):
    root = ET.fromstring(xml_bytes)
    ctx = {}
    for c in root.iter():
        if _local(c.tag) != "context":
            continue
        dims, start, end = [], None, None
        for el in c.iter():
            t = _local(el.tag)
            if t == "explicitMember":
                dims.append((el.get("dimension").split(":")[-1], el.text.strip()))
            elif t == "startDate":
                start = el.text.strip()
            elif t in ("endDate", "instant"):
                end = el.text.strip()
        ctx[c.get("id")] = (start, end, tuple(dims))
    facts = []
    for el in root:
        name = _local(el.tag)
        if name in REV_CONCEPTS or name in OP_CONCEPTS or name in EXTRA_CONCEPTS:
            try:
                val = float(el.text)
            except (TypeError, ValueError):
                continue
            c = ctx.get(el.get("contextRef"))
            if c:
                facts.append((name, val, *c))
    return facts


def _primary_dim(dims):
    """Return (axis, member) when the context is a single business/product dimension (optionally with operating-segments consolidation)."""
    main = [d for d in dims if d[0] not in OK_SECOND_DIM]
    extra = [d for d in dims if d[0] in OK_SECOND_DIM]
    if len(main) != 1 or any(m.split(":")[-1] not in OK_SECOND_DIM[a] for a, m in extra):
        return None
    return main[0]


def _complete_subset(rows, total, tol=0.005):
    """Members often mix levels (Product + Service + iPhone + Mac ...). Keep the largest set of members
    that adds up to reported total revenue (the 100% completeness check), so nothing is double-counted."""
    items = sorted(rows.items(), key=lambda kv: -kv[1]["rev"])[:16]
    best = None
    n = len(items)
    for mask in range(1, 1 << n):
        s = 0.0
        cnt = 0
        for i in range(n):
            if mask >> i & 1:
                s += items[i][1]["rev"]
                cnt += 1
        if abs(s - total) / total <= tol and (best is None or cnt > best[0]):
            best = (cnt, mask)
    if not best:
        return rows
    return {items[i][0]: items[i][1] for i in range(n) if best[1] >> i & 1}


def revenue_table(facts, fy_end: str):
    end = date.fromisoformat(fy_end)

    def annual(s, e):
        return s and e and abs((date.fromisoformat(e) - end).days) <= 10 and 340 <= (date.fromisoformat(e) - date.fromisoformat(s)).days <= 380

    total = None
    by_axis = {}
    for name, val, s, e, dims in facts:
        if not annual(s, e):
            continue
        if not dims and name in REV_CONCEPTS:
            total = max(total or 0, val)
            continue
        pd = _primary_dim(dims)
        if not pd:
            continue
        axis, member = pd
        if axis not in (SEG_AXIS, PROD_AXIS):
            continue
        rec = by_axis.setdefault(axis, {}).setdefault(member, {"rev": None, "op": None})
        if name in REV_CONCEPTS:
            rec["rev"] = max(rec["rev"] or 0, val)
        elif name in OP_CONCEPTS:
            rec["op"] = val
    note = None
    choice = None
    for axis in (SEG_AXIS, PROD_AXIS):
        rows = {m: r for m, r in by_axis.get(axis, {}).items() if r["rev"]}
        if total:
            rows = _complete_subset(rows, total)
        if len(rows) < 2:
            continue
        s = sum(r["rev"] for r in rows.values())
        covers = total and abs(s - total) / total < 0.02
        all_geo = all(GEO.search(humanize(m)) for m in rows)
        if axis == SEG_AXIS and all_geo:
            note = "ASC 280 segments are purely geographic, so the Mapper uses the product/service revenue table instead."
            continue
        if covers or (total is None):
            choice = (axis, rows)
            break
    if not choice:
        return {"axis": None, "lines": [], "reportedTotal": total, "note": note or "No complete segment or product table found in XBRL; profile treated as pure-play on the SIC anchor."}
    axis, rows = choice
    # earlier fiscal-year columns of the same table (Part E rule 3 and data check C11 use each year's own split)
    hist = {}
    for name, val, s_, e_, dims in facts:
        if name not in REV_CONCEPTS or not s_ or not e_ or not 340 <= (date.fromisoformat(e_) - date.fromisoformat(s_)).days <= 380:
            continue
        pd = _primary_dim(dims)
        if pd and pd[0] == axis and pd[1] in rows:
            h = hist.setdefault(pd[1], {})
            h[e_] = max(h.get(e_, 0), val / 1e6)
    lines = [{"member": m, "name": humanize(m), "rev": r["rev"] / 1e6, "op": (r["op"] / 1e6) if r["op"] is not None and axis == SEG_AXIS else None,
              "hist": hist.get(m, {})}
             for m, r in sorted(rows.items(), key=lambda kv: -kv[1]["rev"])]
    return {"axis": "ASC 280 business segments" if axis == SEG_AXIS else "Disaggregated revenue (product / service)",
            "lines": lines, "reportedTotal": total / 1e6 if total else sum(l["rev"] for l in lines), "note": note}


def tag_lines(lines, anchor, company_name=""):
    """Forced selection from the 45 fixed IDs. Claude (temperature 0) when ANTHROPIC_API_KEY is set, else keyword rules."""
    tags = None
    key = os.environ.get("ANTHROPIC_API_KEY")
    if key and lines:
        try:
            tags = _llm_tags(lines, anchor, company_name, key)
        except Exception:
            tags = None
    # Context for meaning-based tagging (rule 3.1 step 4): a company with an 'affiliate fees' line sells cable/streaming
    # channels, so its subscription, advertising, licensing and content lines are media revenue (Communication & Media).
    if any(re.search(r"affiliate fee", l["name"], re.I) for l in lines) and not str(anchor or "").startswith("S8."):
        anchor_media = "S8.4"
    else:
        anchor_media = None
    for i, l in enumerate(lines):
        if anchor_media and re.search(r"subscription|affiliate|advertising|licens|content|theatrical", l["name"], re.I):
            l["tag"], l["tagger"] = tag_line(l["name"], anchor_media), "rules"
            continue
        if tags is not None and (tags[i] in SUB_NAMES or tags[i] is None):
            l["tag"], l["tagger"] = tags[i], "llm"
        else:
            l["tag"], l["tagger"] = tag_line(l["name"], anchor), "rules"
    return lines


def _llm_tags(lines, anchor, company, key):
    body = json.dumps({"model": os.environ.get("RF_MAPPER_MODEL", "claude-haiku-5-5"), "max_tokens": 400, "temperature": 0,
                       "messages": [{"role": "user", "content": llm_prompt(lines, anchor, company)}]}).encode()
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, headers={
        "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        text = json.loads(r.read())["content"][0]["text"]
    tags = json.loads(text[text.find("{"): text.rfind("}") + 1])["tags"]
    return tags if len(tags) == len(lines) else None


def extras(facts):
    """Level 3 assets and major-customer concentration from the 10-K instance, keyed by period end.
    Returns {"level3": {end: USD}, "majorCustPct": {end: fraction}, "fvEnds": [...], "ready": True}."""
    level3, fv_ends, conc, cust_rev, totals = {}, set(), {}, {}, {}
    product = {}  # end → {member: revenue} on the product / service axis (largest product line share)
    for name, val, s_, e_, dims in facts:
        axes = dict(dims)
        if name in FV_CONCEPTS and not s_:
            lvl = axes.get("FairValueByFairValueHierarchyLevelAxis", "")
            other = [a for a in axes if a not in ("FairValueByFairValueHierarchyLevelAxis", "FairValueByMeasurementFrequencyAxis")]
            if other:
                continue
            if lvl:
                fv_ends.add(e_)
            if lvl.endswith("FairValueInputsLevel3Member"):
                level3[e_] = max(level3.get(e_, 0.0), val)
        annual = s_ and e_ and 340 <= (date.fromisoformat(e_) - date.fromisoformat(s_)).days <= 380
        if not annual:
            continue
        if name in REV_CONCEPTS and not dims:
            totals[e_] = max(totals.get(e_, 0.0), val)
        cust = any(a.endswith("MajorCustomersAxis") or (a == "ConcentrationRiskByTypeAxis" and "Customer" in m) for a, m in dims)
        bench = axes.get("ConcentrationRiskByBenchmarkAxis", "")
        if name in CONC_CONCEPTS and cust and re.search(r"Revenue|Sales", bench):
            conc[e_] = max(conc.get(e_, 0.0), val if val <= 1 else val / 100)
        elif name in REV_CONCEPTS and any(a.endswith("MajorCustomersAxis") for a, _ in dims) and len(dims) == 1:
            cust_rev[e_] = max(cust_rev.get(e_, 0.0), val)
        elif name in REV_CONCEPTS and len(dims) == 1 and dims[0][0].endswith("ProductOrServiceAxis"):
            m_ = dims[0][1]
            product.setdefault(e_, {})[m_] = max(product.get(e_, {}).get(m_, 0.0), val)
    for e_, v in cust_rev.items():
        if totals.get(e_):
            conc[e_] = max(conc.get(e_, 0.0), v / totals[e_])
    for e_ in fv_ends:
        level3.setdefault(e_, 0.0)  # a fair-value hierarchy table with no Level 3 column means none held
    rev_ends = sorted(totals)
    for e_ in rev_ends:
        conc.setdefault(e_, 0.0)  # ASC 280 requires disclosure of any customer ≥ 10% of revenue: none disclosed → none
    largest = {}
    for e_, members in product.items():
        if totals.get(e_) and len(members) >= 2:
            largest[e_] = max(members.values()) / totals[e_]
    return {"level3": level3, "majorCustPct": conc, "largestLinePct": largest, "ready": True}
