"""One evaluator per distinct formula in the Flag Library, keyed by the first flag ID that uses that formula.
Flags that share a formula (same text) share the evaluator. Values are expressed in the threshold's own unit:
percentages as numbers (25 = 25%), ratios as multiples, days, percentage points (pp), points (pts), basis points.

Test types:  L = level for the year · REL = relative change vs prior year (%) · D = change vs prior year (same unit)
             DB = change in basis points.  `base` lists inputs whose prior-year value must pass the small-base rule.
"""
from dataclasses import dataclass, field

from .inputs import Missing


@dataclass
class Spec:
    f: object = None
    unit: str = ""
    test: str = "L"
    base: tuple = ()
    grade: object = None
    kind: str = "calc"  # calc | text | gate
    what: str = ""  # text inputs needed / gate kind
    inputs: tuple = ()  # inputs shown for text flags
    fb: object = None  # rule C15: Flag Library column R fallback, used only when an input of the main formula is not published
    fb_unit: str = ""
    fb_limits: tuple = ()  # (green, yellow, red) of the fallback when column R states its own limits
    fb_text: str = ""


def E(f, unit, test="L", base=(), grade=None, fb=None, fb_unit="", fb_limits=(), fb_text=""):
    return Spec(f=f, unit=unit, test=test, base=tuple(base), grade=grade, fb=fb, fb_unit=fb_unit, fb_limits=tuple(fb_limits), fb_text=fb_text)


def TX(what):
    return Spec(kind="text", what=what)


def GATE(kind):
    return Spec(kind="gate", what=kind)


def tax_rate(C, y):
    """Effective tax rate in %; not meaningful when pre-tax income is zero or a loss."""
    pt = C.v("pretax", y)
    if pt <= 0:
        raise Missing("pretax", y, "nm")
    return C.v("tax", y) / pt * 100


# Limits of the flag being graded right now, set by engine.grade_value: (green cond, yellow cond, red cond) parsed from
# that flag's own row (or the user's custom thresholds). Custom graders keep only their extra conditions in code.
CUR = {"limits": None}


def band(v, g, y):
    """Banding helper. Uses the flag row's own numeric limits when they parse (Red first, then Green, else Yellow:
    rule R9); the predicates are only a fallback for limits written in words."""
    lim = CUR.get("limits")
    if lim and lim[0] and lim[1]:
        from .engine import _ok  # noqa: PLC0415
        gc, yc, rc = lim
        if rc and _ok(v, rc):
            return "R"
        if _ok(v, gc):
            return "G"
        return "Y" if _ok(v, yc) or not rc else "R"
    return "G" if g(v) else ("Y" if y(v) else "R")


# ---- custom graders that need more than one number -------------------------------------------------------
def g_cfo_ni(val, C, y):
    if C.v("ni", y) <= 0:
        return "G" if C.v("cfo", y) / C.v("rev", y) >= 0 else "R"
    return band(val, lambda x: x >= 1.0, lambda x: x >= 0.70)


def g_deferred_prop(val, C, y):
    cfo, dcl = C.v("cfo", y), C.v("dcl", y)
    if cfo > 0 and cfo - dcl < 0:
        return "R"
    return band(val, lambda x: x <= 25, lambda x: x <= 50)


def g_spend_cut(item, slowed_needed):
    def g(val, C, y):
        rev_g = C.pc("rev", y, check=False)
        om_chg = (C.v("ebit", y) / C.v("rev", y) - C.v("ebit", y - 1) / C.v("rev", y - 1)) * 100
        if val >= 0 or om_chg <= 0:
            return "G"
        if slowed_needed:
            prior_g = C.pc("rev", y - 1, check=False)
            if val <= -10 and rev_g < prior_g and om_chg > 0:
                return "R"
        elif val <= -10 and rev_g > 0 and om_chg > 0:
            return "R"
        return "Y" if rev_g > 0 or val > -10 else "Y"
    return g


def g_rnd_shift(val, C, y):
    """R&D Shift into Capital Spending. a = change in R&D ÷ revenue (pp); b = change in (capex + intangibles) ÷ revenue (pp)."""
    b = C.capint_ratio(y) - C.capint_ratio(y - 1)
    if val < -2.0 and b > 2.0:
        return "R"
    if val >= -1.0 or b <= 0:
        return "G"
    return "Y"


def g_margin_inventory(val, C, y):
    """Margin Up While Inventory Builds. val = change in inventory days; gross-margin change in pp."""
    gm = (C.v("gp", y) / C.v("rev", y) - C.v("gp", y - 1) / C.v("rev", y - 1)) * 100
    if val > 15 and gm > 1.0:
        return "R"
    if val <= 7 or gm <= 0:
        return "G"
    return "Y"


def g_accrued_release(val, C, y):
    """Accrued Liabilities Release. val = relative change (%) in accrued ÷ total costs; read with the operating-margin change."""
    om = (C.v("ebit", y) / C.v("rev", y) - C.v("ebit", y - 1) / C.v("rev", y - 1)) * 100
    if val < -15 and om >= 1.0:
        return "R"
    if val >= -5 or om <= 0:
        return "G"
    return "Y"


def g_debt_ocf(val, C, y):
    """Debt to Operating Cash Flow: no debt = nothing to repay (rule C18); debt with operating cash flow ≤ 0 cannot be repaid from it."""
    if C.debt(y) == 0:
        return "G"
    if C.v("cfo", y) <= 0:
        return "R"
    return None


def g_leverage(val, C, y):
    if C.v("eq", y) <= 0:
        return "R"
    return None


def g_allowance(val, C, y):
    """Credit-Loss Allowance Cover. val = relative change (%) in allowance ÷ gross receivables, read with the past-due share
    (when disclosed) and receivable days."""
    days = lambda k: C.v("ar", k) / C.v("rev", k) * 365  # noqa: E731
    d_days = days(y) - days(y - 1)
    try:
        pd = lambda k: C.v("pastDue", k) / (C.v("ar", k) + C.v("arAllow", k))  # noqa: E731
        d_pd = pd(y) - pd(y - 1)
    except Exception:
        d_pd = None
    worse = (d_pd is not None and d_pd >= 0) or d_days >= 0
    if val < -15 and worse:
        return "R"
    if val >= -5 or (d_pd is not None and d_pd < 0 and d_days < 0):
        return "G"
    return "Y"


def g_buyback(val, C, y):
    if C.o("buyb", y) == 0 and C.pc("dil", y, check=False) > 0:
        return "R"
    return band(val, lambda x: x >= 1.5, lambda x: x >= 0.8)


def g_runway(val, C, y):
    if C.v("cfo", y) >= 0:
        return "G"
    return band(val, lambda x: x >= 8, lambda x: x >= 4)


def g_altman(val, C, y):
    return "G" if val > 2.60 else ("Y" if val >= 1.10 else "R")


def g_two(a_fn, b_fn, g_lim, y_lim):
    def g(val, C, y):
        a, b = a_fn(C, y), b_fn(C, y)
        if a <= g_lim[0] and b <= g_lim[1]:
            return "G"
        if a <= y_lim[0] and b <= y_lim[1]:
            return "Y"
        return "R"
    return g


