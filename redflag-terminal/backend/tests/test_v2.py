"""Offline end-to-end test of the v2 engine using Apple's FY2021–FY2025 10-K figures as a synthetic SEC feed.
Run:  PYTHONPATH=<fastapi stubs or real install> python backend/tests/test_v2.py"""
import json
import os
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

os.environ.setdefault("RF_CACHE_DIR", tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import main, sec  # noqa: E402

ENDS = {2021: ("2020-09-27", "2021-09-25"), 2022: ("2021-09-26", "2022-09-24"), 2023: ("2022-09-25", "2023-09-30"),
        2024: ("2023-10-01", "2024-09-28"), 2025: ("2024-09-29", "2025-09-27")}
# $ millions (shares in thousands→ converted below). Apple 10-K values.
FLOW = {
    "RevenueFromContractWithCustomerExcludingAssessedTax": [365817, 394328, 383285, 391035, 416161],
    "CostOfGoodsAndServicesSold": [212981, 223546, 214137, 210352, 220960],
    "GrossProfit": [152836, 170782, 169148, 180683, 195201],
    "SellingGeneralAndAdministrativeExpense": [21973, 25094, 24932, 26097, 27601],
    "ResearchAndDevelopmentExpense": [21914, 26251, 29915, 31370, 34550],
    "OperatingIncomeLoss": [108949, 119437, 114301, 123216, 133050],
    "NonoperatingIncomeExpense": [258, -334, -565, 269, -321],
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest": [109207, 119103, 113736, 123485, 132729],
    "IncomeTaxExpenseBenefit": [14527, 19300, 16741, 29749, 20719],
    "NetIncomeLoss": [94680, 99803, 96995, 93736, 112010],
    "NetCashProvidedByUsedInOperatingActivities": [104038, 122151, 110543, 118254, 111482],
    "PaymentsToAcquirePropertyPlantAndEquipment": [11085, 10708, 10959, 9447, 12715],
    "DepreciationDepletionAndAmortization": [11284, 11104, 11519, 11445, 11698],
    "ShareBasedCompensation": [7906, 9038, 10833, 11688, 12863],
    "PaymentsForRepurchaseOfCommonStock": [85971, 89402, 77550, 94949, 90711],
    "PaymentsOfDividends": [14467, 14841, 15025, 15234, 15421],
    "IncreaseDecreaseInOperatingCapital": [-4911, -1200, 6577, -3651, 25000],
}
INST = {
    "CashAndCashEquivalentsAtCarryingValue": [34940, 23646, 29965, 29943, 35934],
    "MarketableSecuritiesCurrent": [27699, 24658, 31590, 35228, 18763],
    "AccountsReceivableNetCurrent": [26278, 28184, 29508, 33410, 39777],
    "InventoryNet": [6580, 4946, 6331, 7286, 5718],
    "AssetsCurrent": [134836, 135405, 143566, 152987, 147957],
    "PropertyPlantAndEquipmentNet": [39440, 42117, 43715, 45680, 49834],
    "PropertyPlantAndEquipmentGross": [109723, 114457, 114599, 119128, 125848],
    "Assets": [351002, 352755, 352583, 364980, 359241],
    "LiabilitiesCurrent": [125481, 153982, 145308, 176392, 165631],
    "AccountsPayableCurrent": [54763, 64115, 62611, 68960, 69860],
    "Liabilities": [287912, 302083, 290437, 308030, 285508],
    "LiabilitiesAndStockholdersEquity": [351002, 352755, 352583, 364980, 359241],
    "StockholdersEquity": [63090, 50672, 62146, 56950, 73733],
    "RetainedEarningsAccumulatedDeficit": [5562, -3068, -214, -19154, -14264],
    "LongTermDebtNoncurrent": [109106, 98959, 95281, 85750, 78328],
    "LongTermDebtCurrent": [9613, 11128, 9822, 10912, 12350],
    "CommercialPaper": [6000, 9982, 5985, 9967, 7979],
    "ContractWithCustomerLiabilityCurrent": [7612, 7912, 8061, 8249, 9055],
    "UnrecognizedTaxBenefits": [15477, 16758, 19454, 22038, 23242],
    "OperatingLeaseLiabilityCurrent": [1449, 1534, 1410, 1488, 1579],
}
SHARES = {"WeightedAverageNumberOfDilutedSharesOutstanding": [16864919, 16325819, 15812547, 15408095, 15004697]}
EPS = {"EarningsPerShareDiluted": [5.61, 6.11, 6.13, 6.08, 7.46]}


def build_facts(quarters=True):
    g = {}
    for y_i, y in enumerate(sorted(ENDS)):
        s, e = ENDS[y]
        filed = f"{y}-10-30"
        for c, vals in FLOW.items():
            g.setdefault(c, {"units": {"USD": []}})["units"]["USD"].append({"start": s, "end": e, "val": vals[y_i] * 1e6, "form": "10-K", "filed": filed})
        for c, vals in INST.items():
            g.setdefault(c, {"units": {"USD": []}})["units"]["USD"].append({"end": e, "val": vals[y_i] * 1e6, "form": "10-K", "filed": filed})
        for c, vals in SHARES.items():
            g.setdefault(c, {"units": {"shares": []}})["units"]["shares"].append({"start": s, "end": e, "val": vals[y_i] * 1e3, "form": "10-K", "filed": filed})
        for c, vals in EPS.items():
            g.setdefault(c, {"units": {"USD/shares": []}})["units"]["USD/shares"].append({"start": s, "end": e, "val": vals[y_i], "form": "10-K", "filed": filed})
    if not quarters:
        return {"facts": {"us-gaap": g, "dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [{"end": "2025-10-17", "val": 14776353000}]}}}}}
    # 10-Q first-quarter data (Q1 of FY2021..FY2026) so Year 1–3 are computed on a TTM basis (Step 6)
    Q1 = {2021: ("2020-09-27", "2020-12-26"), 2022: ("2021-09-26", "2021-12-25"), 2023: ("2022-09-25", "2022-12-31"),
          2024: ("2023-10-01", "2023-12-30"), 2025: ("2024-09-29", "2024-12-28"), 2026: ("2025-09-28", "2025-12-27")}
    fy_index = {y: i for i, y in enumerate(sorted(ENDS))}
    for fy, (s, e) in Q1.items():
        i = fy_index.get(fy, len(ENDS) - 1)
        scale = 0.30 * (1.08 if fy == 2026 else 1.0)
        filed = (date.fromisoformat(e) + timedelta(days=35)).isoformat()
        for c, vals in FLOW.items():
            g[c]["units"]["USD"].append({"start": s, "end": e, "val": vals[i] * scale * 1e6, "form": "10-Q", "filed": filed})
        for c, vals in INST.items():
            g[c]["units"]["USD"].append({"end": e, "val": vals[i] * 1.01 * 1e6, "form": "10-Q", "filed": filed})
        for c, vals in SHARES.items():
            g[c]["units"]["shares"].append({"start": s, "end": e, "val": vals[i] * 0.995 * 1e3, "form": "10-Q", "filed": filed})
        for c, vals in EPS.items():
            g[c]["units"]["USD/shares"].append({"start": s, "end": e, "val": vals[i] * scale, "form": "10-Q", "filed": filed})
    return {"facts": {"us-gaap": g, "dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [{"end": "2025-10-17", "val": 14776353000}]}}}}}


def instance_xml():
    rows = [([], 416161), ([("us-gaap:StatementBusinessSegmentsAxis", "aapl:AmericasSegmentMember")], 178353),
            ([("us-gaap:StatementBusinessSegmentsAxis", "aapl:EuropeSegmentMember")], 111032),
            ([("us-gaap:StatementBusinessSegmentsAxis", "aapl:GreaterChinaSegmentMember")], 64377),
            ([("us-gaap:StatementBusinessSegmentsAxis", "aapl:JapanSegmentMember")], 28703),
            ([("us-gaap:StatementBusinessSegmentsAxis", "aapl:RestOfAsiaPacificSegmentMember")], 33696),
            ([("srt:ProductOrServiceAxis", "us-gaap:IPhoneMember")], 209586), ([("srt:ProductOrServiceAxis", "aapl:MacMember")], 33708),
            ([("srt:ProductOrServiceAxis", "aapl:IPadMember")], 28023), ([("srt:ProductOrServiceAxis", "aapl:WearablesHomeandAccessoriesMember")], 35686),
            ([("srt:ProductOrServiceAxis", "us-gaap:ServiceMember")], 109158), ([("srt:ProductOrServiceAxis", "us-gaap:ProductMember")], 307003)]

    def ctx(i, dims):
        seg = "".join(f'<xbrldi:explicitMember dimension="{a}">{m}</xbrldi:explicitMember>' for a, m in dims)
        seg = f"<xbrli:segment>{seg}</xbrli:segment>" if dims else ""
        return (f'<xbrli:context id="c{i}"><xbrli:entity><xbrli:identifier scheme="x">1</xbrli:identifier>{seg}</xbrli:entity>'
                f'<xbrli:period><xbrli:startDate>2024-09-29</xbrli:startDate><xbrli:endDate>2025-09-27</xbrli:endDate></xbrli:period></xbrli:context>')
    x = '<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:xbrldi="http://xbrl.org/2006/xbrldi" xmlns:us-gaap="http://fasb.org/us-gaap/2025">'
    x += "".join(ctx(i, d) for i, (d, _) in enumerate(rows))
    x += "".join(f'<us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax contextRef="c{i}" unitRef="usd" decimals="-6">{v * 1000000}</us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax>'
                 for i, (_, v) in enumerate(rows))
    return (x + "</xbrli:xbrl>").encode()


TENK = b"""<html><body><p>Item 9A. Controls and Procedures</p><p>Based on this evaluation, the Company's Chief Executive Officer and
Chief Financial Officer have concluded that the Company's disclosure controls and procedures were effective. A material weakness
is a deficiency, or combination of deficiencies, in internal control over financial reporting.</p><p>Item 9B. Other Information</p>
<p>Risk: if we fail to maintain controls, this could raise substantial doubt about our ability to continue as a going concern.</p></body></html>"""


def install_stubs():
    sec.ticker_map = lambda: {"AAPL": {"cik": "0000320193", "name": "Apple Inc."}}
    rec = {"form": [], "filingDate": [], "reportDate": [], "accessionNumber": [], "primaryDocument": [], "items": []}
    for y in sorted(ENDS):
        for k, v in (("form", "10-K"), ("filingDate", f"{y}-10-30"), ("reportDate", ENDS[y][1]), ("accessionNumber", f"0000320193-{y % 100}-000001"),
                     ("primaryDocument", f"aapl-{y}.htm"), ("items", "")):
            rec[k].append(v)
    rec["form"].append("8-K"); rec["filingDate"].append("2024-05-02"); rec["reportDate"].append(""); rec["accessionNumber"].append("x")
    rec["primaryDocument"].append("x.htm"); rec["items"].append("2.02,9.01")
    sec.submissions = lambda cik: {"name": "Apple Inc.", "sic": "3571", "sicDescription": "Electronic Computers", "exchanges": ["Nasdaq"], "filings": {"recent": rec}}
    sec.companyfacts = lambda cik: build_facts()
    sec.xbrl_instance = lambda *a: instance_xml()
    real_get = sec._get
    sec._get = lambda url, ttl=0, binary=False: TENK if url.endswith(".htm") else real_get(url, ttl, binary)
    main.yahoo.quote = lambda t, s=None: {"price": 271.5, "previousClose": 270.0, "change": 1.5, "changePct": 0.56, "marketCap": 271.5 * (s or 0), "source": "Yahoo Finance"}


if __name__ == "__main__":
    install_stubs()
    out = main.analyze(main.AnalyzeRequest(ticker="aapl"))
    print("years", out["years"], "disc", out["discontinuedOps"], "axis", out["segmentAxis"])
    print("lines", [(l["name"], l["tag"]) for l in out["revenueLines"]])
    print("kept", [(k["sub"], round(k["share"], 3)) for k in out["selection"]["kept"]], out["selection"]["notes"])
    for c in out["selection"]["categories"]:
        print(f"  {c['num']:>2} {c['name']:<30} {c['fill']:<12} taken={c.get('taken')}")
    print("flags", len(out["flags"]))
    for y, s in out["scores"].items():
        print(y, {k: s[k] for k in ("raw", "final", "label", "coverage", "counts", "capApplied")}, [(p["sub"], p["score"] and round(p["score"], 1), round(p["weight"], 2)) for p in s["subs"]])
    for c in out["checks"]:
        print("check", c["year"], c["check"], "OK" if c["ok"] else "FAIL", c["detail"])
    for f in out["flags"]:
        r = f["results"][out["years"][-1]]
        val = r.get("value")
        print(f"{f['id']:<11} {f['name'][:44]:<44} {r['status']:<5} {'' if val is None else round(val, 2)!s:>9} {r.get('detail', '')[:80]}")
    t = out["table"]["rev"]["values"]
    print("periods", out["periods"])
    print("TTM revenue", {y: (round(v["value"]), v["method"][:40]) for y, v in t.items()})
    # TTM to Dec-2025 = Q1 FY26 + FY25 − Q1 FY25
    assert abs(t[2025]["value"] - (416161 * 0.30 * 1.08 + 416161 - 416161 * 0.30)) < 1, t[2025]
    json.dump(out, open(os.path.join(tempfile.gettempdir(), "aapl_v2.json"), "w"), default=str)
    print("OK — payload written")
