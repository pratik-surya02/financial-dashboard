"""Selection (steps 1–5), flag evaluation and the per-year health score, exactly as the Industry Map describes."""
import json
import re
from pathlib import Path

from . import formulas as _F
from .formulas import S as SPECS, Spec
from .inputs import CORE, INPUTS, Missing, Resolver, Value

LIB = json.loads((Path(__file__).resolve().parent / "data" / "library.json").read_text())
FLAGS = LIB["flags"]
SUBS = {s["id"]: s for s in LIB["subIndustries"]}
SET = LIB["settings"]
NO_MIX = {"Financials", "Real Estate"}

# Map every flag to its evaluator by FORMULA TEXT (rule 1.11: same name / same formula = same calculation).
# formula_texts.json records the formula text each evaluator in formulas.py was written for; formulas new or rewritten
# in the v5 workbook are in formulas_v5.S5 (keyed by any flag ID of that formula's family).
from .formulas_v5 import S5  # noqa: E402

_TEXT_OF_SPEC = json.loads((Path(__file__).resolve().parent / "data" / "formula_texts.json").read_text())
_text2spec = {t: SPECS[i] for i, t in _TEXT_OF_SPEC.items() if i in SPECS}
_family = {}
for f in FLAGS:
    if f["formula"]:
        _family.setdefault(f["formula"], []).append(f["id"])
_TEXT_ALIAS = {  # v5 rewrote the wording; same calculation as the evaluator written for the earlier text
    "Regulatory Actions and Investigations [TEXT]": "S1.4-10-2",
    "Supervisory and Regulatory Actions [TEXT]": "S6.1-12-2",
}


def _spec_for(f):
    t = f["formula"] or ""
    if t in _text2spec:
        return _text2spec[t]
    for i in _family.get(t, []):
        if i in S5:
            return S5[i]
    base = re.sub(r"\s*\[(TEXT|GATE)\]", "", f["name"] or "")
    for nm, sid in _TEXT_ALIAS.items():
        if (f["name"] or "").startswith(nm.split(" [")[0]) and sid in SPECS:
            return SPECS[sid]
    return None


SPEC_OF = {f["id"]: _spec_for(f) for f in FLAGS}

# Rule 1.9: Red and Green cells with extra conditions ("or …", "while …") that a single number cannot express.
import dataclasses as _dc  # noqa: E402

from .formulas_v5 import GRADER_BY_NAME  # noqa: E402

for _f in FLAGS:
    _g = GRADER_BY_NAME.get(_f["name"])
    if _g and SPEC_OF.get(_f["id"]) and not SPEC_OF[_f["id"]].grade:
        SPEC_OF[_f["id"]] = _dc.replace(SPEC_OF[_f["id"]], grade=_g[0], **({"f": _g[1]} if _g[1] else {}))

# Rule C10: the only Grey reasons allowed. Each Grey flag also names the missing input.
GREY_TEXT = {
    "na": "Not applicable",
    "notfound": "Not found in filing data",
    "text": "Needs filing text",
    "small": "Starting amount too small",
    "nm": "Starting amount too small",
    "check": "Failed data check",
    "history": "Not enough filings",
    "noeval": "Needs filing text",
}
GREY_WHY = {
    "na": "the item has not appeared in any filing in the last five years",
    "nm": "the starting amount is zero or negative",
}
TEN_K_BASIS = ("Mixed", "10-K only")


# ======================================================================================= calculator ====
class NothingToCover(Exception):
    """Rule C18 / 5.18: the bottom of the ratio is a burden being covered and it is 0 → Green 'Nothing to cover'.
    A flag's own fallback can name another Green reason (e.g. 'No hardware loss'); pass it as the argument."""


