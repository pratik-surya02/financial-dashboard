"""Evaluators for the formulas that are new or rewritten in RedFlag_Industry_Map_final.xlsx (v5 workbook).

Keyed by the first flag ID that uses each formula in the v5 workbook. Formulas whose text did not change keep their
evaluator in formulas.py (matched by formula text, see engine.SPEC_OF). Every formula below is written exactly as the
Flag Library row says; the column R fallback is applied where the row states one (rule 5.15).
"""
from .formulas import E, TX, band, nonneg  # noqa: F401
from .inputs import Missing


def _green(why):
    from .engine import NothingToCover  # noqa: PLC0415
    raise NothingToCover(why)


def _na(name, y):
    raise Missing(name, y, "na")


def _pct(C, name, y):
    a, b = C.v(name, y), C.v(name, y - 1)
    if b == 0:
        raise Missing(name, y, "nm")
    return (a / b - 1) * 100


# ---- column R fallbacks and special cases --------------------------------------------------------------
def interest_reliance(C, y):
    """Interest Income Reliance: interest income ÷ pre-tax income; pre-tax ≤ 0 → general loss-year treatment (5.17)."""
    return C.pdiv(C.v("intinc", y), "pretax", y) * 100


def take_rate(C, y):
    return C.v("payRev", y) / C.v("payVol", y) * 100


def cfo_ex_funds(C, y):
    cfo = C.v("cfo", y) - C.o("settleChg", y)
    return C.pdiv(cfo, "ni", y)


def settle_swing(C, y):
    return abs(C.o("settleChg", y)) / abs(C.v("cfo", y)) * 100


def settle_gap(C, y):
    try:
        a, o = C.v("settleAssets", y), C.v("settleObl", y)
    except Missing as m:
        if m.reason in ("text", "notfound", "na") and not C.r.appeared_recently("settleAssets"):
            _na("settleAssets", y)  # holds no customer or settlement funds → Not applicable (column R)
        raise
    if o == 0:
        _na("settleObl", y)
    return a / o


def tx_loss_rate(C, y):
    return C.v("txLoss", y) / C.v("payRev", y) * 100


def hw_loss(C, y):
    rev, cost = C.v("hwRev", y), C.v("hwCost", y)
    if rev >= cost:
        _green("No hardware loss")
    return (cost - rev) / C.v("gp", y) * 100


def proc_squeeze(C, y):
    try:
        return _pct(C, "procCost", y) - _pct(C, "payRev", y)
    except Missing:
        return _pct(C, "cogs", y) - _pct(C, "rev", y)  # 'Total basis' (column R)


def noa_ex_funds(C, y):
    def noa(k):
        return ((C.v("ta", k) - C.v("cash", k) - C.o("sti", k) - C.o("settleAssets", k))
                - (C.v("tl", k) - C.debt(k) - C.o("settleObl", k)))
    return (noa(y) - noa(y - 1)) / C.avg("ta", y) * 100


def merchant_lending(C, y):
    loans = C.o("merchLoans", y)
    if loans == 0:
        _green("No loans or advances held")
    return loans / C.eqd(y) * 100


def crypto_share(C, y):
    try:
        g = C.v("cryptoGain", y)
    except Missing as m:
        if not C.r.appeared_recently("cryptoGain"):
            _na("cryptoGain", y)
        raise m
    pt = C.v("pretax", y)
    if pt == 0:
        raise Missing("pretax", y, "nm")
    return abs(g) / abs(pt) * 100


def int_cost_growth(C, y):
    i1, i0, r1, r0 = C.o("intexp", y), C.o("intexp", y - 1), C.v("rev", y), C.v("rev", y - 1)
    if i1 < 0.01 * r1 and i0 < 0.01 * r0:
        _green("Interest cost immaterial")
    return _pct(C, "intexp", y) - _pct(C, "ebit", y)


