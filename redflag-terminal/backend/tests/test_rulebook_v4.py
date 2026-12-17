"""Rulebook v4 (rf_website.xlsx): rules R9, R11, C7, C8, C13, C14, C17, C18, C19, C21 and the 15 rewritten formulas."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import engine, formulas as Fm  # noqa: E402
from app.inputs import Missing, Resolver  # noqa: E402
from tests.test_rules import feed, fact, M  # noqa: E402

F = {f["id"]: f for f in engine.FLAGS}
# These tests were written against the v4 workbook's flag IDs. The v5 workbook moved some flags to other IDs, so each
# v4 ID is resolved to a v5 flag with the same formula text (same calculation, rule 1.11) and, where limits matter, the
# v4 flag's own name.
_V4 = json.loads((Path(__file__).with_name("v4_ids.json")).read_text())


def _flag(fid):
    old = _V4.get(fid)
    if not old:
        return F[fid]
    if F.get(fid) and F[fid]["formula"] == old["formula"]:
        return F[fid]
    same = [f for f in engine.FLAGS if f["formula"] == old["formula"]]
    return next((f for f in same if f["name"] == old["name"]), same[0] if same else F[fid])


class FakeC(engine.Calc):
    """A Calc over fixed numbers: {name: {year: value}}; absent = Missing(notfound), 'NA' = Missing(na)."""
    def __init__(self, data):
        self.data, self.used, self.r = data, {}, type("R", (), {"end_of": {1: "", 2: "", 3: ""}, "get": lambda s, n, y: None})()

    def _get(self, name, y):
        v = self.data.get(name, {}).get(y)
        if v == "NA":
            raise Missing(name, y, "na")
        if v is None:
            raise Missing(name, y, "notfound")
        return v


def ev(fid, data, years=(2, 3)):
    f = _flag(fid)
    return engine.evaluate(f, FakeC(data), list(years), {})["years"]


def main():
    # R&D Shift into Capital Spending: R&D/rev 10% → 7% (−3 pp), capex/rev 5% → 8% (+3 pp) → Red
    d = {"rnd": {2: 10, 3: 7}, "rev": {2: 100, 3: 100}, "capex": {2: 5, 3: 8}}
    r = ev("S1.1-04-1", d)[3]
    assert r["status"] == "R" and round(r["value"], 2) == -3.0, r
    d["capex"] = {2: 5, 3: 5}
    assert ev("S1.1-04-1", d)[3]["status"] == "G"  # capital spending did not rise
    # Margin Up While Inventory Builds: days 36.5 → 60.8 (+24) with GM 40% → 42% → Red; GM falling → Green
    d = {"inv": {2: 6, 3: 10}, "cogs": {2: 60, 3: 60}, "gp": {2: 40, 3: 42}, "rev": {2: 100, 3: 100}}
    assert ev("S1.2-03-2", d)[3]["status"] == "R"
    d["gp"] = {2: 40, 3: 39}
    assert ev("S1.2-03-2", d)[3]["status"] == "G"
    # Receivable Growth vs Revenue Growth: AR +30%, revenue +5% → +25 pts → Red (limit > +15)
    d = {"ar": {2: 10, 3: 13}, "rev": {2: 100, 3: 105}, "ta": {2: 200, 3: 210}}
    r = ev("S1.2-01-3", d)[3]
    assert r["status"] == "R" and round(r["value"]) == 25, r
    # Operating cash cover of current liabilities; C18 nothing to cover
    assert ev("S1.2-11-1", {"cfo": {3: 30}, "cl": {3: 100}})[3]["status"] == "Y"  # 0.30x: Yellow (≥ 0.25)
    r = ev("S1.2-11-1", {"cfo": {3: 30}, "cl": {3: 0}})[3]
    assert r["status"] == "G" and "Nothing to cover" in r["detail"], r
    # Interest coverage with zero interest → Nothing to cover (C18)
    assert ev("S1.2-09-2", {"ebit": {3: 50}, "intexp": {3: 0}})[3]["status"] == "G"
    # Accrued Liabilities Release: ratio 10% → 8% (−20%) while operating margin +2 pp → Red
    d = {"accrued": {2: 10, 3: 8}, "costs": {2: 100, 3: 100}, "ebit": {2: 10, 3: 12}, "rev": {2: 100, 3: 100}}
    assert ev("S2.3-03-2", d)[3]["status"] == "R"
    # Debt to operating cash flow: no debt → Green; debt with negative OCF → Red
    assert ev("S3.4-12-1", {"ltd": {3: 0}, "stb": {3: 0}, "ltdCur": {3: 0}, "cfo": {3: -5}})[3]["status"] == "G"
    assert ev("S3.4-12-1", {"ltd": {3: 50}, "stb": {3: 0}, "ltdCur": {3: 0}, "cfo": {3: -5}})[3]["status"] == "R"
    # Balance-sheet leverage: negative equity → Red; Other assets share 12% → Red
    assert ev("S6.4-03-3", {"ta": {3: 100}, "eq": {3: -5}})[3]["status"] == "R"
    pass  # v5 removed Other Assets Share (S6.3-04-1 is now Tangible Equity Ratio)
    # assert ev("S6.3-04-1", {"otherAssets": {3: 12}, "ta": {3: 100}})[3]["status"] == "R"
    # C19 negative equity: reinsurance recoverable ÷ total assets, labelled
    r = ev("S6.5-11-1", {"reinsRec": {3: 30}, "eq": {3: -10}, "ta": {3: 100}})[3]
    assert r["value"] == 30 and r["status"] == "G", r
    # C17 loss year: valuation-allowance release ÷ pre-tax income with a pre-tax loss → graded on revenue
    r = ev("S1.1-10-1", {"vaChg": {3: -6}, "pretax": {3: -20}, "rev": {3: 100}})[3]
    assert r["status"] == "R" and "Loss-year basis" in r["detail"], r
    # C8: base never reported → Not applicable, excluded from coverage
    r = ev("S1.1-01-2", {"rpo": {2: "NA", 3: "NA"}, "rev": {2: 100, 3: 100}})[3]  # backlog base never reported
    assert r["status"] == "NA", r
    sel = {"kept": [{"sub": "S1.1", "share": 1}], "flags": [{"id": "a", "sub": "S1.1", "gate": False}, {"id": "b", "sub": "S1.1", "gate": False}]}
    sc = engine.score(sel, {"a": {"years": {3: {"status": "G"}}}, "b": {"years": {3: {"status": "NA"}}}}, [3])[3]
    assert sc["coverage"] == 1.0 and sc["selected"] == 1 and sc["counts"]["NA"] == 1, sc
    # R9 + R11: a custom grader uses the row's own limits (payout ≤ 50/70 instead of the 80/100 coded once)
    f = F["S1.2-09-3"] if "S1.2-09-3" in F and engine.SPEC_OF["S1.2-09-3"].grade else next(
        x for x in engine.FLAGS if engine.SPEC_OF.get(x["id"]) is not None and engine.SPEC_OF[x["id"]].grade is Fm.g_payout)
    custom = {**f, "g": "≤ 50%", "y": "≤ 70%", "r": "> 70%"}
    C = FakeC({"cfo": {3: 100}, "capex": {3: 10}, "div": {3: 54}, "buyb": {3: 0}})
    assert engine.grade_value(custom, engine.SPEC_OF[f["id"]], 60.0, C, 3, custom=True) == "Y"
    assert engine.grade_value(f, engine.SPEC_OF[f["id"]], 60.0, C, 3) == "G"
    # C21: Beneish is Not applicable for Financials
    ben = next((x for x in engine.FLAGS if "Beneish" in (x["name"] or "") and x["industry"] in engine.NO_MIX and x["applies"] == "Yes"), None)
    if ben:
        assert engine.evaluate(ben, FakeC({}), [3], {})["years"][3]["status"] == "NA"
    fake_fin = {**next(x for x in engine.FLAGS if "Beneish" in (x["name"] or "")), "industry": "Financials"}
    assert engine.evaluate(fake_fin, FakeC({}), [3], {})["years"][3]["status"] == "NA"

    # Resolver-level rules on the synthetic feed
    R = Resolver(feed())
    y3 = R.years[-1]
    # C7: an event item never reported in five years counts as 0, labelled
    g = R.get("gwImpair", y3)
    assert g is not None and g.val == 0 and "None reported (5 years)" in g.method, g
    # C14: no debt and no interest line → interest 0
    i = R.get("intexp", y3)
    assert i is not None and i.val == 0 and "C14" in i.method, i
    # C13: no cost-of-revenue line → derived cost base from total costs − D&A − SG&A − R&D
    feedc = feed()
    us = feedc["facts"]["us-gaap"]
    for tag, v in (("CostsAndExpenses", (300, 310, 320, 330, 240, 250)), ("SellingGeneralAndAdministrativeExpense", (50, 52, 54, 56, 40, 42)),
                   ("DepreciationDepletionAndAmortization", (20, 21, 22, 23, 16, 17))):
        ents = [fact(s, e, x * M, "10-K", "x") for (s, e), x in zip([("2021-01-01", "2021-12-31"), ("2022-01-01", "2022-12-31"), ("2023-01-01", "2023-12-31"), ("2024-01-01", "2024-12-31")], v[:4])]
        ents += [fact("2024-01-01", "2024-09-30", v[4] * M, "10-Q", "x"), fact("2025-01-01", "2025-09-30", v[5] * M, "10-Q", "x")]
        us[tag] = {"units": {"USD": ents}}
    Rc = Resolver(feedc)
    c = Rc.get("cogs", Rc.years[-1])
    assert c is not None and c.derived and "rule C13" in c.method and abs(c.val - ((330 + 250 - 240) - (23 + 17 - 16) - (56 + 42 - 40))) < 1e-6, c
    print("RULEBOOK v4 TESTS PASS")


if __name__ == "__main__":
    main()