class LossYear(Exception):
    """Rule C17: profit at the bottom of the ratio is zero or negative. Carries the top of the ratio."""
    def __init__(self, top, profit):
        super().__init__(profit)
        self.top, self.profit = top, profit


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
            raise Missing(name, y, self.r.missing_reason(name, y))
        self.used[(name, y)] = val
        return val.val

    def v(self, name, y):
        return self._get(name, y)

    def o(self, name, y):
        """Optional component inside a total (e.g. dividends next to buybacks, short-term borrowings next to long-term
        debt): 0 when the company does not report it. Core items (rule C2) are never silently zero."""
        try:
            return self._get(name, y)
        except Missing as m:
            if m.reason in ("check", "history") or name in CORE:
                raise
            return 0.0

    def p(self, name, y):
        """Part of a total (rule C4): counts as 0 only if it has not appeared in five years of filings."""
        try:
            return self._get(name, y)
        except Missing as m:
            if m.reason == "na" or (m.reason in ("notfound", "text") and name not in CORE and not self.r.appeared_recently(name)):
                return 0.0
            raise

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
            self.used[(name, y, "avg")] = Value(r[0], r[1].split(":")[0], False, [], "10-Q / 10-K", "", self.r.end_of.get(y, ""), r[1])
            return r[0]
        a, b = self.v(name, y), self.v(name, y - 1)  # rule B8: fewer than three quarter-ends → AVG2
        self.used[(name, y, "avg")] = Value((a + b) / 2, "AVG2", False, [], "", "", self.r.end_of.get(y, ""),
                                            "AVG2: average of the balance on the end date and twelve months earlier")
        return (a + b) / 2

    def q(self, name, y):
        """Revenues (or any flow) of the latest fiscal quarter ending at the period end."""
        r = self.r.quarter(name, y)
        if r is None:
            raise Missing(name, y, "notfound" if self.r.get(name, y) is not None else self.r.missing_reason(name, y))
        self.used[(name, y, "q")] = Value(r[0], "Quarter", False, [], r[1].get("form", ""), r[1].get("filed", ""), r[1]["end"], "Latest fiscal quarter")
        return r[0]

    # ---- rules C17, C18, C19, C21 helpers ----
    def eqd(self, y):
        """Rule C19: equity as a divisor; zero or negative equity → total assets, labelled."""
        e = self.v("eq", y)
        if e > 0:
            return e
        ta = self.v("ta", y)
        self.used[("ta", y, "eqd")] = Value(ta, "Assets", False, [], "", "", self.r.end_of.get(y, ""), "Negative equity: ÷ total assets (rule C19)")
        return ta

    def cover(self, top, bottom, y):
        try:
            b = self.v(bottom, y)
        except Missing as m:
            if bottom == "intexp" and m.reason in ("na", "notfound") and self.debt_zero(y):
                raise NothingToCover() from None
            raise
        if b == 0:
            raise NothingToCover()
        return self.v(top, y) / b

    @staticmethod
    def cover_vals(top, bottom):
        if bottom == 0:
            raise NothingToCover()
        return top / bottom

    def debt_zero(self, y):
        try:
            return self.debt(y) == 0
        except Missing:
            return False

    def pdiv(self, top, profit, y):
        p = self.v(profit, y)
        if p <= 0:
            raise LossYear(top, p)
        return top / p

    def capint_ratio(self, y):
        return (self.v("capex", y) + self.o("capIntang", y)) / self.v("rev", y) * 100

    def oa(self, y):
        """Other assets, current + non-current (rule C4 parts); a balance sheet with no split uses total other assets (C21)."""
        parts = []
        for n in ("otherAssetsCur", "otherAssetsNon"):
            try:
                parts.append(self._get(n, y))
            except Missing as m:
                if m.reason in ("check",):
                    raise
        if parts:
            return sum(parts)
        return self.v("otherAssets", y)

    def oa_growth(self, y):
        a, b = self.oa(y), self.oa(y - 1)
        rev = self.r.get("rev", y - 1)
        ta = self.r.get("ta", y - 1)
        if b <= 0 or (rev and abs(b) < 0.01 * abs(rev.val) and (not ta or abs(b) < 0.01 * abs(ta.val))):  # both tests (C10)
            raise Missing("otherAssets", y, "small")
        return (a / b - 1) * 100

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
            # no long-term debt line in five years of filings (directly or as its parts) → the company has none (rule C14)
            if m.reason == "na" or not any(self.r.appeared_recently(n) for n in ("ltd", "ltdNon", "ltdCur")):
                ltd = 0.0
            else:
                raise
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
            # Rule C10: the starting amount is small only if it is under 1% of revenue AND under 1% of total assets
            # (a bank's loan allowance is far below 1% of a multi-trillion balance sheet but not small).
            refs = [self.r.get(k, y - 1) for k in ("rev", "ta")]
            refs = [abs(r.val) for r in refs if r is not None and r.val]
            if refs and all(abs(start) < 0.01 * r for r in refs):
                raise Missing(n, y, "small")


