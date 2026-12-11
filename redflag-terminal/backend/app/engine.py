"""Selection (steps 1–5), flag evaluation and the per-year health score, exactly as the Industry Map describes."""
import json
import re
from pathlib import Path

from .formulas import S as SPECS, Spec
from .inputs import INPUTS, Missing, Resolver

LIB = json.loads((Path(__file__).resolve().parent / "data" / "library.json").read_text())
FLAGS = LIB["flags"]
SUBS = {s["id"]: s for s in LIB["subIndustries"]}
SET = LIB["settings"]
NO_MIX = {"Financials", "Real Estate"}

# Map every flag to the evaluator of the first flag that uses the same formula text.
_rep = {}
for f in FLAGS:
    if f["formula"]:
        _rep.setdefault(f["formula"], f["id"])
SPEC_OF = {f["id"]: SPECS.get(_rep.get(f["formula"], "")) for f in FLAGS}

GREY_TEXT = {
    "na": "Not applicable — item not in the last five years of filings",
    "notfound": "Not found in filing data",
    "check": "Data check failed",
    "small": "Starting amount too small",
    "text": "Needs filing text — not automated yet",
    "nm": "Not meaningful (zero or negative base)",
    "history": "Not enough history in the filings",
    "noeval": "No evaluator for this formula",
}


# ======================================================================================= calculator ====
class Calc:
    def __init__(self, resolver: Resolver):
        self.r = resolver
        self.used = {}  # (name, year) -> Value

    def _get(self, name, y):
        if self.r.check_failed(name, y):
            raise Missing(name, y, "check")
        val = self.r.get(name, y)
        if val is None:
            if y not in self.r.end_of:
                raise Missing(name, y, "history")
            raise Missing(name, y, self.r.missing_reason(name))
        self.used[(name, y)] = val
        return val.val

    def v(self, name, y):
        return self._get(name, y)

    def o(self, name, y):
        """Optional component inside a total (e.g. dividends next to buybacks): 0 when absent."""
        try:
            return self._get(name, y)
        except Missing as m:
            if m.reason == "check":
                raise
            return 0.0

    def need_any(self, y, *names):
        errs = []
        for n in names:
            try:
                self._get(n, y)
                return True
            except Missing as m:
                errs.append(m)
        raise errs[0]

    def avg(self, name, y):
        """AVG5 = average of five quarter-end balances; opening/closing average when a quarter-end is missing."""
        if self.r.check_failed(name, y):
            raise Missing(name, y, "check")
        r = self.r.avg5(name, y)
        if r:
            from .inputs import Value
            self.used[(name, y, "avg")] = Value(r[0], "AVG5", False, [], "10-Q / 10-K", "", self.r.end_of.get(y, ""), r[1])
            return r[0]
        return (self.v(name, y) + self.v(name, y - 1)) / 2

    def q(self, name, y):
        """Revenues (or any flow) of the latest fiscal quarter ending at the period end."""
        r = self.r.quarter(name, y)
        if r is None:
            raise Missing(name, y, "notfound" if self.r.get(name, y) is not None else self.r.missing_reason(name))
        from .inputs import Value
        self.used[(name, y, "q")] = Value(r[0], "Quarter", False, [], r[1].get("form", ""), r[1].get("filed", ""), r[1]["end"], "Latest fiscal quarter")
        return r[0]

    def pc(self, name, y, check=False):
        a, b = self.v(name, y), self.v(name, y - 1)
        if b == 0:
            raise Missing(name, y, "nm")
        return (a / b - 1) * 100

    def pc_sum(self, names, y):
        a = sum(self.o(n, y) for n in names)
        b = sum(self.o(n, y - 1) for n in names)
        if b == 0:
            raise Missing(names[0], y, "nm" if a else "notfound")
        return (a / b - 1) * 100

    def debt(self, y):
        try:
            ltd = self._get("ltd", y)
        except Missing as m:
            if m.reason not in ("na",):
                raise
            ltd = 0.0
        return ltd + self.o("stb", y)

    def noa(self, y):
        return (self.v("ta", y) - self.v("cash", y) - self.o("sti", y)) - (self.v("tl", y) - self.debt(y))

    def tce(self, y):
        return self.v("eq", y) - self.o("pref", y) - self.o("goodwill", y) - self.o("intang", y)

    def ebitdare(self, y):
        return self.v("ni", y) + self.v("intexp", y) + self.v("tax", y) + self.v("da", y) + self.o("reImpair", y) - self.o("reGains", y)

    def noncash_loss(self, y):
        ni, cfo = self.v("ni", y), self.v("cfo", y)
        if ni >= 0:
            raise Missing("ni", y, "nm")
        loss, used = -ni, -cfo
        return (loss - used) / loss * 100

    def beneish(self, y):
        t, p = y, y - 1
        v = self.v
        dsri = (v("ar", t) / v("rev", t)) / (v("ar", p) / v("rev", p))
        gmi = (v("gp", p) / v("rev", p)) / (v("gp", t) / v("rev", t))
        aqi = (1 - (v("ca", t) + v("ppe", t)) / v("ta", t)) / (1 - (v("ca", p) + v("ppe", p)) / v("ta", p))
        sgi = v("rev", t) / v("rev", p)
        depi = (v("da", p) / (v("da", p) + v("ppe", p))) / (v("da", t) / (v("da", t) + v("ppe", t)))
        sgai = (v("sga", t) / v("rev", t)) / (v("sga", p) / v("rev", p))
        tata = (v("ni", t) - v("cfo", t)) / v("ta", t)
        lvgi = ((v("cl", t) + self.o("ltdNon", t)) / v("ta", t)) / ((v("cl", p) + self.o("ltdNon", p)) / v("ta", p))
        return -4.84 + 0.920 * dsri + 0.528 * gmi + 0.404 * aqi + 0.892 * sgi + 0.115 * depi - 0.172 * sgai + 4.679 * tata - 0.327 * lvgi

    def altman(self, y):
        v = self.v
        ta = v("ta", y)
        return 6.56 * (v("ca", y) - v("cl", y)) / ta + 3.26 * v("re", y) / ta + 6.72 * v("ebit", y) / ta + 1.05 * v("eq", y) / v("tl", y)

    # small-base rule (rule 9)
    def small_base(self, names, y):
        for n in names:
            spec = INPUTS[n]
            start = self.v(n, y - 1)
            ref_name = "ta" if spec.scope == "BS" else "rev"
            try:
                ref = self.r.get(ref_name, y - 1)
            except Exception:
                ref = None
            if ref is not None and ref.val and abs(start) < 0.01 * abs(ref.val):
                raise Missing(n, y, "small")