def g_int_cost(val, C, y):
    if C.v("ebit", y) <= 0 or C.v("ebit", y - 1) <= 0:
        return "R" if C.o("intexp", y) > C.o("intexp", y - 1) else "Y"
    return None


def int_cost_value(C, y):
    if C.v("ebit", y) <= 0 or C.v("ebit", y - 1) <= 0:  # column R: graded by the grader, value shown is the interest change
        return _pct(C, "intexp", y)
    return int_cost_growth(C, y)


def distributions_cfo(C, y):
    return (C.o("divCommon", y) + C.o("ncDist", y)) / C.v("cfo", y) * 100


def cfo_debt(C, y):
    d = C.debt(y)
    if d == 0:
        _green("Nothing to cover")
    return C.v("cfo", y) / d * 100


def om_growth(C, y):
    return _pct(C, "utilOM", y) - _pct(C, "rev", y)


def payout_ni(C, y):
    pay = C.o("divCommon", y) + C.o("buyb", y)
    ni = C.v("ni", y)
    if ni <= 0:
        if pay == 0:
            _green("No payout while net income ≤ 0")
        return pay / C.v("rev", y) * 100  # graded Red by the grader (column R)
    return pay / ni * 100


def g_payout_ni5(val, C, y):
    if C.v("ni", y) <= 0:
        return "R"
    return None


def loan_sale_share(C, y):
    return (C.o("loanSaleGain", y) + C.o("loanFV", y), C.need_any(y, "loanSaleGain", "loanFV"))[0] / C.v("rev", y) * 100


def ffo(C, y):
    return C.v("ni", y) + C.v("da", y) + C.o("reImpair", y) - C.o("reGains", y)


def ffo_payout(C, y):
    f = ffo(C, y)
    d = C.v("divCommon", y)
    if f <= 0:
        if d > 0:
            return d / abs(f) * 100 if f else d / C.v("rev", y) * 100  # column R: FFO ≤ 0 with a dividend → Red (g_ffo)
        _green("No dividend paid")
    return d / f * 100


def g_ffo(val, C, y):
    if ffo(C, y) <= 0:
        return "R"
    return None


# ---- BDC (S6.6) -----------------------------------------------------------------------------------------
def nii(C, y):
    v = C.v("netInvInc", y)
    if v <= 0:
        from .engine import LossYear  # noqa: PLC0415
        raise LossYear(0.0, v)
    return v


def realised_gains_share(C, y):
    return nonneg(C.v("bdcRealised", y)) / nii(C, y) * 100


def realised_losses_share(C, y):
    return nonneg(-C.v("bdcRealised", y)) / nii(C, y) * 100


def total_return_shortfall(C, y):
    return (C.v("bdcOps", y) - C.v("netInvInc", y)) / nii(C, y) * 100


def credit_loss_rate(C, y):
    loss = nonneg(-C.v("bdcRealised", y)) + nonneg(-C.v("bdcUnreal", y))
    if loss == 0:
        _green("No net losses")
    return loss / C.avg("invFV", y) * 100


def nonacc_mark(C, y):
    c = C.o("nonaccCost", y)
    if c == 0:
        _green("No non-accruals")
    return C.v("nonaccFV", y) / c * 100


def unsecured_share(C, y):
    d = C.v("debtPrin", y)
    if d == 0:
        _green("Nothing to cover")
    return C.o("unsecNotes", y) / d * 100


def unfunded_liq(C, y):
    u = C.o("unfundedComm", y)
    if u == 0:
        _green("Nothing to cover")
    return u / (C.v("cash", y) + C.o("undrawn", y))


def facility_headroom(C, y):
    cap = C.o("facCommitted", y)
    if cap == 0:
        _na("facCommitted", y)
    return C.v("undrawn", y) / cap * 100


