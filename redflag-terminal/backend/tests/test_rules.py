"""Rulebook tests (How the AI Uses This, Parts B–E) on a small synthetic companyfacts feed.
Run:  python backend/tests/test_rules.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import engine  # noqa: E402
from app.inputs import Resolver  # noqa: E402

M = 1e6
FY = [("2021-01-01", "2021-12-31"), ("2022-01-01", "2022-12-31"), ("2023-01-01", "2023-12-31"), ("2024-01-01", "2024-12-31")]


def fact(start, end, val, form, filed):
    d = {"end": end, "val": val, "form": form, "filed": filed}
    if start:
        d["start"] = start
    return d


def feed():
    us = {}

    def add(tag, entries, unit="USD"):
        us.setdefault(tag, {"units": {}})["units"].setdefault(unit, []).extend(entries)

    # Revenue: FY2021–24 = 400/420/440/460; 9M 2025 = 330 vs 9M 2024 = 300 → TTM to 30 Sep 2025 = 460 + 330 − 300 = 490
    rev = [fact(s, e, v * M, "10-K", e[:4] + "-02-20") for (s, e), v in zip(FY, (400, 420, 440, 460))]
    for yr, ytd in ((2022, 280), (2023, 290), (2024, 300), (2025, 330)):
        rev.append(fact(f"{yr}-01-01", f"{yr}-09-30", ytd * M, "10-Q", f"{yr}-11-05"))
    add("Revenues", rev)
    # Purchase obligations: 10-K only (FY-end balances) → rule B11 should supply them at 30 Sep
    add("UnrecordedUnconditionalPurchaseObligationDueWithinOneYear",
        [fact(None, e, v * M, "10-K", e[:4] + "-02-20") for (_, e), v in zip(FY, (50, 55, 60, 65))])
    # Accounts receivable: quarterly item, but MISSING at 30 Sep 2025 → must NOT take the 10-K value (B11 guard)
    add("AccountsReceivableNetCurrent", [fact(None, e, v * M, "10-K", e[:4] + "-02-20") for (_, e), v in zip(FY, (40, 42, 44, 46))]
        + [fact(None, f"{y}-09-30", 45 * M, "10-Q", f"{y}-11-05") for y in (2023, 2024)]
        + [fact(None, f"{y}-06-30", 43 * M, "10-Q", f"{y}-08-05") for y in (2024, 2025)])
    # Restructuring appeared in FY2022 only → later years count as 0 (rule C7)
    add("RestructuringCharges", [fact(*FY[0], 8 * M, "10-K", "2023-02-20")])
    # Total assets at five quarter-ends for AVG5 / AVG(n): only 4 of 5 for the 2025 window
    ta = [fact(None, e, v * M, "10-Q" if e[5:7] != "12" else "10-K", "x") for e, v in
          (("2024-09-30", 900), ("2024-12-31", 920), ("2025-03-31", 940), ("2025-09-30", 980),
           ("2023-09-30", 850), ("2023-12-31", 860), ("2024-03-31", 870), ("2024-06-30", 880),
           ("2022-09-30", 800), ("2022-12-31", 810), ("2021-12-31", 780))]
    add("Assets", ta)
    # Diluted shares: FY values and 9-month YTD values (rule B10)
    sh = [fact(s, e, v, "10-K", "x") for (s, e), v in zip(FY, (1000, 990, 980, 970))]
    sh += [fact(f"{y}-01-01", f"{y}-09-30", v, "10-Q", "x") for y, v in ((2023, 992), (2024, 982), (2025, 975))]
    sh += [fact(f"{y}-07-01", f"{y}-09-30", v, "10-Q", "x") for y, v in ((2025, 960),)]
    add("WeightedAverageNumberOfDilutedSharesOutstanding", sh, unit="shares")
    return {"facts": {"us-gaap": us}}


def main():
    R = Resolver(feed())
    assert R.latest_end == "2025-09-30", R.latest_end
    y3 = R.years[-1]
    # B4 TTM
    rv = R.get("rev", y3)
    assert abs(rv.val - 490) < 1e-9, rv
    # B11: 10-K-only input is carried, labelled with its fiscal year
    po = R.get("po12", y3)
    assert po and po.val == 65 and po.tenk == "FY2024" and "Includes FY2024 10-K data" in po.method, po
    # B11 guard: a quarterly input is never filled from an older 10-K
    assert R.get("ar", y3) is None, R.get("ar", y3)
    # C7: event item that appeared counts as 0 later
    rs = R.get("restr", y3)
    assert rs is not None and rs.val == 0 and rs.zero, rs
    # B8: four of five quarter-ends → AVG(4)
    av = R.avg5("ta", y3)
    assert av and av[1].startswith("AVG(4)") and abs(av[0] - (900 + 920 + 940 + 980) / 4) < 1e-9, av
    # B10: weighted shares at a quarter-end use the 9-month YTD figure, never a sum
    dil = R.get("dil", y3)
    assert abs(dil.val - 975 / 1e6) < 1e-12 and "Year-to-date" in dil.method, dil
    # C2 / C8: core item missing in one year → Not found (never Not applicable) and a tag-chain alert
    assert R.missing_reason("ar", y3) == "notfound" and ("ar", y3) in R.alerts
    # D3 trend rule on the library's own example (OCF vs NI: Green ≥ 1.00, Red < 0.70, setting 9 = 0.5)
    flag = {"g": "≥ 1.00", "y": "≥ 0.70", "r": "< 0.70"}
    res = {1: {"status": "G", "value": 1.40}, 2: {"status": "G", "value": 1.30}, 3: {"status": "G", "value": 1.20}}
    engine.apply_trend_rule(flag, engine.Spec(kind="calc"), res, [1, 2, 3])
    assert res[3]["status"] == "Y" and "Moving toward Red" in res[3]["trend"], res
    res = {1: {"status": "G", "value": 1.40}, 2: {"status": "G", "value": 1.35}, 3: {"status": "G", "value": 1.30}}
    engine.apply_trend_rule(flag, engine.Spec(kind="calc"), res, [1, 2, 3])
    assert res[3]["status"] == "G", res  # total move 0.10 < 0.15 trigger
    # D1 custom thresholds override the library limits
    f = next(x for x in engine.FLAGS if x["id"] == "S1.1-01-1")
    sp = engine.SPEC_OF[f["id"]]
    assert engine.grade_value({**f, "g": "≥ 2.00", "y": "≥ 1.50"}, sp, 1.2, None, 0, custom=True) == "R"
    # Part E worked example 4 (70/30, 10/5/5 and 6/2/3) → 62.8 Watch; with 25 Grey → Low coverage
    sel = {"kept": [{"sub": "S1.1", "share": .7}, {"sub": "S1.5", "share": .3}], "flags": []}
    results = {}
    for sub, g, yl, r, grey in (("S1.1", 10, 5, 5, 0), ("S1.5", 6, 2, 3, 0)):
        for i, st in enumerate(["G"] * g + ["Y"] * yl + ["R"] * r + ["GREY"] * grey):
            fid = f"{sub}-{i}"
            sel["flags"].append({"id": fid, "sub": sub, "gate": False})
            results[fid] = {"years": {1: {"status": st}}}
    sc = engine.score(sel, results, [1])[1]
    assert round(sc["final"], 1) == 62.8 and sc["label"] == "Watch", sc
    for i in range(25):
        sel["flags"].append({"id": f"g{i}", "sub": "S1.1", "gate": False})
        results[f"g{i}"] = {"years": {1: {"status": "GREY", "reason": "notfound"}}}
    sc = engine.score(sel, results, [1])[1]
    assert sc["label"] == "Low coverage" and round(sc["coverage"], 2) == 0.55, sc
    # every library flag that can be selected has an evaluator
    missing = [x["id"] for x in engine.FLAGS if x["applies"] == "Yes" and engine.SPEC_OF.get(x["id"]) is None]
    assert not missing, missing[:5]
    print("ALL RULE TESTS PASS")


if __name__ == "__main__":
    main()
