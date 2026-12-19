"""Part H acceptance test, run on the live data.

A second, independent implementation checks every graded flag-year the main engine produced:

1. Input check. Every input taken from an XBRL tag (confidence A) is recomputed from SEC companyfacts by a different
   method: flows as the sum of four DISCRETE quarters (Agent Pack B3: Q = YTD − previous YTD, Q4 = 10-K annual −
   nine-month YTD), balances as the most recently filed value at the exact quarter-end (rule 4.2). The engine builds TTM
   with rule 4.4 (10-K annual + current YTD − prior YTD), so agreement within 1% means the period logic is right.
2. Colour check. The flag's value is regraded against its own row limits with rule 1.9 (Red first, then Green, else
   Yellow) by a separate parser. Flags whose colour also depends on extra conditions ("or …", "while …"), on the trend
   rule (6.3) or on text events are counted as verified only on their inputs.
3. Must-be-zero checks: forbidden outputs (999, NaN, ±inf, a colour with no value), Not applicable without a stated
   case, Grey without a gap code.

What this does NOT do: compare against a person reading the filing. Inputs read from filing text (confidence B, AI
reader) are checked only by the quote-in-filing test; derived inputs are checked through their tagged parts.
"""
import math
import re
from datetime import date

FORMS = ("10-K", "10-Q", "10-K/A", "10-Q/A", "10-KT", "10-QT")


def _d(s):
    return date.fromisoformat(s)


def _facts(cf, tag):
    for ns in ("us-gaap", "ifrs-full"):
        node = (cf.get("facts", {}).get(ns) or {}).get(tag)
        if node:
            for unit in ("USD", "shares", "USD/shares", "pure"):
                if unit in node["units"]:
                    return [e for e in node["units"][unit] if e.get("form") in FORMS]
    return []


def _latest(rows):
    """Rule 4.2: the most recently filed figure for the same period wins."""
    best = {}
    for e in rows:
        k = (e.get("start"), e["end"])
        if k not in best or (e.get("filed") or "") > (best[k].get("filed") or ""):
            best[k] = e
    return best


def balance_at(cf, tag, end):
    best = _latest([e for e in _facts(cf, tag) if "start" not in e])
    for (s, e), row in best.items():
        if abs((_d(e) - _d(end)).days) <= 7:
            return float(row["val"])
    return None


def ttm_by_quarters(cf, tag, end):
    """Sum of the four discrete fiscal quarters ending on `end` (Agent Pack B3)."""
    best = _latest([e for e in _facts(cf, tag) if "start" in e])
    dur = {(s, e): float(r["val"]) for (s, e), r in best.items()}

    def near(a, b, tol=7):
        return abs((_d(a) - _d(b)).days) <= tol

    def length(s, e):
        return (_d(e) - _d(s)).days

    # every period end the company reported, and for each the fiscal-year start of the YTD that ends there
    ends = sorted({e for (s, e) in dur})

    def quarter(e):
        three = [v for (s, ee), v in dur.items() if near(ee, e) and 84 <= length(s, ee) <= 98]
        if three:
            return three[0]
        # YTD ending at e, minus the YTD of the same fiscal year ending one quarter earlier
        ytds = [(s, ee, v) for (s, ee), v in dur.items() if near(ee, e) and 160 <= length(s, ee) <= 380]
        for s, ee, v in sorted(ytds, key=lambda t: length(t[0], t[1])):
            prev = [(pv, pe) for (ps, pe), pv in dur.items() if ps == s and 60 <= (_d(ee) - _d(pe)).days <= 120]
            if prev:
                pv, pe = max(prev, key=lambda t: t[1])
                return v - pv
            if length(s, ee) <= 98:
                return v
        return None

    qs, e = [], end
    for _ in range(4):
        cand = [x for x in ends if near(x, e, 10)]
        if not cand:
            return None
        e = cand[0]
        q = quarter(e)
        if q is None:
            return None
        qs.append(q)
        prev = [x for x in ends if 80 <= (_d(e) - _d(x)).days <= 100]
        if not prev and len(qs) < 4:
            return None
        e = max(prev) if prev else e
    return sum(qs)


# ---- independent rule-1.9 grader -------------------------------------------------------------------------
_C = re.compile(r"(≤|≥|<|>)\s*([+\-−]?\d+(?:\.\d+)?)")


def _cond(t):
    if not t:
        return None
    m = _C.search(str(t).replace(",", ""))
    return (m.group(1), float(m.group(2).replace("−", "-").replace("+", ""))) if m else None


def _hold(v, c):
    op, n = c
    return {"≤": v <= n, "≥": v >= n, "<": v < n, ">": v > n}[op]


def regrade(flag, v):
    g, y, r = _cond(flag.get("g")), _cond(flag.get("y")), _cond(flag.get("r"))
    if r and _hold(v, r):
        return "R"
    if g and _hold(v, g):
        return "G"
    if y and not _hold(v, y):
        return "R"
    return "Y"


def _simple_limits(flag):
    txt = " ".join(str(flag.get(k) or "") for k in ("g", "y", "r"))
    return not re.search(r"\bor\b|\bwhile\b|\band\b|all three|None|No |Not |no ", txt)


FORBIDDEN = {999.0, -999.0, 9999.0}