def _is_ratio(C, spec, y):
    try:
        b, raw = spec.f(C, y - 1), C.v(spec.base[0], y - 1)
    except Exception:
        return False
    return abs(b - raw) > 1e-9 * max(1.0, abs(raw))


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


def grade_value(flag, spec, val, C, y, custom=False):
    """Rule D1 + R9: Red first (including the extra conditions of a custom grader), then Green, otherwise Yellow.
    Custom graders read the numeric limits of this flag's own row (or the user's custom limits) through formulas.CUR."""
    g, yy, r = _cond(flag["g"]), _cond(flag["y"]), _cond(flag["r"])
    _F.CUR["limits"] = (g, yy, r)
    try:
        if spec.grade:
            res = spec.grade(val, C, y)
            if res:
                return res
    finally:
        _F.CUR["limits"] = None
    if not g and not r:
        return None
    if r and _ok(val, r):
        return "R"
    if g and _ok(val, g):
        return "G"
    if yy or r:
        return "Y" if (not yy or _ok(val, yy)) else "R"
    return "R"


def _trend_band(flag):
    """Rule D3 applies to flags whose limits are a single number with one direction. Returns (higher_is_better, width)."""
    g, r = _cond(flag["g"]), _cond(flag["r"])
    if not g or not r:
        return None
    for t in (flag["g"], flag["r"]):
        if len(_COND.findall((t or "").replace(",", ""))) != 1 or re.search(r"\bor\b|\band\b|years?", t or "", re.I):
            return None
    up = g[0] in ("≥", ">")
    if up == (r[0] in ("≥", ">")):
        return None
    return up, abs(g[1] - r[1])


def apply_trend_rule(flag, spec, res, years):
    """Rule D3: Year 3 Green that moved toward Red in both steps by at least setting 9 × the Yellow band → Yellow."""
    if spec is None or spec.kind != "calc" or len(years) < 3 or spec.test != "L":
        return
    # Rule 6.3 exclusions, exactly as written: the graded value is already a change ("Test: change", "relative change",
    # "% change") or growth vs growth. Every other single-direction level flag is covered.
    if re.search(r"Test:\s*(relative |absolute )?change|% change|relative change|change in (days|percentage points|pp|basis points)|"
                 r"growth[^.;]*\b(vs|minus|−|-)\b[^.;]*growth|^\s*change\b", flag.get("formula") or "", re.I):
        return
    tb = _trend_band(flag)
    trig = SET.get("trendTrigger", 0.5)
    if not tb or trig is None or trig >= 99:
        return
    up, width = tb
    vals = [res[y].get("value") for y in years[-3:]]
    if any(v is None for v in vals) or res[years[-1]]["status"] != "G" or width <= 0:
        return
    v1, v2, v3 = vals
    toward = (lambda a, b: b < a) if up else (lambda a, b: b > a)
    if toward(v1, v2) and toward(v2, v3) and abs(v3 - v1) >= trig * width:
        res[years[-1]]["status"] = "Y"
        res[years[-1]]["trend"] = (f"Moving toward Red: moved {abs(v3 - v1):.2f} toward the Red limit over Year 1 to Year 3 "
                                    f"(trigger {trig:g} × band {width:g} = {trig * width:.2f}; rule 6.3)")