# ======================================================================================= thresholds ====
_NUM = r"([+\-−]?\d+(?:\.\d+)?)"
_COND = re.compile(r"(≤|≥|<|>)\s*" + _NUM)


def _cond(text):
    if not text:
        return None
    m = _COND.search(text.replace(",", ""))
    if not m:
        return None
    return m.group(1), float(m.group(2).replace("−", "-").replace("+", ""))


def _ok(val, c):
    op, n = c
    return {"≤": val <= n, "≥": val >= n, "<": val < n, ">": val > n}[op]


def grade_value(flag, spec, val, C, y):
    if spec.grade:
        r = spec.grade(val, C, y)
        if r:
            return r
    g, yy = _cond(flag["g"]), _cond(flag["y"])
    if not g:
        return None
    if _ok(val, g):
        return "G"
    if yy and _ok(val, yy):
        return "Y"
    return "R"


# ======================================================================================= evaluation ====
def evaluate(flag, C: Calc, years, text_results):
    spec: Spec = SPEC_OF.get(flag["id"])
    out = {"years": {}}
    if spec is None:
        for y in years:
            out["years"][y] = {"status": "GREY", "reason": "noeval", "detail": GREY_TEXT["noeval"]}
        return out
    if spec.kind == "text":
        for y in years:
            out["years"][y] = {"status": "GREY", "reason": "text", "detail": f"{GREY_TEXT['text']}: {spec.what}"}
        return out
    if spec.kind == "gate":
        for y in years:
            res = text_results.get(spec.what, {}).get(y)
            out["years"][y] = res or {"status": "GREY", "reason": "text", "detail": "Filing text not read for this year"}
        return out
    for y in years:
        C.used = {}
        try:
            if spec.test == "L":
                val = spec.f(C, y)
            else:
                if spec.base:
                    C.small_base(spec.base, y)
                a, b = spec.f(C, y), spec.f(C, y - 1)
                if spec.test == "REL":
                    if b == 0:
                        raise Missing(spec.base[0] if spec.base else "base", y, "nm")
                    val = (a / b - 1) * 100
                elif spec.test == "DB":
                    val = (a - b) * 100
                else:
                    val = a - b
            if spec.test == "L" and spec.base:
                C.small_base(spec.base, y)
            grade = grade_value(flag, spec, val, C, y)
            if grade is None:
                out["years"][y] = {"status": "GREY", "reason": "noeval", "detail": "Threshold could not be read"}
                continue
            out["years"][y] = {"status": grade, "value": val, "unit": spec.unit if spec.test in ("L",) else _change_unit(spec),
                               "figures": _figures(C)}
        except Missing as m:
            label = INPUTS[m.name].label if m.name in INPUTS else m.name
            detail = GREY_TEXT[m.reason]
            if m.reason in ("notfound", "text"):
                detail += f": {label}"
            elif m.reason == "check":
                c = C.r.check_failed(m.name, m.year)
                detail += f" — {c['check']}: {c['detail']}" if c else f": {label}"
            elif m.reason in ("small", "na", "nm"):
                detail += f" ({label})"
            out["years"][y] = {"status": "GREY", "reason": m.reason, "detail": detail, "input": label}
        except ZeroDivisionError:
            out["years"][y] = {"status": "GREY", "reason": "nm", "detail": GREY_TEXT["nm"]}
    return out


