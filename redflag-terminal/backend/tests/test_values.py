"""Hand-checked values: the engine's numbers vs. ratios computed independently from Apple's 10-K (FY2023–FY2025).
Annual-only fixture, so each period is a fiscal year and the expected values can be read straight off the 10-K."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_v2 as T
from app import engine
from app.inputs import Resolver

R = Resolver(T.build_facts(quarters=False))
C = engine.Calc(R)
F, I = T.FLOW, T.INST
i = {2023: 2, 2024: 3, 2025: 4}
v = lambda d, k, y: d[k][i[y]]

def run(fid, y):
    f = next(x for x in engine.FLAGS if x['id'] == fid)
    return engine.evaluate(f, C, [y], {})['years'][y]

y = 2025
rev, cfo, ni, capex, sbc = v(F, 'RevenueFromContractWithCustomerExcludingAssessedTax', y), v(F, 'NetCashProvidedByUsedInOperatingActivities', y), v(F, 'NetIncomeLoss', y), v(F, 'PaymentsToAcquirePropertyPlantAndEquipment', y), v(F, 'ShareBasedCompensation', y)
ta, ta0 = v(I, 'Assets', y), v(I, 'Assets', 2024)
ca, cl, re_, ebit, eq, tl = v(I, 'AssetsCurrent', y), v(I, 'LiabilitiesCurrent', y), v(I, 'RetainedEarningsAccumulatedDeficit', y), v(F, 'OperatingIncomeLoss', y), v(I, 'StockholdersEquity', y), v(I, 'Liabilities', y)
debt = v(I, 'LongTermDebtCurrent', y) + v(I, 'LongTermDebtNoncurrent', y) + v(I, 'CommercialPaper', y)
dso = lambda yy: v(I, 'AccountsReceivableNetCurrent', yy) / v(F, 'RevenueFromContractWithCustomerExcludingAssessedTax', yy) * 365
dio = lambda yy: v(I, 'InventoryNet', yy) / v(F, 'CostOfGoodsAndServicesSold', yy) * 365
gm = lambda yy: v(F, 'GrossProfit', yy) / v(F, 'RevenueFromContractWithCustomerExcludingAssessedTax', yy) * 100
etr = lambda yy: v(F, 'IncomeTaxExpenseBenefit', yy) / v(F, 'IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest', yy) * 100

# independent Beneish M-score (standard definitions; securities omitted from AQI as in the library formula)
t, p = y, 2024
def g(d, k, yy): return v(d, k, yy)
DSRI = (g(I, 'AccountsReceivableNetCurrent', t) / g(F, 'RevenueFromContractWithCustomerExcludingAssessedTax', t)) / (g(I, 'AccountsReceivableNetCurrent', p) / g(F, 'RevenueFromContractWithCustomerExcludingAssessedTax', p))
GMI = gm(p) / gm(t)
AQI = (1 - (g(I, 'AssetsCurrent', t) + g(I, 'PropertyPlantAndEquipmentNet', t)) / g(I, 'Assets', t)) / (1 - (g(I, 'AssetsCurrent', p) + g(I, 'PropertyPlantAndEquipmentNet', p)) / g(I, 'Assets', p))
SGI = g(F, 'RevenueFromContractWithCustomerExcludingAssessedTax', t) / g(F, 'RevenueFromContractWithCustomerExcludingAssessedTax', p)
da = lambda yy: g(F, 'DepreciationDepletionAndAmortization', yy); ppe = lambda yy: g(I, 'PropertyPlantAndEquipmentNet', yy)
DEPI = (da(p) / (da(p) + ppe(p))) / (da(t) / (da(t) + ppe(t)))
sga = lambda yy: g(F, 'SellingGeneralAndAdministrativeExpense', yy) / g(F, 'RevenueFromContractWithCustomerExcludingAssessedTax', yy)
SGAI = sga(t) / sga(p)
TATA = (g(F, 'NetIncomeLoss', t) - g(F, 'NetCashProvidedByUsedInOperatingActivities', t)) / g(I, 'Assets', t)
lev = lambda yy: (g(I, 'LiabilitiesCurrent', yy) + g(I, 'LongTermDebtNoncurrent', yy)) / g(I, 'Assets', yy)
LVGI = lev(t) / lev(p)
M = -4.84 + 0.920 * DSRI + 0.528 * GMI + 0.404 * AQI + 0.892 * SGI + 0.115 * DEPI - 0.172 * SGAI + 4.679 * TATA - 0.327 * LVGI

CASES = [
    ('S1.3-02-1', 'Operating cash flow ÷ net income', cfo / ni, 'x'),
    ('S1.1-02-3', 'FCF after stock pay ÷ revenue', (cfo - capex - sbc) / rev * 100, '%'),
    ('S1.3-01-1', 'DSO change (days)', dso(2025) - dso(2024), 'days'),
    ('S1.3-03-1', 'Inventory days change', dio(2025) - dio(2024), 'days'),
    ('S1.3-06-1', 'Gross margin change (pp)', gm(2025) - gm(2024), 'pp'),
    ('S1.3-08-3', 'Payout ÷ FCF', (v(F, 'PaymentsForRepurchaseOfCommonStock', y) + v(F, 'PaymentsOfDividends', y)) / (cfo - capex) * 100, '%'),
    ('S1.3-08-2', 'Diluted share change', (T.SHARES['WeightedAverageNumberOfDilutedSharesOutstanding'][4] / T.SHARES['WeightedAverageNumberOfDilutedSharesOutstanding'][3] - 1) * 100, '%'),
    ('S1.1-08-1', 'Stock pay ÷ revenue', sbc / rev * 100, '%'),
    ('S1.3-04-1', 'Capex ÷ D&A', capex / v(F, 'DepreciationDepletionAndAmortization', y), 'x'),
    ('S1.3-09-3', 'Net debt ÷ EBITDA', (debt - v(I, 'CashAndCashEquivalentsAtCarryingValue', y) - v(I, 'MarketableSecuritiesCurrent', y)) / (ebit + v(F, 'DepreciationDepletionAndAmortization', y)), 'x'),
    ('S1.3-10-1', 'Tax-rate change (pp)', etr(2025) - etr(2024), 'pp'),
    ('S1.3-12-1', 'Non-operating reliance', abs(v(F, 'NonoperatingIncomeExpense', y)) / v(F, 'IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest', y) * 100, '%'),
    ('S1.3-07-2', 'Sloan accruals', (ni - cfo) / ((ta + ta0) / 2) * 100, '%'),
    ('S1.3-09-1', "Altman Z''", 6.56 * (ca - cl) / ta + 3.26 * re_ / ta + 6.72 * ebit / ta + 1.05 * eq / tl, ''),
    ('S1.3-07-1', 'Beneish M-score', M, ''),
]
bad = 0
print(f"{'Flag':<11}{'Check':<34}{'Engine':>12}{'By hand':>12}  Status")
for fid, label, expected, unit in CASES:
    r = run(fid, y)
    got = r.get('value')
    ok = got is not None and abs(got - expected) <= max(1e-6, abs(expected) * 1e-9)
    bad += not ok
    print(f"{fid:<11}{label:<34}{('—' if got is None else f'{got:,.4f}'):>12}{expected:>12,.4f}  {'OK' if ok else 'MISMATCH ' + str(r.get('detail', ''))} [{r['status']}]")
print('\nALL MATCH' if not bad else f'\n{bad} MISMATCH(ES)')
sys.exit(1 if bad else 0)