def _notes(C):
    """Labels for the period basis actually used: 10-K data carried into a quarter window, derived values, zeros, averages."""
    tenk = sorted({v.tenk for v in C.used.values() if getattr(v, "tenk", "")})
    out = []
    if tenk:
        out.append("Includes " + ", ".join(tenk) + " 10-K data")
    if any(v.derived for v in C.used.values()):
        out.append("Derived" + (" (residual)" if any(v.method.startswith("Derived (residual)") for v in C.used.values()) else ""))
    if any(getattr(v, "zero", False) for v in C.used.values()):
        out.append("None reported — counted as 0 (rule 5.7)")
    for v in C.used.values():
        if v.tag in ("AVG2",) or v.tag.startswith("AVG("):
            out.append(v.tag)
    return list(dict.fromkeys(out))


# ======================================================================================= evaluation ====
def _flag_tags(flag):
    """Rule 5.1: the XBRL tags a Flag Library formula names in brackets, per input that carries them."""
    out = {}
    for grp in re.findall(r"\[([A-Za-z0-9;,/\s]+)\]", flag.get("formula") or ""):
        for t in re.split(r"[;,/]\s*", grp):
            t = t.strip()
            if re.match(r"^[A-Z][A-Za-z0-9]+$", t):
                for k, sp in INPUTS.items():
                    if t in sp.tags and t not in out.setdefault(k, []):
                        out[k].append(t)
    return {k: v for k, v in out.items() if v}


FLAG_TAGS = {f["id"]: _flag_tags(f) for f in FLAGS}


def evaluate(flag, C: Calc, years, text_results, custom=None):
    r = getattr(C, "r", None)
    if r is None or not hasattr(r, "pref"):
        return _evaluate(flag, C, years, text_results, custom)
    prev = r.pref
    r.pref = FLAG_TAGS.get(flag["id"], {})
    try:
        return _evaluate(flag, C, years, text_results, custom)
    finally:
        r.pref = prev


