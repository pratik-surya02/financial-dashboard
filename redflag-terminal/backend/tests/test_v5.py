"""v5 workbook (RedFlag_Industry_Map_final.xlsx + RedFlag_Rulebook.pdf): the 48 new or rewritten formulas.
Each case is worked by hand from the Flag Library row and its limits."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import engine  # noqa: E402
from tests.test_rulebook_v4 import FakeC  # noqa: E402

F = {f["id"]: f for f in engine.FLAGS}


def ev(fid, data, years=(2, 3)):
    return engine.evaluate(F[fid], FakeC(data), list(years), {})["years"][3]


def check(fid, data, status, value=None, note=None):
    r = ev(fid, data)
    assert r["status"] == status, (fid, F[fid]["name"], r)
    if value is not None:
        assert abs(r["value"] - value) < 0.01, (fid, r["value"], value)
    if note:
        assert note in (r.get("detail") or "") + " ".join(r.get("notes") or []), (fid, r)
    return r


def main():
    # every flag with a formula has an evaluator
    assert all(engine.SPEC_OF[f["id"]] for f in engine.FLAGS if f["formula"])
    # Interest Income Reliance: 12 ÷ 100 = 12% → Green (≤ 15%); 40% → Red; pre-tax loss → loss-year basis (5.17)
    check("S1.1-12-3", {"intinc": {3: 12}, "pretax": {3: 100}}, "G", 12)
    check("S1.1-12-3", {"intinc": {3: 40}, "pretax": {3: 100}}, "R", 40)
    check("S1.1-12-3", {"intinc": {3: 6}, "pretax": {3: -50}, "rev": {3: 100}}, "R", note="Loss-year basis")
    # Working-Capital Cash Drag: 25 ÷ 100 = 25% → Yellow (≤ 30%)
    check("S1.2-02-3", {"dwcRaw": {3: 25}, "cfo": {3: 100}}, "Y", 25)
    # Operating Cash Flow to Debt: 30 ÷ 200 = 15% → Yellow (≥ 12%); no debt → Green 'Nothing to cover'
    check("S5.3-09-1", {"cfo": {3: 30}, "ltd": {3: 200}, "stb": {3: 0}}, "Y", 15)
    check("S5.3-09-1", {"cfo": {3: 30}, "ltd": {3: 0}, "stb": {3: 0}}, "G", note="Nothing to cover")
    # Dividend Payout vs Earnings: (60 + 30) ÷ 100 = 90% → Yellow; net loss with a payout → Red (column R)
    check("S5.4-08-3", {"divCommon": {3: 60}, "buyb": {3: 30}, "ni": {3: 100}}, "Y", 90)
    check("S5.4-08-3", {"divCommon": {3: 10}, "buyb": {3: 0}, "ni": {3: -5}, "rev": {3: 100}}, "R")
    check("S5.4-08-3", {"divCommon": {3: 0}, "buyb": {3: 0}, "ni": {3: -5}, "rev": {3: 100}}, "G")
    # Dividend Payout vs Computed FFO: FFO = 50 + 40 + 0 − 10 = 80; 72 ÷ 80 = 90% → Yellow (≤ 95%)
    check("S7.1-02-2", {"divCommon": {3: 72}, "ni": {3: 50}, "da": {3: 40}, "reImpair": {3: 0}, "reGains": {3: 10}}, "Y", 90)
    check("S7.1-02-2", {"divCommon": {3: 5}, "ni": {3: -50}, "da": {3: 10}}, "R")
    # Interest Cost Growth vs Operating Profit Growth: interest +50%, op. income +10% → +40 pts → Red (> +30)
    d = {"intexp": {2: 10, 3: 15}, "ebit": {2: 100, 3: 110}, "rev": {2: 500, 3: 500}}
    check("S2.1-12-3", d, "R", 40)
    d["rev"] = {2: 5000, 3: 5000}  # interest under 1% of revenue in both years → Green 'Interest cost immaterial'
    check("S2.1-12-3", d, "G", note="Interest cost immaterial")
    # Distributions vs Operating Cash: (80 + 10) ÷ 100 = 90% → Yellow (≤ 100%)
    check("S5.3-08-3", {"divCommon": {3: 80}, "ncDist": {3: 10}, "cfo": {3: 100}}, "Y", 90)
    # O&M Cost Growth vs Revenue Growth: +10% − +3% = +7 pts → Red (> +6)
    check("S5.4-06-3", {"utilOM": {2: 100, 3: 110}, "rev": {2: 1000, 3: 1030}}, "R", 7)
    # Take-Rate Drift: 2.0% → 1.9% = −5% → Yellow (≥ −8%)
    check("S1.6-01-1", {"payRev": {2: 20, 3: 19}, "payVol": {2: 1000, 3: 1000}}, "Y", -5)
    # Hardware Loss Absorption: hardware sold above cost → Green 'No hardware loss'
    check("S1.6-04-3", {"hwRev": {3: 50}, "hwCost": {3: 40}, "gp": {3: 100}}, "G", note="No hardware loss")
    check("S1.6-04-3", {"hwRev": {3: 50}, "hwCost": {3: 80}, "gp": {3: 100}}, "R", 30)
    # Settlement Funds Gap: 99 ÷ 100 = 0.99 → Yellow (≥ 0.98)
    check("S1.6-03-1", {"settleAssets": {3: 99}, "settleObl": {3: 100}}, "Y", 0.99)
    # Merchant and Consumer Lending Exposure: no loans → Green
    check("S1.6-09-3", {"merchLoans": {3: 0}, "eq": {3: 100}}, "G")
    # BDC: realised gains 20 ÷ NII 100 = 20% → Yellow; first-lien share 70% → 60% = −10 pp → Red
    check("S6.6-01-3", {"bdcRealised": {3: 20}, "netInvInc": {3: 100}}, "Y", 20)
    check("S6.6-04-1", {"firstLienFV": {2: 70, 3: 60}, "invFV": {2: 100, 3: 100}}, "R", -10)
    check("S6.6-06-2", {"debtPrin": {3: 120}, "eq": {3: 100}}, "Y", 1.2)
    check("S6.6-05-3", {"nonaccCost": {3: 0}, "nonaccFV": {3: 0}}, "G", note="No non-accruals")
    print("V5 WORKBOOK TESTS PASS")


if __name__ == "__main__":
    main()


def test_feedback_dec18():
    """Supandhu's review (18 Dec): trend rule, D&A main tag, zero instead of Not applicable."""
    from app.inputs import INPUTS
    # 3) main tags first: D&A uses DepreciationDepletionAndAmortization before anything else; depreciation of PP&E uses Depreciation
    assert INPUTS["da"].tags[0] == "DepreciationDepletionAndAmortization", INPUTS["da"].tags
    assert INPUTS["dep"].tags[0] == "Depreciation"
    assert INPUTS["intang"].tags[0] == "IntangibleAssetsNetExcludingGoodwill"
    # 4) trend rule 6.3: Sloan Accruals Ratio, G ≤ +5%, R > +10% (band 5, trigger 0.5 × 5 = 2.5):
    #    0% → 2% → 4% is Green every year but moving toward Red by 4 ≥ 2.5 → Year 3 Yellow "Moving toward Red"
    class C5(FakeC):
        def avg(self, name, y):
            return self._get(name, y)
    d = {"ni": {1: 100, 2: 102, 3: 104}, "cfo": {1: 100, 2: 100, 3: 100}, "ta": {0: 100, 1: 100, 2: 100, 3: 100}}
    res = engine.evaluate(F["S1.1-07-2"], C5(d), [1, 2, 3], {})["years"][3]
    assert res["status"] == "Y" and "Moving toward Red" in res.get("trend", ""), res
    # a small drift (0% → 0.5% → 1%) stays Green: the move is under 0.5 × the Yellow band (rule 6.3 point 3)
    d["ni"] = {1: 100, 2: 100.5, 3: 101}
    assert engine.evaluate(F["S1.1-07-2"], C5(d), [1, 2, 3], {})["years"][3]["status"] == "G"
    # Rule 5.1: the tag the Flag Library row names wins over the Appendix B order, for that flag only
    from tests.test_rules import fact
    from app.inputs import Resolver
    M = 1e6
    us = {t: {"units": {"USD": [fact("2024-01-01", "2024-12-31", v * M, "10-K", "2025-02-10"), fact("2025-01-01", "2025-12-31", v * M, "10-K", "2026-02-10")]}}
          for t, v in (("DepreciationDepletionAndAmortization", 120), ("DepreciationAndAmortization", 100), ("Revenues", 1000), ("NetIncomeLoss", 50), ("Assets", 900))}
    R = Resolver({"facts": {"us-gaap": us}})
    y = R.years[-1]
    assert R.get("da", y).val == 120  # Appendix B / default order
    R.pref = {"da": ["DepreciationAndAmortization"]}
    assert R.get("da", y).val == 100 and R.get("da", y).tag == "DepreciationAndAmortization"
    R.pref = {}
    assert R.get("da", y).val == 120  # the preference does not leak into other flags
    # Rule 5.1 last step: the company's own extension tag, matched by name; a current/non-current/total never swaps
    us2 = {"Assets": {"units": {"USD": [fact(None, "2025-12-31", 9e10, "10-K", "2026-02-10")]}},
           "Revenues": {"units": {"USD": [fact("2025-01-01", "2025-12-31", 6e10, "10-K", "2026-02-10")]}}}
    comp = {n: {"units": {"USD": [{"end": "2025-12-31", "val": v, "form": "10-K", "filed": "2026-02-10"}]}, "label": n}
            for n, v in (("LongTermDebtDueAfterOneYear", 27e9), ("LongTermDebtDueWithinOneYear", 5e9))}
    R2 = Resolver({"facts": {"us-gaap": us2, "company": comp}})
    y2 = R2.years[-1]
    assert R2.get("ltdNon", y2).val == 27000 and R2.get("ltdCur", y2).val == 5000
    assert R2.get("ltd", y2).val == 32000 and R2.get("ltd", y2).derived  # total = parts, not the non-current tag
    named = [f for f in engine.FLAGS if engine.FLAG_TAGS.get(f["id"])]
    assert len(named) > 600, len(named)
    print("FEEDBACK 18 DEC TESTS PASS")


if __name__ == "__main__":
    test_feedback_dec18()