def _change_unit(spec):
    return {"REL": "%chg", "D": spec.unit, "DB": "bps"}.get(spec.test, spec.unit)


def _figures(C):
    rows = []
    for k, v in sorted(C.used.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        name, y = k[0], k[1]
        label = INPUTS[name].label + {"avg": " (AVG5)", "q": " (latest quarter)"}.get(k[2] if len(k) > 2 else "", "")
        rows.append({"input": label, "key": name, "year": y, "value": v.val, "unit": INPUTS[name].unit, "method": v.method, "stale": v.stale,
                     "tag": v.tag, "derived": v.derived, "parts": [INPUTS[p].label for p in v.parts if p in INPUTS] or v.parts,
                     "form": v.form, "filed": v.filed, "end": v.end,
                     "fallback": INPUTS[name].fallback_text if v.derived else ""})
    return rows


# ======================================================================================= selection ====
def split(lines):
    """Step 1: add up line items by sub-industry; share = sub total ÷ total revenue of ALL line items."""
    total = sum(l["rev"] for l in lines)
    by = {}
    for l in lines:
        if l.get("tag") in SUBS:
            by.setdefault(l["tag"], 0.0)
            by[l["tag"]] += l["rev"]
    order = [s["id"] for s in LIB["subIndustries"]]
    shares = sorted(({"sub": k, "rev": v, "share": v / total if total else 0} for k, v in by.items()),
                    key=lambda d: (-d["share"], order.index(d["sub"])))
    untagged = sum(l["rev"] for l in lines if l.get("tag") not in SUBS)
    return total, shares, untagged


def select(lines, force_sub=None):
    total, shares, untagged = split(lines)
    notes = []
    if force_sub:
        shares = [{"sub": force_sub, "rev": total, "share": 1.0}]
        notes.append(f"Sub-industry forced to {force_sub} by the user (not the filing-based split).")
    if not shares:
        return {"total": total, "shares": [], "kept": [], "categories": [], "flags": [], "notes": ["No revenue line could be tagged."], "untagged": untagged}
    # Step 2: 20% gate on sub-industry totals
    kept = [s for s in shares if s["share"] >= 0.20]
    if not kept:
        kept = [shares[0]]
        notes.append("No sub-industry reached 20%; the largest is kept.")
    largest = shares[0]
    # Step 3: Financials / Real Estate
    if SUBS[largest["sub"]]["industry"] in NO_MIX:
        kept = [largest]
        notes.append(f"Largest sub-industry is in {SUBS[largest['sub']]['industry']}: it is used alone (no mixing).")
    else:
        dropped = [s for s in kept if SUBS[s["sub"]]["industry"] in NO_MIX]
        if dropped:
            notes.append("Ignored (Financials/Real Estate but not the largest): " + ", ".join(s["sub"] for s in dropped))
        kept = [s for s in kept if SUBS[s["sub"]]["industry"] not in NO_MIX]
    kept_ids = [s["sub"] for s in kept]
    share_of = {s["sub"]: s["share"] for s in kept}
    # Step 4: category list, combined by name
    cats = []
    for sid in kept_ids:
        ind = SUBS[sid]["industry"]
        for num in range(1, 13):
            name = LIB["categories"][ind][str(num)]
            c = next((c for c in cats if c["name"] == name), None)
            if c is None:
                c = {"name": name, "num": num, "candidates": []}
                cats.append(c)
            c["candidates"].append((sid, num))
    cats.sort(key=lambda c: (c["num"], c["name"]))
    # Step 5: fill each category
    selected = []
    for c in cats:
        rows = {sid: [f for f in FLAGS if f["sub"] == sid and f["cat"] == num] for sid, num in c["candidates"]}
        fill = next(iter(rows.values()))[0]["fill"]
        yes = [sid for sid, _ in c["candidates"] if rows[sid] and rows[sid][0]["applies"] == "Yes"]
        c["fill"], c["applies"] = fill, {sid: rows[sid][0]["applies"] for sid, _ in c["candidates"]}
        if not yes:
            c["taken"], c["reason"] = [], "Skipped: every kept sub-industry says No"
            continue
        if fill == "Companywide" and len(yes) > 1:
            best = max(yes, key=lambda s: (share_of[s], -kept_ids.index(s)))
            c["taken"], c["reason"] = [best], f"Companywide: taken from {best} (larger revenue share)"
        else:
            c["taken"] = yes
            c["reason"] = "Sub-industry: 3 flags from each kept sub-industry that says Yes" if fill == "Sub-industry" else (
                "Companywide" if fill == "Companywide" else "No mixing (Financials / Real Estate)")
        for sid in c["taken"]:
            for f in rows[sid]:
                selected.append({**f, "catDisplay": c["name"], "catOrder": c["num"]})
    for c in cats:
        c["candidates"] = [sid for sid, _ in c["candidates"]]
    return {"total": total, "shares": shares, "kept": kept, "categories": cats, "flags": selected, "notes": notes, "untagged": untagged}


# ======================================================================================= scoring ====
def score(selection, results, years):
    pts = {"G": SET["pointsGreen"], "Y": SET["pointsYellow"], "R": SET["pointsRed"]}
    kept = selection["kept"]
    out = {}
    for y in years:
        per_sub = []
        for k in kept:
            graded = [results[f["id"]]["years"][y]["status"] for f in selection["flags"] if f["sub"] == k["sub"]
                      and results[f["id"]]["years"][y]["status"] in pts]
            sc = sum(pts[g] for g in graded) / len(graded) if graded else None
            per_sub.append({"sub": k["sub"], "share": k["share"], "graded": len(graded), "score": sc})
        tot_share = sum(p["share"] for p in per_sub)
        live = [p for p in per_sub if p["score"] is not None]
        live_share = sum(p["share"] for p in live)
        for p in per_sub:
            p["weight"] = p["share"] / tot_share if tot_share else 0
        raw = sum(p["share"] / live_share * p["score"] for p in live) if live_share else None
        statuses = [results[f["id"]]["years"][y]["status"] for f in selection["flags"]]
        crit_red = [f["id"] for f in selection["flags"] if f["gate"] and results[f["id"]]["years"][y]["status"] == "R"]
        final = min(raw, SET["criticalCap"]) if (raw is not None and crit_red) else raw
        graded_n = sum(1 for s in statuses if s in pts)
        coverage = graded_n / len(statuses) if statuses else 0
        label = None
        if final is not None:
            label = "Strong" if final >= SET["bandStrong"] else "Watch" if final >= SET["bandWatch"] else "Weak" if final >= SET["bandWeak"] else "Danger"
        out[y] = {"raw": raw, "final": final, "label": label, "capApplied": bool(crit_red) and raw is not None and raw > SET["criticalCap"],
                  "criticalRed": crit_red, "coverage": coverage, "lowConfidence": coverage < SET["lowConfidence"],
                  "graded": graded_n, "selected": len(statuses),
                  "counts": {k: statuses.count(k) for k in ("G", "Y", "R", "GREY")},
                  "subs": per_sub, "reweighted": len(live) < len(per_sub)}
    return out