def _evaluate(flag, C: Calc, years, text_results, custom=None):
    spec: Spec = SPEC_OF.get(flag["id"])
    if custom:
        flag = {**flag, **{k: custom[k] for k in ("g", "y", "r") if custom.get(k)}}
    out = {"years": {}, "custom": bool(custom)}
    if spec is None:
        for y in years:
            out["years"][y] = {"status": "GREY", "reason": "text", "detail": GREY_TEXT["text"]}
        return out
    if spec.kind in ("text", "gate") and text_results is None:  # step 1 of 2: the filing text is read in the background
        for y in years:
            out["years"][y] = {"status": "PENDING", "detail": "Reading the 10-K, 10-Q and 8-K text for this flag…"}
        return out
    if spec.kind in ("text", "gate"):
        key = spec.what if spec.kind == "gate" else flag["id"]
        src = text_results.get(key, {})
        for y in years:
            res = src.get(y)
            out["years"][y] = res or {"status": "GREY", "reason": "text", "detail": f"{GREY_TEXT['text']}: {spec.what if spec.kind == 'text' else 'filing text not read for this year'}",
                                      "input": spec.what if spec.kind == "text" else ""}
        return out
    if "Beneish" in (flag.get("name") or "") and flag.get("industry") in NO_MIX:  # rule C21
        for y in years:
            out["years"][y] = {"status": "NA", "reason": "na", "detail": "Not applicable: the Beneish model was built on non-financial companies (rule C21)."}
        return out
    for y in years:
        C.used = {}
        try:
            if spec.test == "L":
                val = spec.f(C, y)
            else:
                a, b = spec.f(C, y), spec.f(C, y - 1)
                # Rule C10 small base applies to the prior-year amount of the item that grows. When the flag tracks the
                # change in a ratio (amortisation rate, reserve ÷ revenue), the item that grows is the ratio itself,
                # which is not a dollar amount; a zero prior ratio is handled below ("nm").
                if spec.base and not _is_ratio(C, spec, y):
                    C.small_base(spec.base, y)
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
            grade = grade_value(flag, spec, val, C, y, custom=bool(custom))
            if grade is None:
                out["years"][y] = {"status": "GREY", "reason": "text", "detail": GREY_TEXT["text"] + ": threshold is not numeric"}
                continue
            out["years"][y] = {"status": grade, "value": val, "unit": spec.unit if spec.test in ("L",) else _change_unit(spec),
                               "figures": _figures(C), "notes": _notes(C)}
        except NothingToCover as nc:
            why = nc.args[0] if nc.args else "Nothing to cover"
            out["years"][y] = {"status": "G", "value": 0.0, "unit": spec.unit, "figures": _figures(C), "notes": [why],
                               "detail": f"{why}: " + ("the amount being covered is 0 (rule 5.18)." if why == "Nothing to cover" else "the flag's own fallback (column R) says Green.")}
            continue
        except LossYear as ly:
            try:
                rev = C.v("rev", y)
                pct = ly.top / rev * 100 if rev else None
            except Missing:
                pct = None
            if pct is None:
                out["years"][y] = {"status": "GREY", "reason": "notfound", "detail": "Not found in filing data: Revenue (needed for the loss-year basis)", "input": "Revenue", "inputKey": "rev"}
            else:
                st = "R" if pct > 5 else ("G" if pct <= 2 else "Y")
                out["years"][y] = {"status": st, "value": pct, "unit": "%", "figures": _figures(C), "notes": ["Loss-year basis (rule C17)"],
                                   "detail": f"Loss-year basis: profit is {ly.profit:,.0f}M, so the top of the ratio is graded against revenue: Green ≤ 2%, Yellow ≤ 5%, Red > 5% (rule C17)."}
            continue
        except Missing as m:
            label = INPUTS[m.name].label if m.name in INPUTS else m.name
            if spec.fb is not None and m.reason in ("na", "notfound", "text"):  # rule C15: column R fallback
                C.used = {}
                try:
                    fv = spec.fb(C, y)
                    lim = spec.fb_limits or (flag["g"], flag["y"], flag["r"])
                    st = grade_value({"g": lim[0], "y": lim[1], "r": lim[2]}, Spec(kind="calc"), fv, C, y)
                    if st:
                        out["years"][y] = {"status": st, "value": fv, "unit": spec.fb_unit or spec.unit, "figures": _figures(C),
                                           "notes": ["Fallback"], "fallback": True,
                                           "detail": f"Fallback (rule C15): {label} is not published, so {spec.fb_text}. Limits: Green {lim[0]}, Yellow {lim[1]}, Red {lim[2]}."}
                        continue
                except (Missing, ZeroDivisionError):
                    pass
            if m.reason == "na":  # rule C8: the base does not exist for this company → Not applicable (not Grey)
                out["years"][y] = {"status": "NA", "reason": "na", "input": label, "inputKey": m.name,
                                   "detail": f"Not applicable: {label} has not appeared in any filing in the last five years (rule C8)."}
                continue
            detail = GREY_TEXT[m.reason] + f": {label}"
            if m.reason == "check":
                c = C.r.check_failed(m.name, m.year)
                if c:
                    detail += f" — {c['check']}: {c['detail']}"
            elif m.reason in GREY_WHY:
                detail += f" ({GREY_WHY[m.reason]})"
            out["years"][y] = {"status": "GREY", "reason": m.reason, "detail": detail, "input": label, "inputKey": m.name}
        except ZeroDivisionError:
            out["years"][y] = {"status": "GREY", "reason": "nm", "detail": GREY_TEXT["nm"] + " (zero denominator)"}
        except Exception as ex:  # never let one flag break the report
            out["years"][y] = {"status": "GREY", "reason": "check", "detail": f"{GREY_TEXT['check']}: calculation error ({type(ex).__name__})"}
    apply_trend_rule(flag, spec, out["years"], years)
    for y in years:
        annotate(flag, spec, out["years"].get(y))
    return out