def g_fcf_ni(val, C, y):
    ni, fcf = C.v("ni", y), C.v("cfo", y) - C.v("capex", y)
    if ni <= 0:
        return "G" if fcf >= 0 else "R"
    if fcf < 0:
        return "R"
    return band(val, lambda x: x >= 0.80, lambda x: x >= 0.40)


def g_turnover(val, C, y):
    imp = C.o("impair", y) > 0
    if val >= -10:
        return "G"
    if val >= -25 or imp:
        return "Y"
    return "R"


def g_impair_pressure(val, C, y):
    e0, e1 = C.v("ebit", y - 1), C.v("ebit", y)
    pressure = e0 > 0 and (e1 - e0) / abs(e0) < -0.30
    if not pressure or C.o("gwImpair", y) > 0:
        return "G"
    return "Y" if val <= 50 else "R"


def g_restr(val, C, y):
    if val > 8:
        return "R"
    try:
        if all(C.v("restr", k) / (C.v("ebit", k) + C.v("restr", k)) * 100 > 3 for k in (y, y - 1, y - 2)):
            return "R"
    except Exception:
        pass
    return band(val, lambda x: x <= 3, lambda x: x <= 8)


def g_payout(val, C, y):
    fcf = C.v("cfo", y) - C.v("capex", y)
    if fcf <= 0 and (C.o("buyb", y) + C.o("div", y)) > 0:
        return "R"
    return band(val, lambda x: x <= 80, lambda x: x <= 100)


def g_tax_drop(val, C, y):
    rate0 = C.v("tax", y - 1) / C.v("pretax", y - 1)
    rate1 = C.v("tax", y) / C.v("pretax", y)
    boost = (rate0 - rate1) * C.v("pretax", y) / abs(C.v("ni", y)) * 100
    if val >= -2 or boost < 3:
        return "G"
    if val >= -5 or boost <= 6:
        return "Y"
    return "R"


def g_ebitda_neg(limit_g, limit_y, ebitda_fn):
    """Red when the earnings base is ≤ 0; otherwise the flag's own thresholds apply (they differ by sub-industry)."""
    def g(val, C, y):
        if ebitda_fn(C, y) <= 0:
            return "R"
        return None
    return g


def g_payables(val, C, y):
    rise = C.v("ap", y) - C.v("ap", y - 1)
    share = rise / C.v("cfo", y) * 100 if C.v("cfo", y) > 0 else 100
    if val <= 3 or share < 10:
        return "G"
    if val <= 8 or share < 20:
        return "Y"
    return "R"


def g_capex_cfo(val, C, y):
    if C.v("cfo", y) <= 0:
        return "R"
    return band(val, lambda x: x <= 60, lambda x: x <= 90)


def g_margin_flat_sales(val, C, y):
    if C.pc("rev", y, check=False) > 0:
        return "G"
    return "G" if val <= 0 else ("Y" if val <= 2 else "R")


def g_accrued_release(val, C, y):
    om = (C.v("ebit", y) / C.v("rev", y) - C.v("ebit", y - 1) / C.v("rev", y - 1)) * 100
    if val >= -5 or om <= 0:
        return "G"
    if val >= -15 or om < 1:
        return "Y"
    return "R"


def g_reserve_cover(val, C, y):
    """Green when the reserve share held up (≥ −5%) OR inventory days fell; otherwise the flag's own thresholds."""
    try:
        dio = lambda k: C.v("inv", k) / C.v("cogs", k) * 365
        if dio(y) < dio(y - 1):
            return "G"
    except Exception:
        pass
    return None


def g_lifo(val, C, y):
    return "Y" if val > 1 else "G"


def g_burn(lim_g, lim_y):
    def g(val, C, y):
        if C.v("cfo", y) >= 0:
            return "G"
        return band(val, lambda x: x <= lim_g, lambda x: x <= lim_y)
    return g


def g_rnd_runway(val, C, y):
    runway = (C.v("cash", y) + C.o("sti", y)) / (abs(C.v("cfo", y)) / 4) if C.v("cfo", y) < 0 else 99
    if val >= 0 or runway >= 8:
        return "G"
    if val > -20 or 4 <= runway < 8:
        return "Y"
    return "R"


def g_pressure_rev(val, C, y):
    pressure = C.pc("rev", y, check=False) < -20
    if not pressure or val >= 1:
        return "G"
    return "Y" if val > 0 else "R"


def g_provision_release(val, C, y):
    if C.v("provision", y) >= 0:
        return "G"
    return "Y" if val <= 10 else "R"


def g_roa(val, C, y):
    ppnr = lambda k: (C.v("nii", k) + C.o("nonIntInc", k) - C.v("nonIntExp", k)) / C.avg("ta", k) * 100
    core = ppnr(y) - ppnr(y - 1)
    if val <= 0.25 or core >= val / 2:
        return "G"
    return "Y" if val <= 0.50 else "R"


def g_alloc_nonaccrual(val, C, y):
    if C.o("nonaccrual", y) == 0:
        return "G"
    return band(val, lambda x: x >= 150, lambda x: x >= 100)


def g_payout_ni(val, C, y):
    if C.v("ni", y) <= 0 and (C.o("div", y) + C.o("buyb", y)) > 0:
        return "R"
    return band(val, lambda x: x <= 70, lambda x: x <= 100)


def g_range(g_lo, g_hi, y_lo, y_hi):
    def g(val, C, y):
        if g_lo <= val <= g_hi:
            return "G"
        if y_lo <= val <= y_hi:
            return "Y"
        return "R"
    return g


def g_within(gl, yl):
    def g(val, C, y):
        return "G" if abs(val) <= gl else ("Y" if abs(val) <= yl else "R")
    return g


def g_underwriting(val, C, y):
    if C.v("pretax", y) <= 0:
        return "R"
    return band(val, lambda x: x >= 20, lambda x: x >= 0)


def g_prior_dev(val, C, y):
    # IncurredClaims2: negative = favourable development
    if val <= 0:  # favourable, expressed as negative % of reserves
        f = -val
        return "G" if f <= 2 else ("Y" if f <= 5 else "R")
    return "G" if val <= 1 else ("Y" if val <= 3 else "R")


def g_media_float(val, C, y):
    if C.v("ap", y) <= C.v("ar", y):
        return "G"
    return band(val, lambda x: x <= 50, lambda x: x <= 100)


def g_zero_green(lim_g, lim_y):
    """Thresholds that say 'None / No programme = Green'."""
    def g(val, C, y):
        return band(val, lambda x: x <= lim_g, lambda x: x <= lim_y)
    return g


def _green_why(why):
    from .engine import NothingToCover  # noqa: PLC0415
    raise NothingToCover(why)


def _not_burning():
    return _green_why("Not burning cash")


def nonneg(x):
    return max(0.0, x)