def check_payload(d, cf, years=None):
    years = years or sorted(d["periods"], key=lambda k: int(k))[-3:]
    flows = {"flow"}
    from .inputs import INPUTS  # noqa: PLC0415
    rows, stats = [], {"flagYears": 0, "graded": 0, "grey": 0, "na": 0, "pending": 0, "correct": 0, "inputsChecked": 0,
                       "inputsAgree": 0, "inputsUnverifiable": 0, "colourChecked": 0, "colourAgree": 0,
                       "forbidden": 0, "naNoCase": 0, "greyNoCode": 0, "tagOrderChecked": 0, "tagOrderAgree": 0}
    seen_inputs = {}
    for f in d["flags"]:
        for y in years:
            r = f["results"].get(y) or f["results"].get(str(y))
            if not r:
                continue
            stats["flagYears"] += 1
            st = r.get("status")
            if st == "PENDING":
                stats["pending"] += 1
                continue
            if st == "NA":
                stats["na"] += 1
                ok = bool(r.get("detail"))
                stats["naNoCase"] += not ok
                stats["correct"] += ok
                continue
            if st == "GREY":
                stats["grey"] += 1
                ok = bool(r.get("gap") or r.get("reason"))
                stats["greyNoCode"] += not ok
                stats["correct"] += ok
                continue
            stats["graded"] += 1
            v = r.get("value")
            fail = []
            if isinstance(v, (int, float)) and (v in FORBIDDEN or (isinstance(v, float) and (math.isnan(v) or math.isinf(v)))):
                stats["forbidden"] += 1
                fail.append(f"forbidden output {v}")
            if v is None and f.get("kind") == "calc" and not r.get("notes"):
                stats["forbidden"] += 1
                fail.append("colour with no value")
            # 1. inputs
            for fig in r.get("figures") or []:
                key, tag, end, val = fig.get("key"), fig.get("tag") or "", fig.get("end"), fig.get("value")
                if not key or key not in INPUTS or val is None or not end:
                    continue
                if fig.get("derived") or tag in ("Filing text", "") or fig.get("stale") or fig.get("zero") or not re.match(r"^[A-Z][A-Za-z0-9]+$", tag):
                    stats["inputsUnverifiable"] += 1
                    continue
                if "(average)" in (fig.get("input") or "") or "(latest quarter)" in (fig.get("input") or ""):
                    stats["inputsUnverifiable"] += 1
                    continue
                ck = (key, tag, end)
                if ck not in seen_inputs:
                    if INPUTS[key].kind in flows and "share" not in (INPUTS[key].unit or "").lower():
                        indep = ttm_by_quarters(cf, tag, end)
                    else:
                        indep = balance_at(cf, tag, end)
                    scale = 1e6 if (INPUTS[key].unit or "USD") in ("USD", "shares") else 1.0  # payload figures are in millions
                    seen_inputs[ck] = indep / scale if indep is not None else None
                indep = seen_inputs[ck]
                if indep is None:
                    stats["inputsUnverifiable"] += 1
                    continue
                # Choice of number (not just the maths): the tag used must be the FIRST tag in the input's order
                # (Appendix B main tag first) that has a value for this period.
                from .engine import FLAG_TAGS  # noqa: PLC0415
                first = FLAG_TAGS.get(f["id"], {}).get(key, [])
                order = first + [t for t in INPUTS[key].tags if t not in first]  # rule 5.1: the row's own tag first
                from .inputs import CONTINUING  # noqa: PLC0415
                if key in CONTINUING and tag in CONTINUING[key][0]:
                    order = CONTINUING[key][0]  # rule 5.x (C5): continuing-operations basis for all years — its own tag order
                if tag in order:
                    stats["tagOrderChecked"] += 1
                    earlier = []
                    for t in order[:order.index(tag)]:
                        alt = ttm_by_quarters(cf, t, end) if INPUTS[key].kind in flows else balance_at(cf, t, end)
                        if alt is not None:
                            earlier.append(t)
                    if earlier:
                        fail.append(f"{fig.get('input')} {end}: used {tag} although the earlier tag {earlier[0]} has a value")
                    else:
                        stats["tagOrderAgree"] += 1
                stats["inputsChecked"] += 1
                agree = abs(indep - val) <= max(0.01 * abs(indep), 0.5)
                stats["inputsAgree"] += agree
                if not agree:
                    fail.append(f"{fig.get('input')} {end}: engine {val:,.0f} vs independent {indep:,.0f}")
            # 2. colour
            if isinstance(v, (int, float)) and f.get("kind") == "calc" and _simple_limits(f) and not r.get("trend") \
                    and "Moving toward Red" not in (r.get("detail") or "") and not r.get("notes") and not f.get("custom"):
                stats["colourChecked"] += 1
                exp = regrade(f, v)
                if exp == st:
                    stats["colourAgree"] += 1
                else:
                    fail.append(f"colour {st} vs regrade {exp} for value {v:.4g}")
            if not fail:
                stats["correct"] += 1
            else:
                rows.append({"flag": f["id"], "name": f["name"], "year": y, "status": st, "issues": fail})
    decided = stats["flagYears"] - stats["pending"]
    stats["accuracy"] = round(stats["correct"] / decided * 100, 1) if decided else None
    stats["coverage"] = round(stats["graded"] / (stats["graded"] + stats["grey"]) * 100, 1) if stats["graded"] + stats["grey"] else None
    return {"ticker": d["ticker"], "years": years, "stats": stats, "failures": rows[:40]}