# ============================================================== Agent Pack: confidence, gap codes, Gate B ====
GAP_CODE = {"history": "G1", "notfound": "G2", "text": "G3", "noeval": "G3", "check": "G5", "nm": "SB", "small": "SB"}
_TAGMAP_ROW = {}
for _row in LIB.get("tagMap", []):
    from .inputs import TAGMAP_KEYS as _TK  # noqa: E402
    if _TK.get(_row["input"]):
        _TAGMAP_ROW[_TK[_row["input"]]] = _row
FORBIDDEN = (999.0, -999.0, 9999.0)
UNIT_RANGE = {"x": (-50, 50), "days": (-400, 400)}


def places_checked(key):
    """Rule 5.22 / Agent Pack B6: the places read before an input is declared missing."""
    row = _TAGMAP_ROW.get(key)
    places = ["tagged data (companyfacts and the filing's own XBRL" + (", incl. " + ", ".join(row["tags"][:3]) if row and row.get("tags") else "") + ")",
              "financial statements (balance sheet, income statement, cash flow and its supplemental disclosures)"]
    if row and row.get("readBeforeZero"):
        places.append(row["readBeforeZero"])
    places.append("MD&A and notes (AI reader, rule 5.9)")
    return places


def confidence_of(fig):
    """Agent Pack B5: A = XBRL tag for the exact period; B = read from filing text with a quote, or derived from A/B parts;
    C = a 10-K figure carried into a quarterly window (rule 4.11) or a column R fallback."""
    if fig.get("stale") or fig.get("tenk"):
        return "C"
    if fig.get("tag") == "Filing text" or fig.get("derived"):
        return "B"
    return "A"


def annotate(flag, spec, r):
    if not r:
        return
    st = r.get("status")
    if st == "GREY":
        r["gap"] = {"code": GAP_CODE.get(r.get("reason"), "G2"), "input": r.get("inputKey") or r.get("input") or "",
                    "places": places_checked(r.get("inputKey")) if r.get("inputKey") else ["filing text sections in Appendix A"]}
        return
    if st not in ("G", "Y", "R"):
        return
    figs = r.get("figures") or []
    grades = [confidence_of(f) for f in figs] or (["B"] if spec and spec.kind in ("text", "gate") else ["A"])
    if any("Fallback" in str(n) or "fallback" in str(n) for n in (r.get("notes") or [])) or r.get("fallback"):
        grades.append("C")
    r["confidence"] = max(grades)  # 'C' > 'B' > 'A': the lowest grade of its inputs
    # Gate B: no forbidden output, every colour has a number in the unit of its limits, values inside sane unit ranges
    v = r.get("value")
    bad = None
    if spec and spec.kind == "calc":
        if v is None and not r.get("notes"):
            bad = "a colour with no value (rule 6.7)"
        elif isinstance(v, (int, float)) and (v in FORBIDDEN or v != v or abs(v) == float("inf")):
            bad = f"forbidden output {v}"
        else:
            lo_hi = UNIT_RANGE.get(spec.unit)
            if lo_hi and isinstance(v, (int, float)) and not lo_hi[0] <= v <= lo_hi[1] and not _limits_allow(flag, v):
                bad = f"value {v:.2f}{spec.unit} outside the {spec.unit} range {lo_hi}"
    if bad:
        r.update({"status": "GREY", "reason": "check", "detail": f"Failed data check (Gate B): {bad}",
                  "gap": {"code": "G5", "input": "", "places": ["Gate B output checks"]}})
        r.pop("confidence", None)


def _limits_allow(flag, v):
    c = _cond(flag.get("r") or "")
    return bool(c and abs(v) <= abs(c[1]) * 3)


def _change_unit(spec):
    return {"REL": "%chg", "D": spec.unit, "DB": "bps"}.get(spec.test, spec.unit)