# ---- the specs ---------------------------------------------------------------------------------------------
S = {
    # ---------------- Technology / common ----------------
    "S1.1-01-1": E(lambda C, y: (C.v("rev", y) + C.v("cl_contract", y) - C.v("cl_contract", y - 1)) / C.v("rev", y), "x"),
    "S1.1-01-2": E(lambda C, y: C.v("rpo", y) / C.v("rev", y), "%", "REL", base=["rpo"]),
    "S1.1-01-3": E(lambda C, y: (C.v("ar", y) + C.p("contractAssets", y)) / C.v("rev", y) * 365, "days", "D", base=["ar"]),
    "S1.1-02-1": E(lambda C, y: C.v("dcl", y) / C.v("cfo", y) * 100, "%", grade=g_deferred_prop),
    "S1.1-02-2": E(lambda C, y: C.v("cfo", y) / C.v("ni", y) if C.v("ni", y) > 0 else C.v("cfo", y) / C.v("rev", y), "x", grade=g_cfo_ni),
    "S1.1-02-3": E(lambda C, y: (C.v("cfo", y) - C.v("capex", y) - C.v("sbc", y)) / C.v("rev", y) * 100, "%"),
    "S1.1-04-1": E(lambda C, y: (C.v("rnd", y) / C.v("rev", y) - C.v("rnd", y - 1) / C.v("rev", y - 1)) * 100, "pp", grade=g_rnd_shift),
    "S1.1-04-2": TX("Effect of a change in estimated useful lives (PP&E note)"),
    "S1.1-04-3": E(lambda C, y: C.v("dep", y) / C.avg("ppeg", y) * 100, "%", "REL", base=["dep"]),
    "S1.1-05-1": E(lambda C, y: C.oa_growth(y) - C.pc("rev", y), "pts"),
    "S1.1-05-2": E(lambda C, y: (C.o("goodwill", y) + C.o("intang", y), C.need_any(y, "goodwill", "intang"))[0] / C.v("ta", y) * 100, "%"),
    "S1.1-05-3": E(lambda C, y: abs(C.v("contingentChg", y)) / abs(C.v("ebit", y)) * 100, "%"),
    "S1.1-06-1": TX("Adjusted operating income from the earnings release (8-K Exhibit 99.1)"),
    "S1.1-06-2": TX("Disclosed changes in cost classification (accounting-policy note)"),
    "S1.1-06-3": E(lambda C, y: C.pc("sm", y), "%", base=["sm"], grade=g_spend_cut("sm", True)),
    "S1.1-07-1": E(lambda C, y: C.beneish(y), ""),
    "S1.1-07-2": E(lambda C, y: (C.v("ni", y) - C.v("cfo", y)) / C.avg("ta", y) * 100, "%"),
    "S1.1-07-3": E(lambda C, y: (C.noa(y) - C.noa(y - 1)) / C.avg("ta", y) * 100, "%"),
    "S1.1-08-1": E(lambda C, y: C.v("sbc", y) / C.v("rev", y) * 100, "%"),
    "S1.1-08-2": E(lambda C, y: C.pc("dil", y, check=False), "%"),
    "S1.1-08-3": E(lambda C, y: C.o("buyb", y) / C.v("sbc", y), "x", grade=g_buyback),
    "S1.1-09-1": E(lambda C, y: C.v("convNotes", y) / (C.v("cash", y) + C.o("sti", y)), "x"),
    "S1.1-09-2": E(lambda C, y: (C.v("cash", y) + C.o("sti", y)) / (abs(C.v("cfo", y)) / 4) if C.v("cfo", y) < 0 else _not_burning(), "qtrs", grade=g_runway),
    "S1.1-09-3": E(lambda C, y: C.altman(y), "", grade=g_altman),
    "S1.1-10-1": E(lambda C, y: C.pdiv(nonneg(-C.v("vaChg", y)), "pretax", y) * 100, "%"),
    "S1.1-10-2": GATE("mw"),
    "S1.1-10-3": GATE("audit"),
    "S1.1-11-1": E(lambda C, y: C.pc("cogs", y) - C.pc("rev", y), "pts", base=["cogs", "rev"]),
    "S1.1-11-2": E(lambda C, y: C.cover_vals(C.v("ebit", y) + C.v("leaseCost", y), C.v("intexp", y) + C.v("leaseCost", y)), "x"),
    "S1.1-11-3": E(lambda C, y: C.o("relParty", y) / C.v("rev", y) * 100, "%",
                   grade=g_two(lambda C, y: C.o("relParty", y) / C.v("rev", y) * 100, lambda C, y: C.o("relParty", y) / abs(C.v("ebit", y)) * 100, (0.25, 3), (1.0, 10))),
    "S1.1-12-1": E(lambda C, y: abs(C.v("nonop", y)) / abs(C.v("pretax", y)) * 100, "%"),
    "S1.1-12-2": E(lambda C, y: C.pdiv(C.v("invGains", y), "pretax", y) * 100, "%"),
    "S1.1-12-3": E(lambda C, y: abs(C.v("fx", y)) / abs(C.v("ni", y)) * 100, "%"),
    "S1.2-01-1": E(lambda C, y: C.v("majorCustPct", y) * 100, "%"),
    "S1.2-01-2": E(lambda C, y: C.v("ar", y) / C.v("rev", y) * 365, "days", "D", base=["ar"]),
    "S1.2-01-3": E(lambda C, y: C.pc("ar", y) - C.pc("rev", y), "pts", base=["ar", "rev"]),
    "S1.2-02-2": E(lambda C, y: (C.v("cfo", y) - C.v("capex", y)) / C.v("ni", y) if C.v("ni", y) > 0 else (C.v("cfo", y) - C.v("capex", y)) / C.v("rev", y), "x", grade=g_fcf_ni),
    "S1.2-02-3": E(lambda C, y: C.v("dwcRaw", y) / C.v("cfo", y) * 100, "%"),
    "S1.2-03-1": E(lambda C, y: C.v("inv", y) / C.v("cogs", y) * 365, "days", "D", base=["inv"]),
    "S1.2-03-2": E(lambda C, y: C.v("inv", y) / C.v("cogs", y) * 365 - C.v("inv", y - 1) / C.v("cogs", y - 1) * 365, "days", grade=g_margin_inventory),
    "S1.2-03-3": TX("Supplier prepayments and advances"),
    "S1.2-04-1": E(lambda C, y: C.v("capex", y) / C.v("da", y), "x"),
    "S1.2-04-3": E(lambda C, y: C.v("rev", y) / C.avg("ppe", y), "%", "REL", base=["ppe"], grade=g_turnover),
    "S1.2-05-2": E(lambda C, y: C.o("goodwill", y) / C.eqd(y) * 100, "%", grade=g_impair_pressure),
    "S1.2-05-3": E(lambda C, y: C.v("acq", y) / C.v("cfo", y) * 100, "%"),
    "S1.2-06-1": E(lambda C, y: C.v("gp", y) / C.v("rev", y) * 100, "pp", "D"),
    "S1.2-06-2": E(lambda C, y: C.pc("rnd", y), "%", base=["rnd"], grade=g_spend_cut("rnd", False)),
    "S1.2-06-3": E(lambda C, y: C.v("restr", y) / (C.v("ebit", y) + C.v("restr", y)) * 100, "%", grade=g_restr),
    "S1.2-08-3": E(lambda C, y: (C.o("buyb", y) + C.o("div", y)) / (C.v("cfo", y) - C.v("capex", y)) * 100, "%", grade=g_payout),
    "S1.2-09-2": E(lambda C, y: C.cover("ebit", "intexp", y), "x"),
    "S1.2-09-3": E(lambda C, y: (C.v("debt12", y) + C.o("debt24", y)) / (C.v("cash", y) + C.o("sti", y) + C.o("undrawn", y)), "x"),
    "S1.2-10-1": E(lambda C, y: tax_rate(C, y) - tax_rate(C, y - 1), "pp", grade=g_tax_drop),
    "S1.2-11-1": E(lambda C, y: C.cover("cfo", "cl", y), "x"),
    "S1.2-11-2": E(lambda C, y: (C.o("lossAcc", y), C.need_any(y, "lossAcc", "lossPossible"))[0] / abs(C.v("ebit", y)) * 100, "%",
                   grade=g_two(lambda C, y: C.o("lossAcc", y) / abs(C.v("ebit", y)) * 100, lambda C, y: C.o("lossPossible", y) / C.eqd(y) * 100, (10, 10), (30, 30))),
    "S1.3-02-3": E(lambda C, y: C.o("supFin", y) / (C.v("ap", y) + C.o("supFin", y)) * 100, "%", grade=g_zero_green(10, 25)),
    "S1.3-03-3": E(lambda C, y: C.v("invFG", y) / C.v("inv", y) * 100, "pp", "D", base=["invFG"]),
    "S1.3-05-2": E(lambda C, y: C.v("acqRev", y) / C.v("rev", y) * 100, "%"),
    "S1.3-07-3": E(lambda C, y: C.v("finRec", y) / C.v("rev", y) * 100, "%"),
    "S1.3-09-3": E(lambda C, y: (C.debt(y) - C.v("cash", y) - C.o("sti", y)) / (C.v("ebit", y) + C.v("da", y)), "x",
                   grade=g_ebitda_neg(2.5, 4.0, lambda C, y: C.v("ebit", y) + C.v("da", y))),
    "S1.3-11-2": E(lambda C, y: C.v("warranty", y) / C.v("rev", y) * 100, "%", "REL", base=["warranty"],
                   fb=lambda C, y: ((C.v("accrued", y) / C.v("rev", y)) / (C.v("accrued", y - 1) / C.v("rev", y - 1)) - 1) * 100, fb_unit="%chg",
                   fb_limits=("Change ≥ −10%", "Change ≥ −25%", "Change < −25%"),
                   fb_text="warranty accrual not disclosed: accrued liabilities ÷ revenues, relative change (column R)"),
    "S1.4-01-2": E(lambda C, y: C.v("arAllow", y) / (C.v("ar", y) + C.v("arAllow", y)) * 100, "%chg", "REL", base=["arAllow"], grade=g_allowance,
                   fb=lambda C, y: C.pc("ar", y) - C.pc("rev", y), fb_unit="pts", fb_limits=("≤ +5 pts", "≤ +15 pts", "> +15 pts"),
                   fb_text="allowance not disclosed: % change in receivables − % change in revenues (column R)"),
    "S1.4-01-3": E(lambda C, y: C.q("rev", y) / C.v("rev", y) * 100, "pp", "D"),
    "S1.4-04-1": E(lambda C, y: C.pc("ppeg", y) - C.pc("rev", y), "pts", base=["ppeg", "rev"]),
    "S1.4-10-2": TX("New government investigations, subpoenas, consent orders or fines (legal proceedings, Item 3, 8-K)"),
    "S1.4-10-3": GATE("ctrl"),
    "S1.4-11-2": E(lambda C, y: C.v("guarantees", y) / C.eqd(y) * 100, "%"),
    "S1.4-12-3": E(lambda C, y: C.pdiv(C.v("eqMethodInc", y), "pretax", y) * 100, "%"),
    "S1.5-01-1": E(lambda C, y: C.v("contractAssets", y) / C.v("rev", y) * 365, "days", "D", base=["contractAssets"]),
    "S1.5-06-2": E(lambda C, y: C.pc("sga", y) - C.pc("gp", y), "pts", base=["sga", "gp"]),
    "S1.5-12-3": E(lambda C, y: abs(C.v("othnonop", y)) / abs(C.v("ebit", y)) * 100, "%"),
    # ---------------- Consumer & Retail ----------------
    "S2.1-01-1": TX("Comparable-sales growth and store count (MD&A)"),
    "S2.1-01-2": TX("Gift-card breakage income"),
    "S2.1-03-2": TX("Vendor allowances netted against cost of sales"),
    "S2.1-03-3": E(lambda C, y: C.v("ap", y) / C.v("cogs", y) * 365, "days", "D", base=["ap"], grade=g_payables),
    "S2.1-04-2": TX("Selling square footage (operating data)"),
    "S2.1-09-1": E(lambda C, y: (C.debt(y) + C.v("leaseLiab", y)) / (C.v("ebit", y) + C.v("da", y) + C.v("leaseCost", y)), "x",
                   grade=g_ebitda_neg(3.5, 5.0, lambda C, y: C.v("ebit", y) + C.v("da", y) + C.v("leaseCost", y))),
    "S2.1-11-1": E(lambda C, y: C.pc("leaseLiab", y) - C.pc("rev", y), "pts", base=["leaseLiab", "rev"]),
    "S2.1-11-2": TX("Gains and proceeds on sale-leaseback transactions"),
    "S2.1-12-2": E(lambda C, y: C.pdiv(C.v("gainBiz", y), "pretax", y) * 100, "%"),
    "S2.1-12-3": E(lambda C, y: abs(C.v("extinguish", y)) / abs(C.v("pretax", y)) * 100, "%"),
    "S2.2-01-2": E(lambda C, y: C.v("cl_contract", y) / C.v("rev", y) * 100, "%", "REL", base=["cl_contract"]),
    "S2.2-03-2": TX("Comparable-sales growth (MD&A)"),
    "S2.2-06-1": TX("Fulfilment, shipping and distribution costs (company-specific line)"),
    "S2.2-06-2": TX("Deferred or prepaid advertising and customer-acquisition costs"),
    "S2.3-03-2": E(lambda C, y: ((C.v("accrued", y) / C.v("costs", y)) / (C.v("accrued", y - 1) / C.v("costs", y - 1)) - 1) * 100, "%chg", grade=g_accrued_release),
    "S2.3-05-1": E(lambda C, y: C.v("trademarks", y) / C.v("ta", y) * 100, "%"),
    "S2.3-06-3": E(lambda C, y: C.pdiv(C.v("derivNotHedge", y), "ebit", y) * 100, "%"),
    "S2.3-11-1": E(lambda C, y: nonneg(-C.v("pensionFunded", y)) / C.eqd(y) * 100, "%"),
    "S2.3-12-2": E(lambda C, y: C.pdiv(C.v("pensionReturn", y), "pretax", y) * 100, "%"),
    "S2.4-03-3": E(lambda C, y: C.pc("inv", y) - C.pc("rev", y), "pts", base=["inv", "rev"]),
    "S2.5-02-3": E(lambda C, y: C.v("capex", y) / C.v("cfo", y) * 100, "%", grade=g_capex_cfo),
    "S2.5-04-3": E(lambda C, y: C.pdiv(C.v("gainPPE", y), "ebit", y) * 100, "%"),
    "S2.5-06-1": E(lambda C, y: C.v("ebit", y) / C.v("rev", y) * 100, "pp", "D", grade=g_margin_flat_sales),
    "S2.6-01-2": TX("Loyalty programme liability"),
    "S2.6-04-2": E(lambda C, y: C.v("capInt", y) / (C.v("intexp", y) + C.v("capInt", y)) * 100, "%"),
    # ---------------- Industrial ----------------
    "S3.1-01-2": TX("Net cumulative catch-up adjustments (changes in estimates at completion)"),
    "S3.1-04-3": E(lambda C, y: C.v("cip", y) / C.v("ppeg", y) * 100, "%"),
    "S3.1-06-2": E(lambda C, y: C.v("contractLoss", y) / (C.v("ebit", y) if C.v("ebit", y) > 0 else C.v("rev", y)) * 100, "%"),
    "S3.1-12-3": E(lambda C, y: C.v("envReserve", y), "%", "REL", base=["envReserve"]),
    "S3.2-05-3": E(lambda C, y: C.v("amort", y) / C.avg("intangGrossFin", y) * 100, "%", "REL", base=["amort"]),
    "S3.3-01-3": TX("Revenue from regulatory credits"),
    "S3.3-07-3": TX("Financing receivables 30+ days past due (captive finance)"),
    "S3.3-12-1": E(lambda C, y: nonneg(-C.v("warrantyPre", y)) / C.v("warrantyIssued", y) * 100, "%"),
    "S3.4-03-2": TX("Advances to suppliers and vendors"),
    "S3.4-03-3": E(lambda C, y: C.v("accrued", y) / C.v("costs", y) * 100, "%", "REL", base=["accrued"], grade=g_accrued_release),
    "S3.4-06-1": E(lambda C, y: (C.v("rev", y) - C.v("ebit", y)) / C.v("rev", y) * 100, "pp", "D"),
    "S3.4-12-1": E(lambda C, y: C.debt(y) / C.v("cfo", y) if C.v("cfo", y) > 0 else 0.0, "x", grade=g_debt_ocf),
    "S3.5-03-2": E(lambda C, y: nonneg(C.v("lifoReserve", y - 1) - C.v("lifoReserve", y)) / C.v("cogs", y) * 100, "%", grade=g_lifo),
    "S3.6-12-2": TX("Multiemployer plans in critical status and withdrawal liability"),
    # ---------------- Healthcare ----------------
    "S4.1-01-1": TX("Accrued rebates, chargebacks and returns reserves"),
    "S4.1-01-2": TX("Revenue from favourable changes in prior-period sales deductions"),
    "S4.1-01-3": E(lambda C, y: C.v("largestLinePct", y) * 100, "%"),
    "S4.1-03-3": TX("Inventory capitalised before regulatory approval"),
    "S4.1-05-2": E(lambda C, y: C.v("iprd", y) / C.v("ta", y) * 100, "%"),
    "S4.1-10-2": TX("Complete response letters, clinical holds, warning letters, recalls, import alerts"),
    "S4.1-11-2": TX("Liability related to the sale of future royalties"),
    "S4.1-12-2": E(lambda C, y: C.v("iprdExp", y) / (C.v("rnd", y)) * 100, "%"),
    "S4.1-12-3": TX("Collaboration, licence and milestone revenue (disaggregation note)"),
    "S4.2-02-1": E(lambda C, y: abs(C.v("cfo", y)) / (C.v("cash", y) + C.o("sti", y)) * 100 if C.v("cfo", y) < 0 else 0.0, "%", grade=g_burn(30, 60)),
    "S4.2-02-3": E(lambda C, y: C.noncash_loss(y), "%"),
    "S4.2-06-1": E(lambda C, y: C.pc("rnd", y), "%", base=["rnd"], grade=g_rnd_runway),
    "S4.2-07-1": TX("Accrued clinical trial and research costs; number of active trials"),
    "S4.2-07-2": E(lambda C, y: C.pc_sum(["otherAssetsCur", "otherAssetsNon"], y) - C.pc("rev", y), "pts", base=["rev"]),
    "S4.2-07-3": E(lambda C, y: C.pc("tl", y) - C.pc("ta", y), "pts", base=["tl", "ta"]),
    "S4.2-08-2": E(lambda C, y: (C.o("stockNew", y) + C.o("stockAcq", y), C.need_any(y, "stockNew", "stockAcq"))[0] / C.eqd(y) * 100, "%"),
    "S4.2-08-3": E(lambda C, y: C.v("sbc", y) / C.v("opex", y) * 100, "%"),
    "S4.2-09-3": TX("Covenant waivers, amendments or defaults"),
    "S4.2-12-1": E(lambda C, y: abs(C.v("warrantFV", y)) / abs(C.v("ni", y)) * 100, "%"),
    "S4.2-12-3": E(lambda C, y: C.v("cff", y) / abs(C.v("cfo", y)) * 100 if C.v("cfo", y) < 0 else 0.0, "%", grade=g_burn(50, 100)),
    "S4.4-01-1": E(lambda C, y: C.v("ar", y) / C.v("rev", y) * 365, "days", "D", base=["ar"]),
    "S4.4-01-3": TX("Supplemental Medicaid and similar payments"),
    "S4.5-01-1": TX("Risk-adjustment and government premium receivables"),
    "S4.5-06-1": E(lambda C, y: C.v("medCost", y) / C.v("premRev", y) * 100, "pp", "D"),
    "S4.5-07-1": E(lambda C, y: C.v("claimsPayable", y) / C.v("medCost", y) * 365, "days", "D", base=["claimsPayable"]),
    "S4.5-07-2": E(lambda C, y: nonneg(-C.v("priorDev", y)) / C.v("medCost", y) * 100, "%"),
    # ---------------- Energy & Natural Resources ----------------
    "S5.1-01-3": TX("Joint-interest receivables"),
    "S5.1-03-3": E(lambda C, y: C.v("accruedCapex", y) / C.v("ogCapex", y) * 100, "%"),
    "S5.1-04-1": TX("Production volumes in barrels of oil equivalent (operating data)"),
    "S5.1-04-2": TX("Average realised price per barrel (operating data)"),
    "S5.1-05-1": TX("Reserve quantities (supplemental oil & gas disclosures)"),
    "S5.1-05-2": TX("Proved undeveloped and total proved reserves"),
    "S5.1-05-3": TX("Net revisions of previous reserve estimates"),
    "S5.1-09-1": E(lambda C, y: C.v("stdMeasure", y) / C.debt(y), "x"),
    "S5.1-11-1": E(lambda C, y: abs(C.v("deriv", y)) / abs(C.v("ebit", y)) * 100, "%"),
    "S5.1-12-1": E(lambda C, y: C.v("aro", y) / C.v("ppe", y) * 100, "%"),
    "S5.1-12-2": E(lambda C, y: C.v("aroRev", y) / C.v("aro", y - 1) * 100, "%"),
    "S5.2-05-3": E(lambda C, y: C.o("impair", y) / C.v("ppe", y) * 100, "%", grade=g_pressure_rev),
    "S5.3-02-2": E(lambda C, y: C.v("eqMethodDist", y) / C.v("eqMethodInc", y), "x"),
    "S5.3-11-3": E(lambda C, y: C.v("vie", y) / C.eqd(y) * 100, "%"),
    "S5.4-01-3": TX("Alternative revenue programme revenue"),
    "S5.4-02-2": E(lambda C, y: C.pdiv(C.v("afudc", y), "ni", y) * 100, "%"),
    "S5.4-03-3": TX("Under-recovered fuel and purchased-power costs"),
    "S5.4-05-1": E(lambda C, y: C.v("regAssets", y) / C.v("ta", y) * 100, "pp", "D"),
    "S5.4-12-2": E(lambda C, y: C.v("decomTrust", y) / C.v("aro", y), "x"),
    "S5.5-06-3": TX("Government grants and incentive income"),
    "S5.5-10-1": E(lambda C, y: abs(C.v("taxCredits", y)) / abs(C.v("pretax", y)) * 100, "%"),
    "S5.6-01-2": TX("Mark-to-market adjustments on provisionally priced sales"),
    "S5.6-03-2": E(lambda C, y: C.v("invWriteDown", y) / C.v("cogs", y) * 100, "%"),
    "S5.6-04-3": TX("Deferred stripping and mine development costs"),
    "S5.6-12-2": TX("Reclamation trust assets and reclamation obligations"),
    # ---------------- Financials ----------------
    "S6.1-01-1": TX("Average interest-earning assets (MD&A average balance table)"),
    "S6.1-01-2": E(lambda C, y: C.pc("loans", y, check=False), "%"),
    "S6.1-01-3": TX("Average interest-earning assets (MD&A average balance table)"),
    "S6.1-02-1": E(lambda C, y: C.pdiv((C.o("secGains", y) + C.o("gainBiz", y), C.need_any(y, "secGains", "gainBiz"))[0], "pretax", y) * 100, "%"),
    "S6.1-02-2": E(lambda C, y: C.pdiv(nonneg(-C.v("provision", y)), "pretax", y) * 100, "%", grade=g_provision_release),
    "S6.1-02-3": E(lambda C, y: (C.v("ni", y) / C.avg("ta", y) - C.v("ni", y - 1) / C.avg("ta", y - 1)) * 100, "pp", grade=g_roa),
    "S6.1-03-1": E(lambda C, y: C.v("allowance", y) / C.v("nonaccrual", y) * 100 if C.o("nonaccrual", y) else _green_why("No non-accrual loans"), "%", grade=g_alloc_nonaccrual),
    "S6.1-03-2": E(lambda C, y: C.v("provision", y) / C.v("nco", y), "x"),
    "S6.1-03-3": E(lambda C, y: (C.o("pastDue", y) + C.v("nonaccrual", y)) / C.v("loans", y) * 100, "pp", "D"),
    "S6.1-04-1": TX("Loan modifications to borrowers in financial difficulty"),
    "S6.1-04-2": E(lambda C, y: C.v("allowance", y) / C.v("loans", y) * 100, "%", "REL", base=["allowance"]),
    "S6.1-04-3": TX("Commercial real estate loans and total risk-based capital"),
    "S6.1-05-1": E(lambda C, y: C.v("level3", y) / C.v("ta", y) * 100, "%"),
    "S6.1-05-2": E(lambda C, y: (C.o("afsLoss", y) + C.o("htmLoss", y), C.need_any(y, "afsLoss", "htmLoss"))[0] / C.tce(y) * 100, "%"),
    "S6.1-05-3": E(lambda C, y: (C.o("goodwill", y) + C.o("intang", y)) / C.eqd(y) * 100, "%"),
    "S6.1-06-1": E(lambda C, y: (C.v("cet1", y) - C.v("cet1Well", y)) * 100, "pp"),
    "S6.1-06-2": E(lambda C, y: C.tce(y) / (C.v("ta", y) - C.o("goodwill", y) - C.o("intang", y)) * 100, "%"),
    "S6.1-06-3": E(lambda C, y: (C.o("div", y) + C.o("buyb", y)) / C.v("ni", y) * 100, "%", grade=g_payout_ni),
    "S6.1-07-1": TX("Uninsured deposits"),
    "S6.1-07-2": E(lambda C, y: (C.o("stb", y) + C.o("fhlb", y) + C.o("repo", y)) / (C.v("deposits", y) + C.o("stb", y) + C.o("fhlb", y) + C.o("repo", y)) * 100, "%"),
    "S6.1-07-3": E(lambda C, y: C.pc("loans", y) - C.pc("deposits", y), "pts", base=["loans", "deposits"]),
    "S6.1-08-1": TX("Net interest income sensitivity to a ±200 bp shock"),
    "S6.1-08-2": E(lambda C, y: (C.o("afs10", y) + C.o("htm10", y), C.need_any(y, "afs10", "htm10"))[0] / (C.o("afs", y) + C.o("htm", y)) * 100, "%"),
    "S6.1-08-3": TX("Securities transferred from AFS to HTM"),
    "S6.1-09-1": E(lambda C, y: C.v("nonIntExp", y) / (C.v("nii", y) + C.v("nonIntInc", y)) * 100, "pp", "D"),
    "S6.1-09-2": E(lambda C, y: C.pc("nonIntExp", y) - C.pc_sum(["nii", "nonIntInc"], y), "pts", base=["nonIntExp"]),
    "S6.1-09-3": E(lambda C, y: (C.o("integration", y) + C.o("restr", y), C.need_any(y, "integration", "restr"))[0] / C.v("nonIntExp", y) * 100, "%"),
    "S6.1-10-1": E(lambda C, y: C.v("sbc", y) / (C.v("nii", y) + C.v("nonIntInc", y) - C.v("nonIntExp", y)) * 100, "%"),
    "S6.1-11-1": TX("Unfunded loan commitments and unused credit lines"),
    "S6.1-12-2": TX("Formal agreements, consent orders, MOUs or capital restrictions (Supervision and Regulation)"),
    "S6.2-01-3": TX("Payment-in-kind interest income"),
    "S6.2-02-3": E(lambda C, y: abs(C.v("deriv", y)) / abs(C.v("pretax", y)) * 100, "%"),
    "S6.2-03-1": E(lambda C, y: C.v("nco", y) / C.avg("loans", y) * 100, "pp", "D"),
    "S6.2-03-2": E(lambda C, y: C.v("allowance", y) / C.v("nco", y), "yrs"),
    "S6.2-05-2": E(lambda C, y: C.v("nav", y), "%", "REL"),
    "S6.2-06-1": E(lambda C, y: (C.v("eqTotal", y) - C.o("goodwill", y) - C.o("intang", y)) / C.v("ta", y) * 100, "%"),
    "S6.2-06-2": TX("Senior securities representing indebtedness (BDC asset coverage)"),
    "S6.2-06-3": E(lambda C, y: C.v("nii_bdc", y) / C.v("divDeclared", y), "x"),
    "S6.2-07-1": E(lambda C, y: C.v("debt12", y) / (C.v("cash", y) + C.o("undrawn", y)), "x"),
    "S6.2-07-3": E(lambda C, y: C.v("ta", y) / C.eqd(y), "x", grade=g_leverage),  # rule 5.19 label; g_leverage: equity ≤ 0 → Red
    "S6.2-11-1": TX("Loans sold or securitised and serviced for others"),
    "S6.3-01-1": TX("Performance fees and incentive allocations"),
    "S6.3-01-2": TX("Assets under management (operating data)"),
    "S6.3-01-3": TX("Principal transactions and trading revenue"),
    "S6.3-03-1": TX("Margin loans and customer receivables"),
    "S6.3-03-2": TX("Investments in sponsored funds"),
    "S6.3-03-3": TX("Unfunded commitments to invest in funds"),
    "S6.3-04-1": E(lambda C, y: C.v("otherAssets", y) / C.v("ta", y) * 100, "%"),
    "S6.3-04-2": TX("Clawback liabilities and accrued performance allocations"),
    "S6.3-04-3": TX("Accrued performance allocations"),
    "S6.3-06-1": TX("Broker-dealer net capital and minimum required"),
    "S6.3-07-1": E(lambda C, y: (C.o("repo", y) + C.o("stb", y), C.need_any(y, "repo", "stb"))[0] / C.v("tl", y) * 100, "%"),
    "S6.3-08-1": TX("Average daily Value-at-Risk"),
    "S6.3-09-1": E(lambda C, y: C.v("comp", y) / C.v("rev", y) * 100, "pp", "D", grade=g_within(2, 5)),
    "S6.4-01-1": E(lambda C, y: C.v("premWritten", y) / C.v("premEarned", y), "x", grade=g_range(0.95, 1.15, 0.85, 1.30)),
    "S6.4-01-2": E(lambda C, y: C.v("premRec", y) / C.v("premWritten", y) * 365, "days", "D", base=["premRec"]),
    "S6.4-01-3": E(lambda C, y: C.v("invGainsIns", y) / C.v("rev", y) * 100, "%"),
    "S6.4-02-1": E(lambda C, y: C.pdiv(C.v("pretax", y) - C.v("netInvInc", y), "pretax", y) * 100, "%", grade=g_underwriting),
    "S6.4-03-1": TX("Fixed maturities rated below investment grade"),
    "S6.4-03-2": E(lambda C, y: C.v("reinsRec", y) / C.eqd(y) * 100, "%"),
    "S6.4-03-3": TX("Recoverable from the largest reinsurer"),
    "S6.4-04-1": E(lambda C, y: C.v("priorDev", y) / C.v("lossReserves", y) * 100, "%", grade=g_prior_dev),
    "S6.4-04-2": E(lambda C, y: (C.v("losses", y) + C.v("dacAmort", y) + C.o("uwExp", y)) / C.v("premEarned", y) * 100, "%"),
    "S6.4-04-3": E(lambda C, y: C.pc("lossReserves", y) - C.pc("premEarned", y), "pts", base=["lossReserves", "premEarned"]),
    "S6.4-05-1": TX("Other invested assets and total invested assets"),
    "S6.4-06-1": E(lambda C, y: C.v("premWritten", y) / C.eqd(y), "x"),
    "S6.4-06-2": E(lambda C, y: C.v("lossReserves", y) / C.eqd(y), "x"),
    "S6.4-06-3": E(lambda C, y: C.debt(y) / (C.debt(y) + C.v("eq", y)) * 100, "%"),
    "S6.4-07-1": E(lambda C, y: (C.v("cash", y) + C.o("sti", y)) / C.v("lossReserves", y) * 100, "%"),
    "S6.4-08-1": TX("Fair-value fall for a +100 bp shock"),
    "S6.4-08-2": E(lambda C, y: C.v("eqSec", y) / C.eqd(y) * 100, "%"),
    "S6.4-09-1": E(lambda C, y: (C.v("dacAmort", y) + C.o("uwExp", y)) / C.v("premEarned", y) * 100, "pp", "D", grade=g_within(1, 3)),
    "S6.4-09-2": E(lambda C, y: C.v("dac", y) / C.v("premEarned", y) * 100, "%", "REL", base=["dac"]),
    "S6.5-01-2": TX("Net investment yield and average crediting rate"),
    "S6.5-01-3": E(lambda C, y: C.pc("fpb", y) - C.pc("premEarned", y), "pts", base=["fpb", "premEarned"]),
    "S6.5-03-1": TX("Commercial mortgage loans 90+ days past due"),
    "S6.5-03-3": TX("Private placements, structured securities and loans"),
    "S6.5-04-1": TX("Net effect of actuarial assumption updates"),
    "S6.5-04-2": E(lambda C, y: C.v("dacAmort", y) / C.avg("dac", y) * 100, "%", "REL", base=["dacAmort"]),
    "S6.5-06-1": E(lambda C, y: C.v("eq", y) / (C.v("ta", y) - C.o("sepAccounts", y)) * 100, "%"),
    "S6.5-06-3": TX("Net amount at risk on guaranteed minimum benefits"),
    "S6.5-07-1": E(lambda C, y: C.v("fhlb", y) / C.eqd(y) * 100, "%"),
    "S6.5-07-2": E(lambda C, y: (C.v("cash", y) + C.o("sti", y)) / C.v("policyBal", y) * 100, "%"),
    "S6.5-11-1": TX("Reinsurance recoverables from affiliated or offshore reinsurers"),
    # ---------------- Real Estate ----------------
    "S7.1-01-1": TX("Same-property pool size (MD&A)"),
    "S7.1-01-2": E(lambda C, y: abs(C.v("slRent", y)) / C.v("rentRev", y) * 100, "%"),
    "S7.1-01-3": TX("Lease termination fees"),
    "S7.1-02-1": E(lambda C, y: C.v("cfo", y) / (C.v("ni", y) + C.v("da", y) + C.o("reImpair", y) - C.o("reGains", y)), "x"),
    "S7.1-02-2": TX("FFO to AFFO reconciliation (MD&A)"),
    "S7.1-02-3": E(lambda C, y: (C.v("divCommon", y) + C.o("ncDist", y)) / C.v("cfo", y) * 100, "%"),
    "S7.1-03-1": TX("Leased / occupied percentage (operating data)"),
    "S7.1-03-2": TX("Annualised base rent expiring in 24 months"),
    "S7.1-03-3": TX("Annualised base rent from top ten tenants"),
    "S7.1-04-1": TX("Recurring capex, tenant improvements and leasing commissions"),
    "S7.1-04-2": E(lambda C, y: C.v("da", y) / C.avg("reGross", y) * 100, "%", "REL", base=["da"]),
    "S7.1-04-3": E(lambda C, y: C.v("capInt", y) / (C.v("intexp", y) + C.v("capInt", y)) * 100, "%"),
    "S7.1-05-1": TX("Same-property NOI change"),
    "S7.1-05-2": E(lambda C, y: C.v("reImpair", y) / C.v("reGross", y) * 100, "%"),
    "S7.1-05-3": E(lambda C, y: C.v("reHFS", y) / C.v("reNet", y) * 100, "%"),
    "S7.1-06-1": E(lambda C, y: (C.v("rentRev", y) - C.v("propOpex", y)) / C.v("rentRev", y) * 100, "pp", "D"),
    "S7.1-06-2": E(lambda C, y: C.v("ga", y) / C.v("rev", y) * 100, "%"),
    "S7.1-06-3": E(lambda C, y: C.pc("propOpex", y) - C.pc("rentRev", y), "pts", base=["propOpex", "rentRev"]),
    "S7.1-07-1": E(lambda C, y: C.v("slRec", y) / C.v("ta", y) * 100, "%"),
    "S7.1-07-2": E(lambda C, y: C.v("ar", y) / C.v("rev", y) * 365, "days", "D", base=["ar"]),
    "S7.1-07-3": E(lambda C, y: C.v("otherAssets", y) / C.v("ta", y) * 100, "%"),
    "S7.1-08-1": TX("Operating-partnership units outstanding"),
    "S7.1-08-2": E(lambda C, y: C.v("sharesIssued", y) / C.v("sharesOut", y - 1) * 100, "%"),
    "S7.1-09-1": E(lambda C, y: (C.debt(y) - C.v("cash", y)) / C.ebitdare(y), "x"),
    "S7.1-09-2": TX("Scheduled principal payments and preferred dividends"),
    "S7.1-10-1": E(lambda C, y: C.v("div", y) / C.v("reitTaxable", y) * 100, "%"),
    "S7.1-10-2": TX("Investments in taxable REIT subsidiaries"),
    "S7.1-11-1": E(lambda C, y: C.v("eqMethodInv", y) / C.v("ta", y) * 100, "%"),
    "S7.1-11-2": TX("Pro-rata share of joint-venture debt"),
    "S7.1-11-3": TX("Distributions from unconsolidated entities in excess of earnings"),
    "S7.1-12-2": E(lambda C, y: C.cover_vals(nonneg(-C.v("extinguish", y)), C.v("intexp", y)) * 100, "%"),
    "S7.1-12-3": TX("Acquisition, litigation, severance and other non-recurring expenses"),
    "S7.2-01-2": TX("Other property and non-rental income"),
    "S7.2-01-3": TX("Same-property NOI and revenue growth"),
    "S7.2-03-2": TX("Provision for doubtful accounts and tenant write-offs"),
    "S7.2-03-3": TX("Cash rent spread on new and renewed leases (MD&A leasing table)"),
    "S7.2-04-3": E(lambda C, y: (C.o("cip", y) + C.o("landDev", y), C.need_any(y, "cip", "landDev"))[0] / C.v("reGross", y) * 100, "%"),
    "S7.2-05-2": E(lambda C, y: C.pdiv(C.v("reGains", y), "ni", y) * 100, "%"),
    "S7.2-09-3": TX("Variable-rate debt not hedged"),
    "S7.3-03-3": TX("Weighted-average remaining lease term"),
    "S7.3-09-2": E(lambda C, y: C.v("securedDebt", y) / C.v("ta", y) * 100, "%"),
    "S7.4-06-2": TX("Fees to external manager or advisor"),
    "S7.4-10-3": E(lambda C, y: tax_rate(C, y), "%"),
    "S7.5-02-3": E(lambda C, y: (C.v("nii", y) - C.v("opex", y)) / C.v("divCommon", y) * 100, "%"),
    "S7.5-04-1": TX("Amortisation of premiums on mortgage securities"),
    "S7.5-04-2": E(lambda C, y: C.v("foreclosed", y) / C.v("ta", y) * 100, "%"),
    "S7.5-05-3": E(lambda C, y: C.v("msr", y) / C.eqd(y) * 100, "%"),
    "S7.5-07-1": E(lambda C, y: (C.v("eq", y) - C.o("pref", y)) / C.v("sharesOut", y), "%", "REL"),
    "S7.5-09-1": E(lambda C, y: (C.v("repo", y) + C.o("otherBorrow", y)) / C.eqd(y), "x"),
    "S7.5-09-2": TX("Repurchase agreements maturing within 30 days"),
    "S7.5-09-3": TX("Unencumbered securities"),
    "S7.6-01-1": TX("Backlog dollar value (operating data)"),
    "S7.6-01-2": TX("Cancelled and gross orders (operating data)"),
    "S7.6-03-1": TX("Land and lots inventory (inventory note)"),
    "S7.6-03-2": TX("Completed unsold homes and homes closed"),
    "S7.6-04-1": TX("Interest capitalised in inventory"),
    "S7.6-05-1": TX("Inventory impairments and land option write-offs"),
    "S7.6-05-2": TX("Land option deposits and pre-acquisition costs"),
    "S7.6-06-1": TX("Home sales revenue, interest and impairments in cost of sales"),
    "S7.6-09-1": E(lambda C, y: C.debt(y) / (C.debt(y) + C.v("eq", y)) * 100, "%"),
    "S7.6-11-1": TX("Land under option and purchase contracts"),
    "S7.6-11-2": E(lambda C, y: C.v("mlhfs", y) / C.eqd(y) * 100, "%"),
    # ---------------- Communication & Media ----------------
    "S8.1-03-1": TX("Cash additions to content assets and content amortisation"),
    "S8.1-03-2": TX("Content amortisation and content assets, net"),
    "S8.1-03-3": TX("Content and programming obligations"),
    "S8.1-06-3": TX("Content impairments and write-downs"),
    "S8.1-07-3": TX("Content assets, net"),
    "S8.2-03-1": E(lambda C, y: C.v("capsw", y) / (C.v("rnd", y) + C.v("capsw", y)) * 100, "%"),
    "S8.3-01-2": E(lambda C, y: C.v("finRecNet", y) / C.v("rev", y) * 100, "%"),
    "S8.3-05-1": E(lambda C, y: C.v("licences", y) / C.v("ta", y) * 100, "%"),
    "S8.3-06-3": E(lambda C, y: C.v("contractCost", y) / C.v("rev", y) * 100, "%", "REL", base=["contractCost"]),
    "S8.4-03-1": TX("Programming costs and video revenue (segment detail)"),
    "S8.5-03-2": E(lambda C, y: (C.v("ap", y) - C.v("ar", y)) / C.v("cash", y) * 100, "%", grade=g_media_float),
}