def net_spread(C, y):
    def sp(k):
        cost = C.v("intexp", k) / C.avg("debtPrin", k) * 100
        try:
            yld = C.v("waYield", k)
            yld = yld * 100 if yld < 1 else yld
        except Missing:
            yld = C.v("intinc", k) / C.avg("invCost", k) * 100  # 'Computed yield' (column R)
        return yld - cost
    return sp(y) - sp(y - 1)


def opex_ratio(C, y):
    return (C.v("bdcExp", y) - C.o("intexp", y) - C.o("incFee", y)) / C.avg("ta", y) * 100


def fee_load(C, y):
    return (C.v("baseFee", y) + C.o("incFee", y)) / C.v("bdcTII", y) * 100


def waiver_dep(C, y):
    return C.o("feeWaiver", y) / nii(C, y) * 100


def nav_issue(C, y):
    eff = C.o("navIssueEff", y)
    if eff == 0:
        _green("No issuance")
    return eff / C.v("nav", y - 1) * 100


def excise_load(C, y):
    return C.o("exciseTax", y) / nii(C, y) * 100


S5 = {
    "S1.2-12-2": E(interest_reliance, "%"),  # Interest Income Reliance (first ID using the v5 formula; see SPEC_OF)
    "S1.2-02-3": E(lambda C, y: C.v("dwcRaw", y) / C.v("cfo", y) * 100, "%"),  # Working-Capital Cash Drag
    "S1.6-01-1": E(take_rate, "%", "REL", base=["payRev"]),
    "S1.6-01-2": TX("Changes in principal-versus-agent (gross vs net) revenue presentation and their revenue effect"),
    "S1.6-02-1": E(cfo_ex_funds, "x"),
    "S1.6-02-3": E(settle_swing, "%"),
    "S1.6-03-1": E(settle_gap, "x"),
    "S1.6-03-3": E(tx_loss_rate, "pp", "D"),
    "S1.6-04-1": E(lambda C, y: _pct(C, "capsw", y) - _pct(C, "rev", y), "pts", base=["capsw"]),
    "S1.6-04-3": E(hw_loss, "%"),
    "S1.6-06-1": E(proc_squeeze, "pts"),
    "S1.6-07-3": E(noa_ex_funds, "%"),
    "S1.6-09-3": E(merchant_lending, "%"),
    "S1.6-11-2": TX("Sponsor-bank, issuing-bank and card-network events (enforcement, terminations, network fines)"),
    "S1.6-12-1": E(lambda C, y: C.pdiv(C.v("floatInt", y), "pretax", y) * 100, "%"),
    "S1.6-12-3": E(crypto_share, "%"),
    "S2.1-12-3": E(int_cost_value, "pts", base=["intexp"], grade=g_int_cost),
    "S5.3-08-3": E(distributions_cfo, "%"),
    "S5.3-09-1": E(cfo_debt, "%"),
    "S5.4-06-3": E(om_growth, "pts", base=["utilOM"]),
    "S5.4-08-3": E(payout_ni, "%", grade=g_payout_ni5),
    "S6.2-01-3": E(loan_sale_share, "%"),
    "S6.6-01-2": E(lambda C, y: C.v("bdcFees", y) / C.v("bdcTII", y) * 100, "%"),
    "S6.6-01-3": E(realised_gains_share, "%"),
    "S6.6-02-2": E(realised_losses_share, "%"),
    "S6.6-02-3": E(total_return_shortfall, "%"),
    "S6.6-03-1": E(lambda C, y: C.o("nonaccCost", y) / C.v("invCost", y) * 100, "%"),
    "S6.6-03-2": E(credit_loss_rate, "%"),
    "S6.6-03-3": E(lambda C, y: C.v("top10FV", y) / C.v("invFV", y) * 100, "%"),
    "S6.6-04-1": E(lambda C, y: C.v("firstLienFV", y) / C.v("invFV", y) * 100, "pp", "D"),
    "S6.6-04-2": E(lambda C, y: C.v("juniorFV", y) / C.v("invFV", y) * 100, "%"),
    "S6.6-04-3": E(lambda C, y: C.v("fundings", y) / C.avg("invFV", y) * 100, "%"),
    "S6.6-05-2": E(lambda C, y: C.v("invFV", y) / C.v("invCost", y) * 100, "pp", "D"),
    "S6.6-05-3": E(nonacc_mark, "%"),
    "S6.6-06-2": E(lambda C, y: C.v("debtPrin", y) / C.v("eq", y), "x"),
    "S6.6-06-3": E(unsecured_share, "%"),
    "S6.6-07-2": E(unfunded_liq, "x"),
    "S6.6-07-3": E(facility_headroom, "%"),
    "S6.6-08-3": E(net_spread, "pp"),
    "S6.6-09-1": E(opex_ratio, "%"),
    "S6.6-09-2": E(fee_load, "%"),
    "S6.6-09-3": E(waiver_dep, "%"),
    "S6.6-10-1": E(nav_issue, "%"),
    "S6.6-10-3": TX("Mergers with affiliated funds run by the same manager and their effect on NAV per share"),
    "S6.6-12-1": E(excise_load, "%"),
    "S7.1-02-2": E(ffo_payout, "%", grade=g_ffo),
}