def _figures(C):
    rows = []
    for k, v in sorted(C.used.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        name, y = k[0], k[1]
        if name not in INPUTS:
            continue
        label = INPUTS[name].label + {"avg": " (average)", "q": " (latest quarter)", "eqd": " (negative equity: ÷ total assets, rule C19)"}.get(k[2] if len(k) > 2 else "", "")
        rows.append({"input": label, "key": name, "year": y, "value": v.val, "unit": INPUTS[name].unit, "method": v.method, "stale": v.stale,
                     "tag": v.tag, "derived": v.derived, "parts": [INPUTS[p].label for p in v.parts if p in INPUTS] or v.parts,
                     "form": v.form, "filed": v.filed, "end": v.end, "tenk": getattr(v, "tenk", ""), "zero": getattr(v, "zero", False),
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
def score(selection, results, years, year_shares=None):
    """Part E. year_shares: {year: {sub: share}} from the 10-K revenue columns (rule 3: each year uses its own shares)."""
    pts = {"G": SET["pointsGreen"], "Y": SET["pointsYellow"], "R": SET["pointsRed"]}
    kept = selection["kept"]
    out = {}
    for y in years:
        own = (year_shares or {}).get(y) or {}
        per_sub = []
        for k in kept:
            graded = [results[f["id"]]["years"][y]["status"] for f in selection["flags"] if f["sub"] == k["sub"]
                      and results[f["id"]]["years"][y]["status"] in pts]
            sc = sum(pts[g] for g in graded) / len(graded) if graded else None
            share = own.get(k["sub"], k["share"]) if len(kept) > 1 else 1.0
            per_sub.append({"sub": k["sub"], "share": share, "graded": len(graded), "score": sc,
                            "shareSource": "this year's 10-K revenue split" if k["sub"] in own else "latest 10-K revenue split"})
        tot_share = sum(p["share"] for p in per_sub)
        live = [p for p in per_sub if p["score"] is not None]
        live_share = sum(p["share"] for p in live)
        for p in per_sub:
            p["weight"] = p["share"] / tot_share if tot_share else 0
            p["effWeight"] = (p["share"] / live_share) if (live_share and p["score"] is not None) else 0
        raw = sum(p["effWeight"] * p["score"] for p in live) if live_share else None
        statuses = [results[f["id"]]["years"][y]["status"] for f in selection["flags"]
                    if results[f["id"]]["years"][y]["status"] not in ("NA", "PENDING")]
        n_pending = sum(1 for f in selection["flags"] if results[f["id"]]["years"][y]["status"] == "PENDING")  # rule C8 / Part E rule 6: Not applicable is not selected
        n_na = sum(1 for f in selection["flags"] if results[f["id"]]["years"][y]["status"] == "NA")
        crit_red = [f["id"] for f in selection["flags"] if f["gate"] and results[f["id"]]["years"][y]["status"] == "R"]
        final = min(raw, SET["criticalCap"]) if (raw is not None and crit_red) else raw
        graded_n = sum(1 for s_ in statuses if s_ in pts)
        coverage = graded_n / len(statuses) if statuses else 0
        low = coverage < SET["lowConfidence"]
        label = None
        if final is not None:
            band_ = "Strong" if final >= SET["bandStrong"] else "Watch" if final >= SET["bandWatch"] else "Weak" if final >= SET["bandWeak"] else "Danger"
            label = "Low coverage" if low else band_
        else:
            band_ = None
        grey_reasons = {}
        for f in selection["flags"]:
            r_ = results[f["id"]]["years"][y]
            if r_["status"] == "GREY":
                key = GREY_TEXT.get(r_.get("reason"), "Needs filing text")
                grey_reasons[key] = grey_reasons.get(key, 0) + 1
        out[y] = {"raw": raw, "final": final, "label": label, "band": band_, "capApplied": bool(crit_red) and raw is not None and raw > SET["criticalCap"],
                  "criticalRed": crit_red, "coverage": coverage, "lowConfidence": low,
                  "graded": graded_n, "selected": len(statuses), "greyReasons": grey_reasons,
                  "counts": {**{k: statuses.count(k) for k in ("G", "Y", "R", "GREY")}, "NA": n_na, "PENDING": n_pending},
                  "subs": per_sub, "reweighted": len(live) < len(per_sub)}
    return out