# ---- rule 1.9: the extra conditions after "or" / "while" in a Red or Green cell -------------------------
def g_nonop(val, C, y):
    """Non-Operating Income Reliance. Red: > 25%, or profit made with an operating loss."""
    if C.v("pretax", y) > 0 and C.v("ebit", y) < 0:
        return "R"
    return None


def nonop_ratio(C, y):
    return C.pdiv(C.v("nonop", y), "pretax", y) * 100  # signed, as the formula is written; loss years → rule 5.17


def g_problem_loans(val, C, y):
    """Allowance Ratio Drift: Green if ≥ −5% or problem loans fell as much; Red if < −15% while problem loans rose or flat."""
    try:
        pr = lambda k: C.v("nonaccrual", k) / C.v("loans", k)  # noqa: E731
        p_chg = (pr(y) / pr(y - 1) - 1) * 100 if pr(y - 1) else 0.0
    except Missing:
        return None
    if val < -15 and p_chg >= 0:
        return "R"
    if val >= -5 or p_chg <= val:
        return "G"
    return "Y"


def g_provision_cover(val, C, y):
    """Provision Cover of Charge-Offs. Red: < 0.6, or a provision release above 10% of pre-provision profit."""
    prov = C.v("provision", y)
    if prov < 0:
        try:
            ppp = C.v("nii", y) + C.o("nonIntInc", y) - C.v("nonIntExp", y)
            if ppp > 0 and -prov > 0.10 * ppp:
                return "R"
        except Missing:
            pass
    return None


def g_warranty(val, C, y):
    """Warranty Provision Ratio: Green if ≥ −10% or claims paid fell; Red if < −25% while claims paid rose or flat."""
    try:
        paid1, paid0 = abs(C.v("warrantyPaid", y)), abs(C.v("warrantyPaid", y - 1))
    except Missing:
        return None
    if val < -25 and paid1 >= paid0:
        return "R"
    if val >= -10 or paid1 < paid0:
        return "G"
    return "Y"


def g_nonacc_share(val, C, y):
    """Non-Accrual Investments Share. Red: > 4%, or up more than 2 pp vs prior year."""
    try:
        prev = C.o("nonaccCost", y - 1) / C.v("invCost", y - 1) * 100
        if val - prev > 2:
            return "R"
    except Missing:
        pass
    return None


GRADER_BY_NAME = {
    "Non-Operating Income Reliance": (g_nonop, nonop_ratio),
    "Allowance Ratio Drift": (g_problem_loans, None),
    "Provision Cover of Charge-Offs": (g_provision_cover, None),
    "Warranty Provision Ratio": (g_warranty, None),
    "Non-Accrual Investments Share": (g_nonacc_share, None),
}
