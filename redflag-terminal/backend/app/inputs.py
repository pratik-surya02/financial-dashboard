import re
"""INPUT RULES — how every number is obtained (applies to every company; never a rule for one company).
Implements Part B (periods) and Part C (inputs) of the 'How the AI Uses This' sheet; the sheet wins if they differ.

1.  Standard inputs, not single tags: try the tags in order, take the first one with a value for that period.
    If none has a value, use the fallback formula and mark the value "Derived". Only if that fails is it missing.
1a. Reported always wins: the fallback is used ONLY for periods where no tag has a value; derived years are listed.
2.  Right period (Industry Map Step 6 — TTM basis): Year 3 = trailing twelve months to the latest reported quarter-end
    (10-Q or 10-K); Year 2 = TTM 12 months earlier; Year 1 = TTM 24 months earlier. Flows = sum of the last four quarters
    (latest year-to-date + last fiscal year − prior-year year-to-date), from 10-K, 10-Q and 8-K XBRL. Balances = the balance
    at the period end. A single quarter or a year-to-date figure is never used on its own as a year.
3.  Latest version: when a period appears in several filings, the most recent filing's value is used.
4.  Continuing operations: if discontinued operations appear in any year used, income-statement and cash-flow
    figures come from continuing operations for all years.
5.  Totals, never parts: a total is built from parts only when every part is found.
6.  Only audited figures: no company-defined free cash flow, adjusted EBITDA or adjusted earnings.
7.  Checks: if a check fails, every flag using that input is Grey with "Data check failed".
8.  Two kinds of Grey: "Not applicable" only if the item has not appeared in the last five years of filings;
    otherwise "Not found in filing data: [input]".
9.  Small base: growth/change flags are Grey "Starting amount too small" when the starting amount is under 1% of
    revenue (income-statement / cash-flow items) or 1% of total assets (balance-sheet items).
10. Match by meaning: a differently named tag may be used only where its check passes.
"""
import re
from dataclasses import dataclass, field
from datetime import date, timedelta



def _d(s):
    return date.fromisoformat(s)


@dataclass
class Input:
    name: str
    label: str
    kind: str  # "flow" (period) or "instant" (balance)
    scope: str  # "IS", "CF" or "BS" — used by the small-base rule
    tags: list
    unit: str = "USD"
    fallback: object = None  # fn(res, y) -> (value, [parts]) or None
    fallback_text: str = ""
    untagged: bool = False  # only available from filing text / notes (no standard XBRL tag)
    residual: bool = False  # fallback is a residual (rule C3: labelled 'Derived (residual)')
    fallback2: object = None  # residual fallback tried only when the parts-based fallback fails (rule C3)
    fallback2_text: str = ""


INPUTS = {}


def inp(name, label, kind, scope, tags, **kw):
    INPUTS[name] = Input(name, label, kind, scope, list(tags), **kw)


# ---------------------------------------------------------------- standard inputs (user's rule list) ----
inp("rev", "Revenue", "flow", "IS", ["RevenuesNetOfInterestExpense", "RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet"],
    fallback=lambda r, y: r.sum_lines(y), fallback_text="sum of revenue line items")
inp("cogs", "Cost of revenue", "flow", "IS", ["CostOfGoodsAndServicesSold", "CostOfRevenue"],
    fallback=lambda r, y: r.combo(y, ["rev", "-gp"]), fallback_text="revenue − gross profit",
    fallback2=lambda r, y: r.combo(y, ["costs", "-da?", "-sga?", "-rnd?"], allow_na=True), fallback2_text="cost base: total costs and expenses − D&A − SG&A − R&D (rule C13)")
inp("gp", "Gross profit", "flow", "IS", ["GrossProfit"], fallback=lambda r, y: r.combo(y, ["rev", "-cogs"]), fallback_text="revenue − cost of revenue")
inp("sga", "SG&A", "flow", "IS", ["SellingGeneralAndAdministrativeExpense"],
    fallback=lambda r, y: r.combo(y, ["sm?", "ga"]), fallback_text="selling & marketing + G&A; G&A alone if no selling line (rule C13)")
inp("sm", "Selling & marketing expense", "flow", "IS", ["SellingAndMarketingExpense"],
    fallback=lambda r, y: r.combo(y, ["sga"], allow_na=False), fallback_text="Combined line: SG&A (rule C4)")
inp("ga", "General & administrative expense", "flow", "IS", ["GeneralAndAdministrativeExpense"])
inp("rnd", "R&D expense", "flow", "IS", ["ResearchAndDevelopmentExpense", "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost"],
    fallback=lambda r, y: r.company_line(y, "rnd", r"technology|product development|research"), fallback_text="Company tag: technology / product development line (rule C1)")
inp("ebit", "Operating income", "flow", "IS", ["OperatingIncomeLoss"],
    fallback=lambda r, y: r.combo(y, ["pretax", "intexp?", "-intinc?", "-invGains?", "-eqMethodInc?"]),
    fallback_text="pre-tax income + interest expense − interest income − investment gains − equity-method income (Tag Map)", residual=True)
inp("intexp", "Interest expense", "flow", "IS", ["InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt", "InterestAndDebtExpense",
                                                  "InterestExpenseOperating"],
    fallback=lambda r, y: r.combo(y, ["intPaid"], allow_na=False), fallback_text="cash interest paid (supplemental cash-flow disclosure)")
inp("intPaid", "Interest paid (cash)", "flow", "CF", ["InterestPaidNet", "InterestPaid"])
inp("intinc", "Interest income", "flow", "IS", ["InvestmentIncomeInterest", "InterestIncomeOther", "InvestmentIncomeInterestAndDividend"])
inp("pretax", "Pre-tax income (continuing)", "flow", "IS", [
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"],
    fallback=lambda r, y: r.combo(y, ["ni", "tax"], allow_na=False), fallback_text="net income + income tax expense (Tag Map)")
inp("tax", "Income tax expense", "flow", "IS", ["IncomeTaxExpenseBenefit"])
inp("nonop", "Non-operating income (expense)", "flow", "IS", ["NonoperatingIncomeExpense"],
    fallback=lambda r, y: r.combo(y, ["pretax", "-ebit"], allow_na=False), fallback_text="pre-tax income − operating income (Tag Map)", residual=True)
inp("othnonop", "Other non-operating income (expense)", "flow", "IS", ["OtherNonoperatingIncomeExpense"])
inp("ni", "Net income (continuing)", "flow", "IS", ["NetIncomeLoss"])  # tags switch to continuing basis when needed
inp("dil", "Diluted weighted-average shares", "flow", "IS", ["WeightedAverageNumberOfDilutedSharesOutstanding",
                                                            "WeightedAverageNumberOfShareOutstandingBasicAndDiluted"], unit="shares",
    fallback=lambda r, y: r.combo(y, ["basicShares"], allow_na=False), fallback_text="basic weighted-average shares (no diluted count reported: no dilution)")
inp("basicShares", "Basic weighted-average shares", "flow", "IS", ["WeightedAverageNumberOfSharesOutstandingBasic"], unit="shares")
inp("eps", "Diluted EPS", "flow", "IS", ["EarningsPerShareDiluted"], unit="USD/shares")
inp("cfo", "Operating cash flow (continuing)", "flow", "CF", ["NetCashProvidedByUsedInOperatingActivities"])
inp("capex", "Capex (gross)", "flow", "CF", ["PaymentsToAcquirePropertyPlantAndEquipment"])
inp("da", "Depreciation & amortisation", "flow", "CF", ["DepreciationDepletionAndAmortization", "DepreciationAmortizationAndAccretionNet", "DepreciationAndAmortization"],
    fallback=lambda r, y: r.combo(y, ["dep", "amort"], allow_na=True), fallback_text="depreciation + amortisation (both required)")
inp("dep", "Depreciation of PP&E", "flow", "CF", ["Depreciation"])
inp("amort", "Amortisation of intangibles", "flow", "IS", ["AmortizationOfIntangibleAssets"])
inp("inv", "Inventory, net", "instant", "BS", ["InventoryNet"],
    fallback=lambda r, y: r.combo(y, ["invFG", "invWIP", "invRM"], allow_na=True), fallback_text="finished goods + work in process + raw materials")
inp("invFG", "Finished goods", "instant", "BS", ["InventoryFinishedGoodsNetOfReserves", "InventoryFinishedGoods"])
inp("invWIP", "Work in process", "instant", "BS", ["InventoryWorkInProcessNetOfReserves", "InventoryWorkInProcess"])
inp("invRM", "Raw materials (incl. components)", "instant", "BS", ["InventoryRawMaterialsNetOfReserves", "InventoryRawMaterials", "InventoryRawMaterialsAndSuppliesNetOfReserves"])
inp("intang", "Intangible assets excl. goodwill", "instant", "BS", ["IntangibleAssetsNetExcludingGoodwill"],
    fallback=lambda r, y: r.combo(y, ["intangFin", "intangIndef"], allow_na=True), fallback_text="finite-lived + indefinite-lived")
inp("intangFin", "Finite-lived intangibles, net", "instant", "BS", ["FiniteLivedIntangibleAssetsNet"])
inp("intangIndef", "Indefinite-lived intangibles", "instant", "BS", ["IndefiniteLivedIntangibleAssetsExcludingGoodwill"])
inp("ta", "Total assets", "instant", "BS", ["Assets"])
inp("tl", "Total liabilities", "instant", "BS", ["Liabilities"],
    fallback=lambda r, y: r.combo(y, ["lse", "-eqTotal", "-tempEq?"]), fallback_text="liabilities & equity − total equity − temporary equity", residual=True)
inp("lse", "Total liabilities & equity", "instant", "BS", ["LiabilitiesAndStockholdersEquity"])
inp("eq", "Stockholders' equity (parent)", "instant", "BS", ["StockholdersEquity"])
inp("eqTotal", "Total equity incl. NCI", "instant", "BS", ["StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest", "StockholdersEquity"])
inp("tempEq", "Temporary / mezzanine equity", "instant", "BS", ["TemporaryEquityCarryingAmountIncludingPortionAttributableToNoncontrollingInterests",
                                                                  "TemporaryEquityCarryingAmountAttributableToParent", "RedeemableNoncontrollingInterestEquityCarryingAmount"])

# ---------------------------------------------------------------- balance sheet & cash flow ----
inp("cash", "Cash and cash equivalents", "instant", "BS", ["CashAndCashEquivalentsAtCarryingValue", "Cash", "CashAndDueFromBanks"])
inp("sti", "Short-term investments", "instant", "BS", ["ShortTermInvestments", "MarketableSecuritiesCurrent", "AvailableForSaleSecuritiesDebtSecuritiesCurrent"])
inp("ar", "Accounts receivable, net", "instant", "BS", ["AccountsReceivableNetCurrent", "ReceivablesNetCurrent", "AccountsReceivableNet"])
inp("arAllow", "Allowance for credit losses (receivables)", "instant", "BS", ["AccountsReceivableAllowanceForCreditLossCurrent", "AllowanceForDoubtfulAccountsReceivableCurrent"])
inp("ca", "Total current assets", "instant", "BS", ["AssetsCurrent"])
inp("cl", "Total current liabilities", "instant", "BS", ["LiabilitiesCurrent"])
inp("ap", "Accounts payable", "instant", "BS", ["AccountsPayableCurrent", "AccountsPayableTradeCurrent"],
    fallback=lambda r, y: r.combo(y, ["apAccrued"], allow_na=False), fallback_text="Combined line: accounts payable and accrued liabilities (rule C4)")
inp("accrued", "Accrued liabilities, current", "instant", "BS", ["AccruedLiabilitiesCurrent", "OtherAccruedLiabilitiesCurrent"],
    fallback=lambda r, y: r.combo(y, ["apAccrued"], allow_na=False), fallback_text="Combined line: accounts payable and accrued liabilities (rule C4)")
inp("apAccrued", "Accounts payable and accrued liabilities (combined line)", "instant", "BS", ["AccountsPayableAndAccruedLiabilitiesCurrent"])
inp("accDep", "Accumulated depreciation", "instant", "BS", ["AccumulatedDepreciationDepletionAndAmortizationPropertyPlantAndEquipment",
                                                              "PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetAccumulatedDepreciationAndAmortization"])
inp("ppe", "PP&E, net", "instant", "BS", ["PropertyPlantAndEquipmentNet", "PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetAfterAccumulatedDepreciationAndAmortization"])
inp("ppeg", "PP&E, gross", "instant", "BS", ["PropertyPlantAndEquipmentGross", "PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetBeforeAccumulatedDepreciationAndAmortization"],
    fallback=lambda r, y: r.combo(y, ["ppe", "accDep"], allow_na=False), fallback_text="PP&E, net + accumulated depreciation (Tag Map)")
inp("cip", "Construction in progress", "instant", "BS", ["ConstructionInProgressGross"])
inp("goodwill", "Goodwill", "instant", "BS", ["Goodwill"])
inp("intangGrossFin", "Finite-lived intangibles, gross", "instant", "BS", ["FiniteLivedIntangibleAssetsGross"])
inp("re", "Retained earnings", "instant", "BS", ["RetainedEarningsAccumulatedDeficit"])
inp("ltd", "Long-term debt (total, incl. current)", "instant", "BS", ["LongTermDebt", "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities",
                                                                    "DebtLongtermAndShorttermCombinedAmount", "DebtInstrumentCarryingAmount",
                                                                    "LongTermDebtAndFinanceLeaseObligations", "SeniorLongTermNotes", "DebtAndCapitalLeaseObligations"],
    fallback=lambda r, y: r.combo(y, ["ltdNon", "ltdCur?"], allow_na=True), fallback_text="non-current + current long-term debt",
    fallback2=lambda r, y: r.company_line(y, "ltd", r"long[- ]term debt|total debt|borrowings", need_word=None, prefer=r"total|consolidated"),
    fallback2_text="Company tag: the company's own long-term debt line (rule C1)")
inp("ltdCur", "Long-term debt, current", "instant", "BS", ["LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent"])
inp("ltdNon", "Long-term debt, non-current", "instant", "BS", ["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations",
                                                             "LongTermDebtAndFinanceLeasesObligationsNoncurrent", "OtherLongTermDebtNoncurrent",
                                                             "LongTermNotesPayable", "SeniorNotesNoncurrent"])
inp("stb", "Short-term borrowings / commercial paper", "instant", "BS", ["ShortTermBorrowings", "CommercialPaper", "DebtCurrent"])
inp("cl_contract", "Contract liabilities (deferred revenue), total", "instant", "BS", ["ContractWithCustomerLiability"],
    fallback=lambda r, y: r.combo(y, ["clc", "clnc"], allow_na=True), fallback_text="current + non-current contract liabilities")
inp("clc", "Contract liabilities, current", "instant", "BS", ["ContractWithCustomerLiabilityCurrent", "DeferredRevenueCurrent"])
inp("clnc", "Contract liabilities, non-current", "instant", "BS", ["ContractWithCustomerLiabilityNoncurrent", "DeferredRevenueNoncurrent"])
inp("contractAssets", "Contract assets", "instant", "BS", ["ContractWithCustomerAssetNetCurrent", "ContractWithCustomerAssetNet"])
inp("rpo", "Remaining performance obligations", "instant", "BS", ["RevenueRemainingPerformanceObligation", "RevenueRemainingPerformanceObligationExpectedTimingOfSatisfactionAmount"])
inp("dcl", "Increase in contract liabilities (cash flow)", "flow", "CF", ["IncreaseDecreaseInContractWithCustomerLiability", "IncreaseDecreaseInDeferredRevenue"],
    fallback=lambda r, y: r.delta("cl_contract", y), fallback_text="change in the contract-liability balance over the twelve months")
inp("dwcRaw", "Cash used by changes in operating assets & liabilities", "flow", "CF", ["IncreaseDecreaseInOperatingCapital"],
    fallback=lambda r, y: r.sum_increase_decrease(y), fallback_text="sum of every IncreaseDecreaseIn… line on the cash flow statement (rule C16 signs)",
    fallback2=lambda r, y: r.combo(y, ["ni", "da", "sbc", "-cfo"]), fallback2_text="net income + D&A + stock pay − operating cash flow")
inp("sbc", "Share-based compensation", "flow", "CF", ["ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"])
inp("buyb", "Share repurchases", "flow", "CF", ["PaymentsForRepurchaseOfCommonStock"])
inp("div", "Dividends paid", "flow", "CF", ["PaymentsOfDividends", "PaymentsOfDividendsCommonStock"])
inp("acq", "Acquisitions, net of cash", "flow", "CF", ["PaymentsToAcquireBusinessesNetOfCashAcquired"])
inp("cff", "Net cash from financing", "flow", "CF", ["NetCashProvidedByUsedInFinancingActivities"])
inp("capsw", "Capitalised software development", "flow", "CF", ["PaymentsToDevelopSoftware", "PaymentsForSoftware", "PaymentsToAcquireSoftware"])
inp("opex", "Total operating expenses", "flow", "IS", ["OperatingExpenses", "CostsAndExpenses"])
inp("costs", "Total costs and expenses", "flow", "IS", ["CostsAndExpenses"], fallback=lambda r, y: r.combo(y, ["rev", "-ebit"]), fallback_text="revenue − operating income", residual=True)
inp("restr", "Restructuring charges", "flow", "IS", ["RestructuringCharges", "RestructuringCosts", "RestructuringCostsAndAssetImpairmentCharges"])
inp("impair", "Asset impairment charges", "flow", "IS", ["AssetImpairmentCharges", "ImpairmentOfLongLivedAssetsHeldForUse"])
inp("gwImpair", "Goodwill impairment", "flow", "IS", ["GoodwillImpairmentLoss"])
inp("leaseCost", "Operating lease cost", "flow", "IS", ["OperatingLeaseCost"])
inp("leaseLiab", "Operating lease liabilities (total)", "instant", "BS", ["OperatingLeaseLiability"],
    fallback=lambda r, y: r.combo(y, ["leaseLiabCur", "leaseLiabNon"], allow_na=True), fallback_text="current + non-current lease liabilities")
inp("leaseLiabCur", "Operating lease liabilities, current", "instant", "BS", ["OperatingLeaseLiabilityCurrent"])
inp("leaseLiabNon", "Operating lease liabilities, non-current", "instant", "BS", ["OperatingLeaseLiabilityNoncurrent"])
inp("adv", "Advertising expense", "flow", "IS", ["AdvertisingExpense", "MarketingAndAdvertisingExpense"])
inp("contingentChg", "Change in fair value of contingent consideration", "flow", "IS", ["BusinessCombinationContingentConsiderationArrangementsChangeInAmountOfContingentConsiderationLiability1"])
inp("vaChg", "Change in DTA valuation allowance", "flow", "IS", ["ValuationAllowanceDeferredTaxAssetChangeInAmount"])
inp("relParty", "Related-party transactions", "flow", "IS", ["RelatedPartyTransactionAmountsOfTransaction", "RelatedPartyTransactionExpensesFromTransactionsWithRelatedParty"])
inp("invGains", "Gains (losses) on investments", "flow", "IS", ["GainLossOnInvestments", "EquitySecuritiesFvNiGainLoss", "MarketableSecuritiesRealizedGainLossExcludingOtherThanTemporaryImpairments"])
inp("fx", "FX transaction gain (loss)", "flow", "IS", ["ForeignCurrencyTransactionGainLossBeforeTax"])
inp("convNotes", "Convertible notes principal", "instant", "BS", ["ConvertibleNotesPayable", "ConvertibleDebtNoncurrent", "ConvertibleLongTermNotesPayable"])
inp("debt12", "Debt maturing in 12 months", "instant", "BS", ["LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths"])
inp("debt24", "Debt maturing in year two", "instant", "BS", ["LongTermDebtMaturitiesRepaymentsOfPrincipalInYearTwo"])
inp("undrawn", "Undrawn committed credit facilities", "instant", "BS", ["LineOfCreditFacilityRemainingBorrowingCapacity"])
inp("po12", "Purchase obligations due in 12 months", "instant", "BS", ["UnrecordedUnconditionalPurchaseObligationDueWithinOneYear", "PurchaseObligationDueInNextTwelveMonths"])
inp("lossAcc", "Loss contingency accrual", "instant", "BS", ["LossContingencyAccrualAtCarryingValue"])
inp("lossPossible", "Reasonably possible loss above accrual", "instant", "BS", ["LossContingencyEstimateOfPossibleLoss", "LossContingencyRangeOfPossibleLossMaximum"])
inp("supFin", "Supplier finance programme obligations", "instant", "BS", ["SupplierFinanceProgramObligation"])
inp("acqRev", "Revenue of acquired businesses", "flow", "IS", ["BusinessCombinationRevenueOfAcquireeSinceAcquisitionDateActual"])
inp("finRec", "Financing receivables (gross)", "instant", "BS", ["FinancingReceivableExcludingAccruedInterestBeforeAllowanceForCreditLoss"])
inp("finRecNet", "Financing receivables (net)", "instant", "BS", ["FinancingReceivableExcludingAccruedInterestAfterAllowanceForCreditLoss"])
inp("warranty", "Product warranty accrual", "instant", "BS", ["ProductWarrantyAccrual", "ProductWarrantyAccrualCurrent"])
inp("warrantyIssued", "Warranty provisions (issued)", "flow", "IS", ["ProductWarrantyAccrualWarrantiesIssued"])
inp("warrantyPre", "Changes in pre-existing warranties", "flow", "IS", ["ProductWarrantyAccrualPreexistingIncreaseDecrease"])
inp("refundLiab", "Reserve for sales returns and refunds", "instant", "BS", ["ContractWithCustomerRefundLiabilityCurrent", "ContractWithCustomerRefundLiability",
                                                                          "ContractWithCustomerRefundLiabilityNoncurrent", "SalesReturnsAndAllowancesGoods"])
inp("invReserve", "Excess & obsolete inventory reserve", "instant", "BS", ["InventoryValuationReserves"])
inp("invGross", "Inventory, gross", "instant", "BS", ["InventoryGross"], fallback=lambda r, y: r.combo(y, ["inv", "invReserve"]), fallback_text="inventory, net + reserve")
inp("guarantees", "Maximum exposure under guarantees", "instant", "BS", ["GuaranteeObligationsMaximumExposure"])
inp("eqMethodInc", "Income from equity-method investments", "flow", "IS", ["IncomeLossFromEquityMethodInvestments"])
inp("eqMethodDist", "Distributions from equity-method investees", "flow", "CF", ["ProceedsFromEquityMethodInvestmentDividendsOrDistributions"])
inp("gainBiz", "Gain on sale of businesses", "flow", "IS", ["GainLossOnSaleOfBusiness", "GainLossOnDispositionOfAssets1"])
inp("gainPPE", "Gain on sale of PP&E", "flow", "IS", ["GainLossOnSaleOfPropertyPlantEquipment"])
inp("extinguish", "Gain (loss) on extinguishment of debt", "flow", "IS", ["GainsLossesOnExtinguishmentOfDebt"])
inp("trademarks", "Indefinite-lived trademarks", "instant", "BS", ["IndefiniteLivedTrademarks"])
inp("derivNotHedge", "Gains on derivatives not designated as hedges", "flow", "IS", ["DerivativeInstrumentsNotDesignatedAsHedgingInstrumentsGainLossNet"])
inp("deriv", "Gain (loss) on derivatives", "flow", "IS", ["DerivativeGainLossOnDerivativeNet"])
inp("pensionFunded", "Funded status of defined-benefit plans", "instant", "BS", ["DefinedBenefitPlanFundedStatusOfPlan"])
inp("pensionReturn", "Expected return on plan assets", "flow", "IS", ["DefinedBenefitPlanExpectedReturnOnPlanAssets"])
inp("capInt", "Interest capitalised", "flow", "IS", ["InterestCostsCapitalized"])
inp("contractLoss", "Provision for losses on contracts", "flow", "IS", ["ProvisionForLossOnContracts"])
inp("envReserve", "Environmental loss accrual", "instant", "BS", ["AccrualForEnvironmentalLossContingencies"])
inp("selfIns", "Accrued insurance and claims", "instant", "BS", ["SelfInsuranceReserve"])
inp("lifoReserve", "LIFO reserve", "instant", "BS", ["InventoryLIFOReserve"])
inp("iprd", "Indefinite-lived in-process R&D", "instant", "BS", ["IndefiniteLivedIntangibleAssetsExcludingGoodwill"])
inp("iprdExp", "Acquired in-process R&D expense", "flow", "IS", ["ResearchAndDevelopmentInProcess"])
inp("otherAssetsCur", "Other assets, current", "instant", "BS", ["OtherAssetsCurrent"])
inp("otherAssetsNon", "Other assets, non-current", "instant", "BS", ["OtherAssetsNoncurrent"])
inp("otherAssets", "Other assets", "instant", "BS", ["OtherAssets", "OtherAssetsNoncurrent"])
inp("stockNew", "Stock issued: new issues", "flow", "CF", ["StockIssuedDuringPeriodValueNewIssues"])
inp("stockAcq", "Stock issued: acquisitions", "flow", "CF", ["StockIssuedDuringPeriodValueAcquisitions"])
inp("warrantFV", "Change in fair value of warrants", "flow", "IS", ["FairValueAdjustmentOfWarrants"])
inp("aro", "Asset retirement obligations", "instant", "BS", ["AssetRetirementObligation", "AssetRetirementObligationsNoncurrent"])
inp("aroRev", "ARO revisions of estimate", "flow", "IS", ["AssetRetirementObligationRevisionOfEstimate"])
inp("vie", "Max exposure to unconsolidated VIEs", "instant", "BS", ["VariableInterestEntityNonconsolidatedMaximumExposureToLossAmount"])
inp("afudc", "AFUDC, equity portion", "flow", "IS", ["AllowanceForFundsUsedDuringConstructionCapitalizedCostOfEquity"])
inp("regAssets", "Regulatory assets", "instant", "BS", ["RegulatoryAssets"],
    fallback=lambda r, y: r.combo(y, ["regAssetsCur", "regAssetsNon"], allow_na=True), fallback_text="current + non-current regulatory assets")
inp("regAssetsCur", "Regulatory assets, current", "instant", "BS", ["RegulatoryAssetsCurrent"])
inp("regAssetsNon", "Regulatory assets, non-current", "instant", "BS", ["RegulatoryAssetsNoncurrent"])
inp("decomTrust", "Nuclear decommissioning trust", "instant", "BS", ["DecommissioningFundInvestmentsFairValue", "DecommissioningFundInvestments"])
inp("taxCredits", "Income tax credits", "flow", "IS", ["IncomeTaxReconciliationTaxCredits"])
inp("invWriteDown", "Inventory write-downs", "flow", "IS", ["InventoryWriteDown"])
inp("stdMeasure", "Standardised measure of oil & gas cash flows", "instant", "BS", ["StandardizedMeasureOfDiscountedFutureNetCashFlowsRelatingToProvedOilAndGasReserves"])
inp("accruedCapex", "Capex accrued in payables", "instant", "BS", ["CapitalExpendituresIncurredButNotYetPaid"])
inp("ogCapex", "Payments for oil & gas properties", "flow", "CF", ["PaymentsToAcquireOilAndGasPropertyAndEquipment"])
inp("licences", "Indefinite-lived licences and franchises", "instant", "BS", ["IndefiniteLivedLicenseAgreements", "IndefiniteLivedFranchiseRights"])
inp("contractCost", "Capitalised costs to obtain contracts", "instant", "BS", ["CapitalizedContractCostNet", "CapitalizedContractCostNetNoncurrent"])
inp("contractCostAmort", "Amortisation of capitalised contract costs", "flow", "IS", ["CapitalizedContractCostAmortization"])
inp("contractCostAdd", "Additions to capitalised costs to obtain contracts", "flow", "IS", ["CapitalizedContractCostAdditions"],
    fallback=lambda r, y: r.combo_delta(y, "contractCost", ["contractCostAmort"]), fallback_text="change in capitalised contract costs + amortisation")
inp("cet1", "CET1 capital ratio", "instant", "BS", ["CommonEquityTierOneCapitalRatio", "CommonEquityTierOneCapitalToRiskWeightedAssets"], unit="pure")
inp("cet1Well", "CET1 well-capitalised minimum", "instant", "BS", ["CommonEquityTierOneCapitalRequiredToBeWellCapitalizedToRiskWeightedAssets",
                                                                  "CommonEquityTierOneCapitalRatioRequiredToBeWellCapitalized"], unit="pure")
inp("level3", "Level 3 assets (fair value)", "instant", "BS", [])  # read from the 10-K XBRL instance (fair-value hierarchy axis)
inp("capIntang", "Payments to acquire intangible assets", "flow", "CF", ["PaymentsToAcquireIntangibleAssets"])
inp("reitTaxable", "REIT taxable income", "flow", "IS", [], untagged=True)  # income taxes note, 10-K only: read from text (rule C9)
# ---- v5 workbook (Payments S1.6, BDC S6.6 and others): items with no standard tag are read from filing text (rule 5.9)
inp("warrantyPaid", "Warranty claims paid (settlements)", "flow", "IS", ["ProductWarrantyAccrualPayments"])
inp("payRev", "Payments (transaction-based) revenue", "flow", "IS", [], untagged=True,
    fallback=lambda r, y: r.combo(y, ["rev"], allow_na=False), fallback_text="Total revenue basis (payments revenue not split out)")
inp("payVol", "Payment volume (TPV / GPV / GTV)", "flow", "IS", [], untagged=True)
inp("procCost", "Transaction and processing costs", "flow", "IS", [], untagged=True)
inp("txLoss", "Transaction and credit losses", "flow", "IS", ["ProvisionForDoubtfulAccounts", "ProvisionForLoanLeaseAndOtherLosses"], untagged=True)
inp("settleAssets", "Settlement assets and funds held for customers", "instant", "BS", [], untagged=True)
inp("settleObl", "Settlement obligations and funds payable to customers", "instant", "BS", [], untagged=True)
inp("settleChg", "Change in settlement and customer-fund balances in operating cash flow", "flow", "CF", [], untagged=True)
inp("hwRev", "Hardware revenue", "flow", "IS", [], untagged=True)
inp("hwCost", "Hardware cost of revenue", "flow", "IS", [], untagged=True)
inp("floatInt", "Interest income on customer funds", "flow", "IS", [], untagged=True,
    fallback=lambda r, y: r.combo(y, ["intinc"], allow_na=False), fallback_text="All interest income")
inp("cryptoGain", "Gains (losses) on crypto and digital assets", "flow", "IS", ["CryptoAssetGainLoss"], untagged=True)
inp("merchLoans", "Loans, merchant cash advances and consumer receivables (net)", "instant", "BS", ["FinancingReceivableExcludingAccruedInterestAfterAllowanceForCreditLoss", "LoansAndLeasesReceivableNetReportedAmount"])
inp("utilOM", "Operations and maintenance expense", "flow", "IS", ["UtilitiesOperatingExpenseMaintenanceAndOperations"],
    fallback=lambda r, y: r.combo(y, ["costs", "-da", "-taxOther?", "-fuel?"], allow_na=True), fallback_text="Derived O&M")
inp("taxOther", "Taxes other than income taxes", "flow", "IS", ["TaxesExcludingIncomeAndExciseTaxes"])
inp("fuel", "Fuel and purchased power", "flow", "IS", ["FuelCosts", "CostOfPurchasedPower", "UtilitiesOperatingExpenseFuelAndPurchasedPower"])
inp("loanSaleGain", "Gains on sale of loans", "flow", "IS", ["GainLossOnSalesOfLoansNet"])
inp("loanFV", "Fair-value changes on loans held at fair value", "flow", "IS", ["FairValueOptionChangesInFairValueGainLoss1"])
inp("bdcTII", "Total investment income", "flow", "IS", ["GrossInvestmentIncomeOperating"], untagged=True)
inp("bdcFees", "Prepayment, amendment, structuring and other fee income", "flow", "IS", ["FeeIncome"], untagged=True)
inp("bdcRealised", "Net realised gains (losses) on investments", "flow", "IS", ["RealizedInvestmentGainsLosses", "DebtAndEquitySecuritiesRealizedGainLoss"], untagged=True)
inp("bdcUnreal", "Net change in unrealised appreciation (depreciation)", "flow", "IS", ["UnrealizedGainLossOnInvestments", "DebtAndEquitySecuritiesUnrealizedGainLoss"], untagged=True)
inp("bdcOps", "Net increase (decrease) in net assets from operations", "flow", "IS", ["NetIncomeLoss"])
inp("invCost", "Total investments at amortised cost", "instant", "BS", ["InvestmentOwnedAtCost"], untagged=True)
inp("invFV", "Total investments at fair value", "instant", "BS", ["InvestmentOwnedAtFairValue"], untagged=True)
inp("nonaccCost", "Investments on non-accrual at amortised cost", "instant", "BS", [], untagged=True)
inp("nonaccFV", "Investments on non-accrual at fair value", "instant", "BS", [], untagged=True)
inp("top10FV", "Fair value of the ten largest portfolio companies", "instant", "BS", [], untagged=True)
inp("firstLienFV", "First-lien senior secured investments at fair value", "instant", "BS", [], untagged=True)
inp("juniorFV", "Second-lien, subordinated and equity investments at fair value", "instant", "BS", [], untagged=True)
inp("fundings", "New investment fundings (gross originations)", "flow", "CF", ["PaymentsToAcquireInvestments"], untagged=True)
inp("debtPrin", "Total debt outstanding (principal)", "instant", "BS", ["DebtInstrumentCarryingAmount", "LongTermDebt"], untagged=True)
inp("unsecNotes", "Unsecured notes outstanding", "instant", "BS", ["UnsecuredDebt", "SeniorNotes"], untagged=True)
inp("unfundedComm", "Unfunded commitments to portfolio companies", "instant", "BS", [], untagged=True)
inp("facCommitted", "Total committed capacity of revolving credit facilities", "instant", "BS", ["LineOfCreditFacilityMaximumBorrowingCapacity"])
inp("waYield", "Weighted-average yield on debt investments at amortised cost", "instant", "BS", [], untagged=True, unit="pure")
inp("bdcExp", "Total expenses", "flow", "IS", ["OperatingExpenses", "CostsAndExpenses"], untagged=True)
inp("baseFee", "Base management fees", "flow", "IS", ["ManagementFeeExpense"], untagged=True)
inp("incFee", "Incentive fees", "flow", "IS", ["IncentiveFeeExpense"], untagged=True)
inp("feeWaiver", "Management and incentive fee waivers", "flow", "IS", ["ManagementFeeWaived"], untagged=True)
inp("navIssueEff", "Per-share NAV effect of share issuance and repurchases", "flow", "IS", [], untagged=True, unit="USD/shares")
inp("exciseTax", "Excise tax expense", "flow", "IS", ["ExciseTaxExpense"], untagged=True)
inp("majorCustPct", "Largest customer, share of revenue", "instant", "IS", [], unit="pure")  # 10-K instance, ASC 280 major customers
inp("largestLinePct", "Largest product line, share of revenue", "instant", "IS", [], unit="pure")  # 10-K revenue table
# banks / specialty finance
inp("nii", "Net interest income", "flow", "IS", ["InterestIncomeExpenseNet", "InterestIncomeExpenseAfterProvisionForLoanLoss"])
inp("nonIntInc", "Non-interest income", "flow", "IS", ["NoninterestIncome"])
inp("nonIntExp", "Non-interest expense", "flow", "IS", ["NoninterestExpense"])
inp("provision", "Provision for credit losses", "flow", "IS", ["ProvisionForLoanLeaseAndOtherLosses", "ProvisionForLoanAndLeaseLosses", "ProvisionForCreditLosses", "CreditLossExpense"])
inp("loans", "Loans, gross", "instant", "BS", ["LoansAndLeasesReceivableNetOfDeferredIncome", "FinancingReceivableExcludingAccruedInterestBeforeAllowanceForCreditLoss", "LoansAndLeasesReceivableGrossCarryingAmount"])
inp("allowance", "Allowance for credit losses on loans", "instant", "BS", ["FinancingReceivableAllowanceForCreditLossExcludingAccruedInterest", "LoansAndLeasesReceivableAllowance", "FinancingReceivableAllowanceForCreditLosses"])
inp("nonaccrual", "Non-accrual loans", "instant", "BS", ["FinancingReceivableExcludingAccruedInterestNonaccrual", "FinancingReceivableRecordedInvestmentNonaccrualStatus",
                                                         "FinancingReceivableExcludingAccruedInterestNonaccrualNoAllowance", "LoansAndLeasesReceivableNonperformingNonaccrualOfInterest"])
inp("nco", "Net charge-offs", "flow", "IS", ["FinancingReceivableAllowanceForCreditLossesWriteOffsNet", "AllowanceForLoanAndLeaseLossesWriteOffsNet",
                                            "FinancingReceivableAllowanceForCreditLossWriteoffNet", "AllowanceForLoanAndLeaseLossWriteOffsNetOfRecoveries"],
    fallback=lambda r, y: r.combo(y, ["ncoGross", "-ncoRec?"], allow_na=False), fallback_text="write-offs − recoveries (allowance roll-forward)")
inp("ncoGross", "Loan write-offs", "flow", "IS", ["FinancingReceivableAllowanceForCreditLossesWriteOffs", "AllowanceForLoanAndLeaseLossesWriteOffs",
                                              "FinancingReceivableAllowanceForCreditLossWriteoff"])
inp("ncoRec", "Recoveries of loans written off", "flow", "IS", ["FinancingReceivableAllowanceForCreditLossesRecovery", "AllowanceForLoanAndLeaseLossRecoveriesOfBadDebts",
                                                           "FinancingReceivableAllowanceForCreditLossRecovery"])
inp("pastDue", "Loans past due", "instant", "BS", ["FinancingReceivableExcludingAccruedInterestPastDue", "FinancingReceivableRecordedInvestmentPastDue"])
inp("deposits", "Total deposits", "instant", "BS", ["Deposits"])
inp("repo", "Securities sold under repurchase agreements", "instant", "BS", ["SecuritiesSoldUnderAgreementsToRepurchase"])
inp("fhlb", "FHLB advances", "instant", "BS", ["AdvancesFromFederalHomeLoanBanks"])
inp("secGains", "Gains on securities sales", "flow", "IS", ["DebtSecuritiesAvailableForSaleRealizedGainLoss", "MarketableSecuritiesRealizedGainLoss", "AvailableForSaleSecuritiesGrossRealizedGainLossNet"])
inp("afsLoss", "Unrealised losses on AFS securities", "instant", "BS", ["AvailableForSaleDebtSecuritiesGrossUnrealizedLoss", "AvailableForSaleSecuritiesGrossUnrealizedLoss",
                                                                     "DebtSecuritiesAvailableForSaleUnrealizedLossPositionAccumulatedLoss",
                                                                     "AvailableForSaleSecuritiesContinuousUnrealizedLossPositionAggregateLosses"])
inp("htmLoss", "Unrecognised losses on HTM securities", "instant", "BS", ["HeldToMaturitySecuritiesUnrecognizedHoldingLoss"])
inp("pref", "Preferred stock", "instant", "BS", ["PreferredStockValue"])
inp("afs10", "AFS securities maturing after 10 years", "instant", "BS", ["AvailableForSaleSecuritiesDebtMaturitiesAfterTenYearsFairValue"])
inp("htm10", "HTM securities maturing after 10 years", "instant", "BS", ["HeldToMaturitySecuritiesDebtMaturitiesAfterTenYearsNetCarryingAmount"])
inp("afs", "AFS debt securities", "instant", "BS", ["AvailableForSaleSecuritiesDebtSecurities"])
inp("htm", "HTM securities", "instant", "BS", ["HeldToMaturitySecurities", "HeldToMaturitySecuritiesAmortizedCostAfterAllowanceForCreditLoss"])
inp("integration", "Merger & integration costs", "flow", "IS", ["BusinessCombinationIntegrationRelatedCosts"])
inp("nav", "Net asset value per share", "instant", "BS", ["NetAssetValuePerShare"], unit="USD/shares")
inp("nii_bdc", "Net investment income", "flow", "IS", ["NetInvestmentIncome"])
inp("divDeclared", "Distributions declared", "flow", "IS", ["DividendsCommonStock", "DividendsCommonStockCash"])
inp("comp", "Compensation and benefits", "flow", "IS", ["LaborAndRelatedExpense"])
# insurance
inp("premEarned", "Net premiums earned", "flow", "IS", ["PremiumsEarnedNet"])
inp("premWritten", "Net premiums written", "flow", "IS", ["PremiumsWrittenNet"])
inp("premRec", "Premiums receivable", "instant", "BS", ["PremiumsReceivableAtCarryingValue"])
inp("invGainsIns", "Realised & unrealised investment gains", "flow", "IS", ["RealizedInvestmentGainsLosses", "GainLossOnInvestments"])
inp("netInvInc", "Net investment income", "flow", "IS", ["NetInvestmentIncome"])
inp("reinsRec", "Reinsurance recoverables", "instant", "BS", ["ReinsuranceRecoverables", "ReinsuranceRecoverablesOnPaidAndUnpaidLosses"])
inp("priorDev", "Prior-year reserve development", "flow", "IS", ["LiabilityForUnpaidClaimsAndClaimsAdjustmentExpenseIncurredClaims2"])
inp("lossReserves", "Net loss and LAE reserves", "instant", "BS", ["LiabilityForClaimsAndClaimsAdjustmentExpense", "LiabilityForUnpaidClaimsAndClaimsAdjustmentExpenseNet"])
inp("losses", "Losses and LAE incurred", "flow", "IS", ["IncurredClaimsPropertyCasualtyAndLiability", "PolicyholderBenefitsAndClaimsIncurredNet", "BenefitsLossesAndExpenses"])
inp("dacAmort", "DAC amortisation", "flow", "IS", ["DeferredPolicyAcquisitionCostAmortizationExpense"])
inp("uwExp", "Other underwriting expenses", "flow", "IS", ["OtherUnderwritingExpense"])
inp("dac", "Deferred policy acquisition costs", "instant", "BS", ["DeferredPolicyAcquisitionCosts"])
inp("eqSec", "Equity securities", "instant", "BS", ["EquitySecuritiesFvNi"])
inp("fpb", "Future policy benefits", "instant", "BS", ["LiabilityForFuturePolicyBenefits"])
inp("sepAccounts", "Separate account assets", "instant", "BS", ["SeparateAccountAssets"])
inp("policyBal", "Policyholder account balances", "instant", "BS", ["PolicyholderContractDeposits", "PolicyholderFunds"])
inp("medCost", "Medical costs", "flow", "IS", ["PolicyholderBenefitsAndClaimsIncurredHealthCare", "BenefitsLossesAndExpenses", "PolicyholderBenefitsAndClaimsIncurredNet"])
inp("premRev", "Premium revenues", "flow", "IS", ["PremiumsEarnedNet", "HealthCareOrganizationPremiumRevenue", "InsurancePremiumsRevenueRecognized"])
inp("claimsPayable", "Medical claims payable", "instant", "BS", ["LiabilityForClaimsAndClaimsAdjustmentExpense", "LiabilityForUnpaidClaimsAndClaimsAdjustmentExpenseNet"])
# real estate
inp("rentRev", "Rental revenue", "flow", "IS", ["OperatingLeaseLeaseIncome", "OperatingLeasesIncomeStatementLeaseRevenue", "RealEstateRevenueNet"])
inp("propOpex", "Property operating expenses", "flow", "IS", ["DirectCostsOfLeasedAndRentedPropertyOrEquipment", "CostOfOtherPropertyOperatingExpense", "OperatingCostsAndExpenses"])
inp("slRent", "Straight-line rent adjustment", "flow", "IS", ["StraightLineRent", "StraightLineRentAdjustments"],
    fallback=lambda r, y: r.company_line(y, "slRent", r"straight[- ]?line", need_word=None), fallback_text="Company tag: straight-line rent line (rule C1)")
inp("slRec", "Straight-line rent receivable", "instant", "BS", ["DeferredRentReceivablesNet"])
inp("reGross", "Real estate at cost", "instant", "BS", ["RealEstateInvestmentPropertyAtCost"])
inp("reNet", "Real estate, net", "instant", "BS", ["RealEstateInvestmentPropertyNet"])
inp("reImpair", "Impairment of real estate", "flow", "IS", ["ImpairmentOfRealEstate"])
inp("reGains", "Gains on sale of real estate", "flow", "IS", ["GainsLossesOnSalesOfInvestmentRealEstate", "GainLossOnSaleOfRealEstateInvestmentProperty"])
inp("reHFS", "Real estate held for sale", "instant", "BS", ["RealEstateHeldforsale"])
inp("eqMethodInv", "Investments in unconsolidated entities", "instant", "BS", ["EquityMethodInvestments"])
inp("landDev", "Land held for development", "instant", "BS", ["LandAvailableForDevelopment", "RealEstateUnderDevelopmentNoncurrent"])
inp("securedDebt", "Mortgage and secured debt", "instant", "BS", ["SecuredDebt", "SecuredLongTermDebt"])
inp("divCommon", "Dividends paid to common holders", "flow", "CF", ["PaymentsOfDividendsCommonStock", "PaymentsOfDividends"])
inp("ncDist", "Distributions to OP-unit / NCI holders", "flow", "CF", ["PaymentsToMinorityShareholders", "PaymentsOfDistributionsToAffiliates"])
inp("sharesOut", "Common shares outstanding", "instant", "BS", ["CommonStockSharesOutstanding"], unit="shares")
inp("sharesIssued", "Shares issued in offerings", "flow", "CF", ["StockIssuedDuringPeriodSharesNewIssues"], unit="shares")
inp("foreclosed", "Real estate owned from foreclosure", "instant", "BS", ["RealEstateAcquiredThroughForeclosure"])
inp("msr", "Mortgage servicing rights", "instant", "BS", ["ServicingAssetAtFairValueAmount"])
inp("mlhfs", "Mortgage loans held for sale", "instant", "BS", ["LoansHeldForSaleMortgages"])
inp("otherBorrow", "Other borrowings", "instant", "BS", ["OtherBorrowings", "OtherLongTermDebt"])

# Discontinued-operations markers and the continuing-basis tags (rule 4)
DISC_TAGS = ["IncomeLossFromDiscontinuedOperationsNetOfTax", "IncomeLossFromDiscontinuedOperationsNetOfTaxAttributableToReportingEntity",
             "DiscontinuedOperationIncomeLossFromDiscontinuedOperationNetOfTax"]
CONTINUING = {
    "ni": (["IncomeLossFromContinuingOperations"], lambda r, y: r.combo(y, ["niTotal", "-discOps"]), "net income − discontinued operations"),
    "cfo": (["NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"], None, ""),
    "eps": (["IncomeLossFromContinuingOperationsPerDilutedShare"], None, ""),
}
inp("niTotal", "Net income (incl. discontinued)", "flow", "IS", ["NetIncomeLoss"])
inp("discOps", "Discontinued operations, net of tax", "flow", "IS", DISC_TAGS)
inp("profitLoss", "Net income incl. NCI", "flow", "IS", ["ProfitLoss"])


# ------------------------------------------------------------------------------------------------ Tag Map ----
# Rule C1: the Flag Library tag first, then the Tag Map sheet's tags for that input, in order. The workbook is the source:
# every Tag Map row below names the input it feeds; its tags are put first in that input's chain (existing extra tags stay
# after them). tests/test_tagmap.py fails if a Tag Map row is not mapped.
TAGMAP_KEYS = {
    "Revenues": "rev", "Cost of revenue": "cogs", "Gross profit": "gp", "Selling and marketing expense": "sm", "SG&A": "sga",
    "Research and development expense": "rnd", "Operating income": "ebit", "Non-operating income (expense)": "nonop",
    "Pre-tax income": "pretax", "Income tax expense": "tax", "Net income": "ni", "Interest expense": "intexp", "Depreciation": "dep",
    "Share-based compensation": "sbc", "Net cash from operating activities": "cfo", "Capital expenditure (gross)": "capex",
    "Payments to acquire intangible assets": "capIntang", "Changes in operating assets and liabilities": "dwcRaw",
    "Increase in contract liabilities": "dcl", "Buybacks": "buyb", "Dividends paid": "div", "Acquired in-process R&D expense": "iprdExp",
    "Acquisitions": "acq", "Accounts receivable, net": "ar", "Allowance for credit losses": "arAllow", "Contract assets": "contractAssets",
    "Contract liabilities": "cl_contract", "Remaining performance obligations": "rpo", "Inventory, net": "inv", "Other assets": "otherAssets",
    "Total assets": "ta", "Total liabilities": "tl", "Stockholders' equity": "eq", "Retained earnings": "re", "Cash and cash equivalents": "cash",
    "Short-term investments": "sti", "Undrawn committed credit facilities": "undrawn", "PP&E, net": "ppe", "PP&E, gross": "ppeg",
    "Construction in progress": "cip", "Goodwill impairment": "gwImpair", "Restructuring and special charges": "restr",
    "Gains (losses) on investments": "invGains", "Foreign currency gains (losses)": "fx", "Equity-method income": "eqMethodInc",
    "Operating lease cost": "leaseCost", "Operating lease liabilities": "leaseLiab", "Pension funded status": "pensionFunded",
    "Litigation accrual / possible loss": "lossAcc", "Guarantees (maximum exposure)": "guarantees", "Valuation allowance change": "vaChg",
    "Contingent consideration change": "contingentChg", "Related-party payments": "relParty", "Diluted weighted-average shares": "dil",
    # rows that cover several inputs or have no tags of their own
    "Current assets / current liabilities": None, "Debt": None, "Debt maturing within 24 months": None, "Goodwill / intangible assets": None,
    "Comparable sales growth": None,
    # v5 rulebook Appendix B rows
    "Stockholdersʼ equity": "eq", "Total debt": None, "Interest income (on cash and investments)": "intinc",
    "Payment volume (GPV, TPV or GTV)": None, "Payments (transaction-based) revenue": None,
    "Settlement assets and funds held for customers": None, "Settlement obligations and funds payable to customers": None,
    "Transaction losses": None, "Hardware revenue and hardware cost of revenue": None, "Capitalised software development costs": "capsw",
    "Interest income on customer funds": None, "Crypto and digital-asset gains (losses)": None,
    "Operations and maintenance expense (utilities)": "utilOM", "Total investment income (BDCs)": "bdcTII",
    "Net investment income (BDCs)": "netInvInc", "Net asset value per share (BDCs)": "nav", "Net realised gains (losses) (BDCs)": "bdcRealised",
    "Non-accrual investments (BDCs)": None, "Unfunded commitments to portfolio companies": None,
}
TAGMAP_MULTI = {"Current assets / current liabilities": {"AssetsCurrent": "ca", "LiabilitiesCurrent": "cl"},
                "Goodwill / intangible assets": {"Goodwill": "goodwill", "IntangibleAssetsNetExcludingGoodwill": "intang", "FiniteLivedIntangibleAssetsNet": "intang"}}
READ_BEFORE_ZERO = {}


def _apply_tag_map():
    import json as _json
    from pathlib import Path as _P
    try:
        lib = _json.loads((_P(__file__).resolve().parent / "data" / "library.json").read_text())
    except Exception:
        return []
    unmapped = []
    for row in lib.get("tagMap", []):
        name = row["input"]
        if name not in TAGMAP_KEYS:
            unmapped.append(name)
            continue
        if name in TAGMAP_MULTI:
            per_key = {}
            for tag, key in TAGMAP_MULTI[name].items():
                per_key.setdefault(key, []).append(tag)
            for key, tags in per_key.items():
                if key in INPUTS:  # Appendix B tags are the main tags, in their order, tried before any other version
                    INPUTS[key].tags[:] = tags + [t for t in INPUTS[key].tags if t not in tags]
            continue
        key = TAGMAP_KEYS[name]
        if not key or key not in INPUTS:
            continue
        spec = INPUTS[key]
        tags = row["tags"].split(";") if isinstance(row["tags"], str) else row["tags"]
        tags = [t.strip() for t in tags if re.match(r"^[A-Z][A-Za-z0-9]+$", t.strip())]  # XBRL element names only
        spec.tags[:] = list(dict.fromkeys(tags + list(spec.tags)))
        if row.get("readBeforeZero"):
            READ_BEFORE_ZERO[key] = row["readBeforeZero"]
    return unmapped


TAGMAP_UNMAPPED = _apply_tag_map()
# Definitions D-07 (ranks above the rulebook's Appendix B order): bank revenue = net interest income + non-interest income,
# which is what RevenuesNetOfInterestExpense carries; only financial companies report that tag.
# Depreciation AND amortisation (EBITDA, FFO, capex ÷ D&A) has its own main tags, named in the workbook formulas
# ([DepreciationDepletionAndAmortization]); the Appendix B "Depreciation" row (Depreciation first) is depreciation of PP&E.
INPUTS["da"].tags[:] = ["DepreciationDepletionAndAmortization", "DepreciationAndAmortization", "DepreciationAmortizationAndAccretionNet",
                        "CostDepreciationAmortizationAndDepletion"]
INPUTS["rev"].tags[:] = ["RevenuesNetOfInterestExpense"] + [t for t in INPUTS["rev"].tags if t != "RevenuesNetOfInterestExpense"]

# Rule C2: items every operating company has; a gap is a tag-chain problem, never 'not applicable'.
# Core items the text reader must never fill (they are always tagged; a gap there is a tag-chain problem, rule C2)
# Rule 5.2: a core item with a value in another year but none in this one is read from the statement or note itself
# (quote-checked) before the flag can go Grey, so no input is kept away from the text reader.
NEVER_FROM_TEXT = set()
CORE = {"rev", "ar", "ppe", "ta", "tl", "ltd", "eq", "eqTotal", "dil", "sharesOut", "ni", "cfo", "ca", "cl", "cash", "pretax", "tax", "ebit"}
# Inputs that every 10-Q carries for companies that report them: never taken from an older 10-K (rule B11 guard).
QUARTERLY = CORE | {"cogs", "gp", "sga", "rnd", "opex", "costs", "da", "capex", "sbc", "inv", "ap", "accrued", "goodwill", "intang", "sti",
                    "re", "intexp", "intinc", "nonop", "eps", "cff", "dwcRaw", "lse", "stb", "ltdCur", "ltdNon", "clc", "clnc",
                    "cl_contract", "buyb", "div", "nii", "nonIntInc", "nonIntExp", "provision", "loans", "allowance", "deposits",
                    "premEarned", "premRev", "rentRev", "propOpex", "reGross", "reNet"}
# Rule C7: event items that can genuinely be zero. If one appeared in the last five years, an unreported year counts as 0.
EVENT = {"restr", "impair", "gwImpair", "acq", "invGains", "vaChg", "contingentChg", "extinguish", "gainBiz", "gainPPE", "integration",
         "iprdExp", "reImpair", "reGains", "warrantFV", "invWriteDown", "derivNotHedge", "deriv", "contractLoss", "aroRev", "secGains",
         "buyb", "div", "divCommon", "ncDist", "stockNew", "stockAcq", "sharesIssued", "acqRev", "discOps", "lossAcc", "relParty",
         "guarantees", "capInt", "eqMethodDist", "fx", "warrantyPre", "capsw", "dcl"}
# Rule B11 examples (debt maturities, purchase obligations, tax reconciliation, lease schedule, reserves, pension, contingencies …).
ANNUAL10K = {"accDep", "debt12", "debt24", "po12", "taxCredits", "vaChg", "stdMeasure", "pensionFunded", "pensionReturn", "guarantees",
             "lossPossible", "undrawn", "invReserve", "lifoReserve", "aro", "aroRev", "vie", "envReserve", "selfIns", "acqRev",
             "relParty", "warranty", "warrantyIssued", "warrantyPre", "afs10", "htm10", "decomTrust", "capInt", "trademarks",
             "licences", "contractCost", "contractCostAmort", "contractCostAdd", "intangGrossFin", "ppeg", "cip", "accruedCapex",
             "arAllow", "refundLiab", "cet1", "cet1Well", "level3", "rpo", "leaseLiab", "leaseLiabCur", "leaseLiabNon", "leaseCost",
             "adv", "invFG", "invWIP", "invRM", "dep", "amort", "intangFin", "intangIndef", "convNotes"}

# Period-length windows (rule B3), in days
ANNUAL_D, QUARTER_D = (350, 380), (84, 98)
YTD_D = ((84, 98), (175, 200), (266, 290))


def _in(d, rng):
    return rng[0] <= d <= rng[1]


class Missing(Exception):
    def __init__(self, name, year, reason="notfound"):
        super().__init__(name)
        self.name, self.year, self.reason = name, year, reason


@dataclass
class Value:
    val: float
    tag: str
    derived: bool = False
    parts: list = field(default_factory=list)
    form: str = ""
    filed: str = ""
    end: str = ""
    method: str = ""  # how the period value was built (annual, TTM sum of four quarters, quarter-end balance …)
    stale: bool = False  # True when the value is 10-K-only data carried into a quarter-end window (rule B11)
    tenk: str = ""  # e.g. "FY2025" when rule B11 supplied the value
    zero: bool = False  # True when rule C7 counted an unreported event item as 0


def _yago(d, n=1):
    try:
        return d.replace(year=d.year - n)
    except ValueError:  # 29 Feb
        return d.replace(year=d.year - n, day=28)


def _mago(d, months):
    m = d.month - months
    y = d.year
    while m <= 0:
        m += 12
        y -= 1
    import calendar
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


class Resolver:
    """Resolves standard inputs for the three trailing-twelve-month periods (Step 6 of the Industry Map).

    Year 3 = TTM to the latest reported quarter-end (10-Q or 10-K); Year 2 = TTM 12 months earlier; Year 1 = 24 months
    earlier. Two earlier periods are kept as bases for year-on-year changes.
    Flows (income statement, cash flow): sum of the last four quarters = latest year-to-date + last full fiscal year −
    prior-year year-to-date (or the fiscal-year value when the period ends on a fiscal year-end).
    Balances: the balance reported at the period end (latest filing wins)."""

    # Rule B2: figures come from 10-K and 10-Q filings and their amendments (10-K/A, 10-Q/A); transition reports and
    # foreign-filer annual reports count as 10-Ks. 8-Ks are read for text and events (rule B12), not for figures.
    FORMS = ("10-K", "10-Q", "10-KT", "10-QT", "20-F", "40-F")
    ANNUAL_FORMS = ("10-K", "10-KT", "20-F", "40-F")

    def __init__(self, facts, revenue_lines_total=None, latest_fy=None):
        self.facts = facts
        self.lines_total = revenue_lines_total  # $M, latest fiscal year only
        self._cache = {}
        self.pref = {}  # rule 5.1: tags the current flag's own formula names, per input (set while that flag is evaluated)
        self._busy = set()  # inputs being resolved right now: a fallback can never call itself again (cogs ↔ gp)
        self._cycle = 0  # count of loop hits; a miss caused by a loop is never cached or counted as a zero part
        self.fy_ends = self._fiscal_year_ends()          # fiscal year-ends from 10-K annual values
        self.period_ends = self._period_ends()           # TTM period ends, oldest → newest (up to 5)
        self.years = [_d(e).year for e in self.period_ends]
        self.end_of = dict(zip(self.years, self.period_ends))
        self.latest_end = self.period_ends[-1] if self.period_ends else None
        self.disc_ops = self._has_disc_ops()
        self.checks = {}
        self.used_tags = set()
        self.alerts = {}  # rule C2 tag-chain alerts: (input, year) -> text
        self.extra = {}  # values read from the 10-K XBRL instance: {input: {period end: value in units}}
        self.text_values = {}  # rule C9: {(input, year): Value read from filing text by the AI reader}

    # ---------------- raw access ----------------
    def _units(self, concept, unit):
        if ":" in concept:  # company (extension) tag found by label (rule C1)
            ns, c = concept.split(":", 1)
            node = self.facts.get("facts", {}).get(ns, {}).get(c)
            return node["units"].get(unit, []) if node else []
        for ns in ("us-gaap", "ifrs-full", "dei"):
            node = self.facts.get("facts", {}).get(ns, {}).get(concept)
            if node and unit in node.get("units", {}):
                return node["units"][unit]
        return []

    def _entries(self, concept, unit, kind):
        """{(start, end): entry} for flows, {end: entry} for balances — every filing type, latest filing wins."""
        key = ("e", concept, unit, kind)
        if key in self._cache:
            return self._cache[key]
        out = {}
        for e in self._units(concept, unit):
            if not e.get("form", "").startswith(self.FORMS):
                continue
            if kind == "flow":
                if not e.get("start"):
                    continue
                k = (e["start"], e["end"])
            else:
                if e.get("start"):
                    continue
                k = e["end"]
            prev = out.get(k)
            if prev is None or e.get("filed", "") >= prev.get("filed", ""):
                out[k] = e
        self._cache[key] = out
        return out

    def _annual(self, concept, unit, kind):
        """10-K fiscal-year values (350–380 days) keyed by end date (used for fiscal year-ends and the revenue table)."""
        key = ("a", concept, unit, kind)
        if key in self._cache:
            return self._cache[key]
        out = {}
        for (st, en), e in self._entries(concept, unit, "flow").items():
            if 350 <= (_d(en) - _d(st)).days <= 380:
                out[en] = e
        self._cache[key] = out
        return out

    def _fiscal_year_ends(self):
        """Fiscal year-ends = end dates of 350–380-day values reported in a 10-K (rule B3)."""
        ends = set()
        for c in ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "NetIncomeLoss", "NetCashProvidedByUsedInOperatingActivities",
                  "ProfitLoss", "OperatingIncomeLoss", "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"):
            ends |= {en for en, e in self._annual(c, "USD", "flow").items() if e.get("form", "").startswith(self.ANNUAL_FORMS)}
        merged = []
        for e in sorted(ends):
            if merged and (_d(e) - _d(merged[-1])).days < 300:
                merged[-1] = e
            else:
                merged.append(e)
        return merged[-6:]

    def _period_ends(self):
        """Rule B1: the anchor is the latest period end covered by a filed 10-Q or 10-K (the period that filing reports,
        not a comparative column); Year 2 and Year 1 end on the same quarter-end one and two years earlier."""
        latest = None
        for c in ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "NetIncomeLoss", "NetCashProvidedByUsedInOperatingActivities",
                  "ProfitLoss"):
            for (st, en), e in self._entries(c, "USD", "flow").items():
                if not e.get("form", "").startswith(("10-Q", "10-K", "10-QT", "10-KT", "20-F", "40-F")):
                    continue
                if latest is None or en > latest:
                    latest = en
        if not latest:
            return []
        L = _d(latest)
        # every period end reported in a 10-Q or 10-K (used to snap each year's end date: 7 days, or 45 after a fiscal-year change)
        ends = set()
        for c in ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "NetIncomeLoss", "Assets"):
            for k, e in list(self._entries(c, "USD", "flow").items()) + list(self._entries(c, "USD", "instant").items()):
                if e.get("form", "").startswith(("10-Q", "10-K")):
                    ends.add(e["end"])
        out = []
        for n in (4, 3, 2, 1, 0):
            t = _yago(L, n)
            near = sorted(ends, key=lambda e: abs((_d(e) - t).days))
            if n == 0 or not near or abs((_d(near[0]) - t).days) <= 7:
                out.append(t.isoformat() if n else latest)
            elif abs((_d(near[0]) - t).days) <= 45:
                out.append(near[0])  # rule B1: fiscal-year change — nearest quarter-end within 45 days, labelled with its own date
            else:
                out.append(t.isoformat())
        return out

    @staticmethod
    def _near(a, b, tol=10):
        return abs((_d(a) - _d(b)).days) <= tol

    def _flow_at(self, concept, unit, end):
        """TTM value ending at `end` (rule B4), with the method used. Period lengths follow rule B3."""
        ents = self._entries(concept, unit, "flow")
        if not ents:
            return None
        E = _d(end)
        dur = lambda st, en: (_d(en) - _d(st)).days  # noqa: E731
        is_fye = any(self._near(f, end, 7) for f in self.fy_ends)
        # 1) the end date is a fiscal year-end: TTM = the 10-K annual figure (rule B3: 350–380 days ending on a fiscal year-end)
        if is_fye:
            best = None
            for (st, en), e in ents.items():
                if self._near(en, end, 7) and _in(dur(st, en), ANNUAL_D):
                    rank = (e.get("form", "").startswith(self.ANNUAL_FORMS), e.get("filed", ""))
                    if best is None or rank > best[0]:
                        best = (rank, e)
            if best:
                return best[1]["val"], "Fiscal year (10-K)", best[1], best[1]
        # 2) rule B4: latest 10-K annual + current year-to-date − prior-year year-to-date, both YTDs from the same 10-Q
        prior_fy = [f for f in self.fy_ends if _d(f) < E - timedelta(days=20)]
        if prior_fy:
            F = max(prior_fy)
            fy = None
            for (st, en), e in ents.items():
                if self._near(en, F, 7) and _in(dur(st, en), ANNUAL_D) and (fy is None or e.get("filed", "") > fy.get("filed", "")):
                    fy = e
            fy_start = _d(F) + timedelta(days=1)
            if fy:
                ytd = None
                for (st, en), e in ents.items():
                    if self._near(en, end, 7) and abs((_d(st) - fy_start).days) <= 7 and any(_in(dur(st, en), w) for w in YTD_D):
                        if ytd is None or e.get("filed", "") > ytd.get("filed", ""):
                            ytd = e
                if ytd:
                    d0 = dur(ytd["start"], ytd["end"])
                    pend, pstart = _yago(E), _yago(fy_start)
                    cands = [e for (st, en), e in ents.items() if abs((_d(en) - pend).days) <= 7 and abs((_d(st) - pstart).days) <= 7
                             and abs(dur(st, en) - d0) <= 10]
                    same = [e for e in cands if e.get("accn") and e.get("accn") == ytd.get("accn")]  # comparative column of the same 10-Q
                    prior = (same or sorted(cands, key=lambda e: e.get("filed", ""), reverse=True) or [None])[0]
                    if prior:
                        how = "same 10-Q" if same else "prior-year 10-Q"
                        return (ytd["val"] + fy["val"] - prior["val"],
                                f"TTM (rule B4): FY{_d(F).year} 10-K annual + {round(d0 / 30.4)}-month YTD − prior-year YTD ({how})", ytd, prior)
        # 3) four discrete quarters (only where every quarter is reported on its own)
        qs = []
        for k in range(4):
            qe = _mago(E, 3 * k).isoformat()
            q = next((e for (st, en), e in ents.items() if self._near(en, qe, 12) and _in(dur(st, en), QUARTER_D)), None)
            if q is None:
                return None
            qs.append(q)
        return sum(q["val"] for q in qs), "TTM: sum of the four quarters", qs[0], qs[-1]

    def quarter_at(self, concept, unit, end):
        """One quarter ending at `end` (rule B6): YTD − previous YTD; Q1 = three-month figure; Q4 = annual − nine months."""
        ents = self._entries(concept, unit, "flow")
        dur = lambda st, en: (_d(en) - _d(st)).days  # noqa: E731
        q = next((e for (st, en), e in ents.items() if self._near(en, end) and _in(dur(st, en), QUARTER_D)), None)
        if q:
            return q["val"], q
        for long_d, short_d in ((ANNUAL_D, YTD_D[2]), (YTD_D[2], YTD_D[1]), (YTD_D[1], YTD_D[0])):
            big = next((e for (st, en), e in ents.items() if self._near(en, end) and _in(dur(st, en), long_d)), None)
            if big:
                small = next((e for (st, en), e in ents.items() if self._near(st, big["start"]) and _in(dur(st, en), short_d)), None)
                if small:
                    return big["val"] - small["val"], big
        return None

    def _balance_at(self, concept, unit, end):
        """Balance on the year's end date, from the filing for that quarter (rule B7). No carrying of older balances here:
        that is allowed only for 10-K-only inputs under rule B11 (see annual_value)."""
        ents = self._entries(concept, unit, "instant")
        best = None
        for en, e in ents.items():
            diff = abs((_d(en) - _d(end)).days)
            if diff <= 10 and (best is None or diff < best[0]):
                best = (diff, e)
        if best:
            return best[1]["val"], "Balance at period end", best[1], False
        return None

    # ---------------- rule B11: inputs only published in the 10-K ----------------
    def _last_fye(self, end):
        """Most recent fiscal year-end on or before `end`."""
        prior = [f for f in self.fy_ends if _d(f) <= _d(end) + timedelta(days=5)]
        return max(prior) if prior else None

    def has_10q(self, name, end):
        """True if any tag of the input has a 10-Q value ending after the last fiscal year-end and on/before `end`."""
        spec = INPUTS[name]
        fye = self._last_fye(end)
        if fye is None:
            return True
        for tag in self.tags_for(name):
            for e in self._units(tag, spec.unit):
                if e.get("form", "").startswith("10-Q") and _d(fye) < _d(e["end"]) <= _d(end) + timedelta(days=10):
                    return True
        return False

    def annual_value(self, name, year):
        """Rule B11: the most recent 10-K whose fiscal year-end is on or before the year's end date (a later 10-Q value
        wins). Used only for inputs this company does not report in its 10-Qs — never for quarterly items."""
        spec = INPUTS[name]
        end = self.end_of.get(year)
        if not end or name in QUARTERLY or self.has_10q(name, end):
            return None
        fye = self._last_fye(end)
        if not fye or (_d(end) - _d(fye)).days > 370:
            return None
        fy = "FY" + str(_d(fye).year)
        for tag in self.tags_for(name):
            if spec.kind == "flow":
                ents = self._entries(tag, spec.unit, "flow")
                e = next((e for (st, en), e in ents.items() if self._near(en, fye) and _in((_d(en) - _d(st)).days, ANNUAL_D)), None)
            else:
                ents = self._entries(tag, spec.unit, "instant")
                e = next((e for en, e in ents.items() if self._near(en, fye)), None)
            if e:
                self.used_tags.add(tag)
                return Value(e["val"] / self._scale(spec), tag, False, [], e.get("form", ""), e.get("filed", ""), e["end"],
                             f"Includes {fy} 10-K data (not reported in 10-Qs; rule B11)", True, fy)
        return None

    def _has_disc_ops(self):
        for c in DISC_TAGS:
            for end in self.period_ends[-4:]:
                r = self._flow_at(c, "USD", end)
                if r and abs(r[0]) > 0:
                    return True
        return False

    def continuing_basis(self, name):
        """Rule C5: continuing operations for every period, or the total for every period — never mixed. If the company
        does not report a continuing-operations figure for every period needed, the total is used for all periods."""
        if not (self.disc_ops and name in CONTINUING):
            return False
        ck = ("cont", name)
        if ck not in self._cache:
            tags, fb, _ = CONTINUING[name]
            ok = True
            for end in self.period_ends:
                if not any(self._flow_at(t, INPUTS[name].unit, end) for t in tags):
                    ok = fb is not None  # a continuing figure can still be built from its fallback (net income − discontinued ops)
                    if not ok:
                        break
            self._cache[ck] = ok
        return self._cache[ck]

    def tags_for(self, name):
        """Rule 5.1: the tag named in the Flag Library row first, then the Appendix B tags in order."""
        spec = INPUTS[name]
        base = CONTINUING[name][0] if self.continuing_basis(name) else spec.tags
        first = self.pref.get(name)
        if first and not self.continuing_basis(name):
            return list(first) + [t for t in base if t not in first]
        return base

    def _scale(self, spec):
        return 1e6 if spec.unit in ("USD", "shares") else 1.0

    # ---------------- rules C1 / C3: tags in order, then fallback; B11; C7 ----------------
    def _shares_at(self, tag, unit, end):
        """Rule B10: weighted-average shares are never added up. Fiscal year-end → annual figure; otherwise the
        year-to-date figure in that quarter's 10-Q."""
        r = self._flow_at(tag, unit, end)
        if r and r[1] == "Fiscal year (10-K)":
            return r
        ents = self._entries(tag, unit, "flow")
        fye = self._last_fye(end)
        if fye:
            fy_start = (_d(fye) + timedelta(days=1)).isoformat()
            ytd = next((e for (st, en), e in ents.items() if self._near(en, end) and self._near(st, fy_start)
                        and any(_in((_d(en) - _d(st)).days, w) for w in YTD_D)), None)
            if ytd:
                return ytd["val"], "Year-to-date weighted average (10-Q; rule B10)", ytd, ytd
        q = self.quarter_at(tag, unit, end)
        return (q[0], "Latest quarter weighted average", q[1], q[1]) if q else None

    def get(self, name, year):
        key = ("v", name, year) + ((tuple(self.pref[name]),) if self.pref.get(name) else ())
        if key in self._cache:
            return self._cache[key]
        if key in self._busy:  # a fallback chain came back to an input it is already resolving
            self._cycle += 1
            return None
        self._busy.add(key)
        c0 = self._cycle
        try:
            res = self._get(name, year)
        finally:
            self._busy.discard(key)
        if res is not None or self._cycle == c0:  # a miss caused by a loop is not a fact: do not cache it
            self._cache[key] = res
        return res

    def _get(self, name, year):
        spec = INPUTS[name]
        end = self.end_of.get(year)
        res = None
        if end:
            unit = spec.unit
            for tag in self.tags_for(name):
                if spec.kind == "flow" and unit == "shares":
                    r = self._shares_at(tag, unit, end)
                elif spec.kind == "flow":
                    r = self._flow_at(tag, unit, end)
                else:
                    r = self._balance_at(tag, unit, end)
                if r:
                    how = r[1] + (" — Includes discontinued operations (rule C5)" if self.disc_ops and name in CONTINUING and not self.continuing_basis(name) else "")
                    res = Value(r[0] / self._scale(spec), tag, False, [], r[2].get("form", ""), r[2].get("filed", ""), r[2]["end"], how)
                    self.used_tags.add(tag)
                    break
            if res is None and name in self.extra:
                res = self._extra_value(name, end)
            if res is None and "company" in self.facts.get("facts", {}):
                # Rule 5.1, last step: no standard tag has a value → the company's own (extension) tag whose name
                # matches the line, read from the filing's XBRL. Labelled "Company tag".
                lab0 = spec.label.lower().split("(")[0]
                noncur = bool(re.search(r"non-?current", lab0))
                cur = bool(re.search(r"\bcurrent\b", lab0)) and not noncur
                words = [w for w in re.findall(r"[a-z]+", re.sub(r"non-?current|\bcurrent\b", " ", lab0)) if len(w) > 2 and w not in
                         ("and", "the", "net", "total", "from", "for", "ttm", "incl", "excl", "other", "with", "its")]
                if words and spec.unit in ("USD", "shares"):
                    rx = "".join(f"(?=.*{w[:6]})" for w in words[:3])
                    if noncur:  # 'non-current' = due after one year; a current-portion tag never qualifies
                        rx += r"(?!.*(?<!non)current(?! assets))(?!.*within one year)"
                    elif cur:
                        rx += r"(?=.*(current|within one year))(?!.*noncurrent)"
                    if re.search(r"\btotal\b|incl", spec.label.lower()):  # a total is never one part of it (rule 5.4)
                        rx += r"(?=.*(total|including|incl))"
                    try:
                        out = self.company_line(year, name, rx, need_word=None, prefer=r"total|consolidated")
                    except Exception:
                        out = None
                    if out:
                        res = Value(out[0], "Company tag", False, [], "", "", end, "Company tag (rule 5.1): " + out[1][0])
            if res is None:  # rule B11 — reported 10-K figure for an input not carried in 10-Qs
                res = self.annual_value(name, year)
            if res is None:  # rule C3 — fallback formula: parts first, residual last
                fb, txt, resid = spec.fallback, spec.fallback_text, spec.residual
                if self.continuing_basis(name) and CONTINUING[name][1]:
                    fb, txt, resid = CONTINUING[name][1], CONTINUING[name][2], False
                for f, t, rr in ((fb, txt, resid), (spec.fallback2, spec.fallback2_text, True)):
                    if f is None:
                        continue
                    try:
                        out = f(self, year)
                    except Missing:
                        out = None
                    if out is not None:
                        val, parts = out
                        res = Value(val, "Derived", True, parts, "", "", end, ("Derived (residual): " if rr else "Derived: ") + (t or ""))
                        break
            if res is None and (name, year) in self.text_values:  # rule C9: read from the filing text, with its quote
                res = self.text_values[(name, year)]
            if res is None and name == "intexp" and self._no_debt(year):  # rule C14
                res = Value(0.0, "No debt", False, [], "", "", end, "No debt and no interest line: interest = 0 (rule C14)", zero=True)
            if res is None and name in EVENT:  # rule C7
                if self.appeared_recently(name):
                    res = Value(0.0, "None reported", False, [], "", "", end, "None reported this period — counts as 0 (rule 5.7); the filing text is read for it in the full report", zero=True)
                else:
                    res = Value(0.0, "None reported (5 years)", False, [], "", "", end, "None reported (5 years): counts as 0 (rule C7)", zero=True)
        return res

    def _extra_value(self, name, end):
        vals = self.extra.get(name) or {}
        spec = INPUTS[name]
        hit = next((e for e in vals if self._near(e, end)), None)
        if hit:
            return Value(vals[hit] / self._scale(spec), "10-K XBRL instance", False, [], "10-K", "", hit, "10-K XBRL instance (dimensional table)")
        fye = max((e for e in vals if _d(e) <= _d(end) and (_d(end) - _d(e)).days <= 370), default=None)
        if fye:
            fy = "FY" + str(_d(fye).year)
            return Value(vals[fye] / self._scale(spec), "10-K XBRL instance", False, [], "10-K", "", fye,
                         f"Includes {fy} 10-K data (10-K table; rule B11)", True, fy)
        return None

    def _no_debt(self, year):
        for n in ("ltd", "ltdCur", "ltdNon", "stb"):
            if n in INPUTS:
                v = self.get(n, year)
                if v is not None and v.val:
                    return False
        return not any(self.appeared_recently(n) for n in ("ltd", "stb") if n in INPUTS)

    def company_line(self, year, name, label_re, need_word=r"expense|cost", prefer=None):
        """Rule C1: a company (extension) tag whose label matches, used when no standard tag has a value. Labelled 'Company tag'.
        Several matches: a label matching `prefer` (e.g. 'total') wins, then the largest value."""
        spec = INPUTS[name]
        end = self.end_of.get(year)
        if not end:
            return None
        cands = []
        for ns, concepts in self.facts.get("facts", {}).items():
            if ns in ("us-gaap", "ifrs-full", "dei", "srt"):
                continue
            for c, node in concepts.items():
                lab = (node.get("label") or c)
                lab = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", lab)
                if not re.search(label_re, lab, re.I) or (need_word and not re.search(need_word, lab + c, re.I)) or spec.unit not in node.get("units", {}):
                    continue
                if re.search(r"fair value|interest|issuance|repayment|proceeds|payments|maturities", lab, re.I):
                    continue
                r = self._flow_at(f"{ns}:{c}", spec.unit, end) if spec.kind == "flow" else self._balance_at(f"{ns}:{c}", spec.unit, end)
                if r:
                    cands.append((bool(prefer and re.search(prefer, lab, re.I)), abs(r[0]), r[0], f"{ns}:{c}", lab))
        if not cands:
            return None
        cands.sort(reverse=True)
        _, _, v, tag, lab = cands[0]
        self.used_tags.add(tag)
        return v / self._scale(spec), [f"Company tag {tag} ({lab})"]

    def sum_increase_decrease(self, year):
        """Rule C16: cash used by working capital = Σ IncreaseDecrease lines, assets with their sign, liabilities reversed."""
        end = self.end_of.get(year)
        if not end:
            return None
        total, parts = 0.0, []
        liab = re.compile(r"Payable|Liabilit|Accrued|Deferred(Revenue|Income)|ContractWithCustomerLiability|Deposits|Taxes(Payable)?$|Reserve", re.I)
        skip = re.compile(r"^IncreaseDecreaseInOperatingCapital$|^IncreaseDecreaseInOperatingAssets$|^IncreaseDecreaseInOperatingLiabilities$|"
                          r"OperatingAssetsAndLiabilities$|Restricted", re.I)
        for c in self.facts.get("facts", {}).get("us-gaap", {}):
            if not c.startswith("IncreaseDecreaseIn") or skip.search(c):
                continue
            r = self._flow_at(c, "USD", end)
            if r:
                total += (-r[0] if liab.search(c) else r[0])
                parts.append(c)
        if not parts:
            return None
        return total / 1e6, parts

    def delta(self, name, year):
        """Change in a balance over the twelve months (used as a 'Derived' fallback)."""
        a, b = self.get(name, year), self.get(name, year - 1)
        if a is None or b is None:
            return None
        return a.val - b.val, [name]

    def combo_delta(self, year, bal, adds):
        d = self.delta(bal, year)
        if d is None:
            return None
        total = d[0]
        for n in adds:
            v = self.get(n, year)
            if v is None:
                return None
            total += v.val
        return total, [bal] + list(adds)

    def avg5(self, name, year):
        """Rule B8: average of the five quarter-end balances (end date and the four before it). One or two missing →
        average of those found, labelled AVG(n). Fewer than three → None (caller uses AVG2)."""
        spec = INPUTS[name]
        end = self.end_of.get(year)
        if not end:
            return None
        E = _d(end)
        best = []
        for tag in self.tags_for(name):
            ents = self._entries(tag, spec.unit, "instant")
            vals = []
            for k in range(5):
                qe = _mago(E, 3 * k).isoformat()
                hit = next((e for en, e in ents.items() if self._near(en, qe, 12)), None)
                if hit is not None:
                    vals.append(hit["val"])
            if len(vals) > len(best):
                best = vals
            if len(vals) == 5:
                break
        if len(best) >= 3:
            n = len(best)
            return sum(best) / n / self._scale(spec), ("AVG5" if n == 5 else f"AVG({n})") + f": average of {n} quarter-end balances"
        return None

    def quarter(self, name, year):
        spec = INPUTS[name]
        end = self.end_of.get(year)
        if not end:
            return None
        for tag in self.tags_for(name):
            q = self.quarter_at(tag, spec.unit, end)
            if q:
                return q[0] / self._scale(spec), q[1]
        return None

    def combo(self, year, terms, allow_na=True):
        """Sum of inputs; '-x' subtracts; 'x?' is optional (0 if absent). Every required part must be found (rule 5).
        Rule C4: a part that has not appeared in any filing for five years counts as zero, as long as at least one
        part was found — e.g. no non-current deferred revenue, no work-in-process inventory."""
        total, parts, found = 0.0, [], 0
        for t in terms:
            neg, opt = t.startswith("-"), t.endswith("?")
            n = t.strip("-?")
            c0 = self._cycle
            v = self.get(n, year)
            if v is None:
                if self._cycle > c0:  # missing only because a fallback came back to it: never a zero part
                    return None
                if opt or (allow_na and n not in CORE and not self.appeared_recently(n)):
                    continue
                return None
            found += 1
            total += -v.val if neg else v.val
            parts.append(n)
        if not found:
            return None
        return total, parts

    def lines_period(self):
        """The period whose end matches the 10-K fiscal year of the revenue line table."""
        if not self.fy_ends:
            return None
        for y, e in self.end_of.items():
            if self._near(e, self.fy_ends[-1], 20):
                return y
        return None

    def sum_lines(self, year):
        if self.lines_total and year == self.lines_period():
            return self.lines_total, ["revenue line items"]
        return None

    # ---------------- rule 8: which grey ----------------
    def appeared_recently(self, name, _seen=None):
        """True if any of the input's tags appears in any filing in the last five years (directly or through the parts
        of its fallback formula). `_seen` stops loops such as cost of revenue ↔ gross profit."""
        if not self.latest_end:
            return False
        _seen = set() if _seen is None else _seen
        if name in _seen:
            return False
        _seen.add(name)

        since = _d(self.latest_end) - timedelta(days=5 * 366)
        spec = INPUTS[name]
        tags = set(spec.tags) | set(CONTINUING.get(name, ([], None, ""))[0])
        for tag in tags:
            for unit in ("USD", "shares", "USD/shares"):
                for e in self._units(tag, unit):
                    if _d(e["end"]) >= since:
                        return True
        return any(self.appeared_recently(p, _seen) for p in _fallback_parts(spec) if p in INPUTS)

    def missing_reason(self, name, year=None):
        """Rules C2 / C8: 'na' only when the item has not appeared in five years and cannot be a core item."""
        spec = INPUTS[name]
        if spec.untagged:
            return "text"
        if not spec.tags:  # read from the 10-K XBRL instance
            return "notfound"
        if True:  # rule C8: 'Not applicable' is decided only after the filing text has been read (see main: C8 after C9)
            if year is not None and any(self.get(name, y) is not None for y in self.years if y != year):
                self.alerts[(name, year)] = (f"Tag-chain alert: {spec.label} has a value in another year but none for the period "
                                             f"ending {self.end_of.get(year, '?')} — check for a changed or company-specific tag.")
            return "notfound"
        return "na"

    # ---------------- rule 7: checks ----------------
    def run_checks(self, years):
        def ok(name, y, passed, detail, check):
            self.checks[(name, y)] = {"input": name, "year": y, "check": check, "ok": passed, "detail": detail}

        def g(n, y):
            v = self.get(n, y)
            return None if v is None else v.val

        for y in years:
            rev = g("rev", y)
            if rev is not None and self.lines_total and y == self.lines_period():
                diff = abs(rev - self.lines_total) / abs(rev) if rev else 1
                ok("rev", y, diff <= 0.005, f"Revenue {rev:,.0f} vs line items {self.lines_total:,.0f} ({diff:.2%})", "Revenue = sum of line items (±0.5%)")
            ebit, nonop, pretax, intexp = g("ebit", y), g("nonop", y), g("pretax", y), g("intexp", y)
            if None not in (ebit, nonop, pretax) and pretax:
                ii, gi, eq_ = g("intinc", y) or 0, g("invGains", y) or 0, g("eqMethodInc", y) or 0

                def tie(e):
                    # non-operating may or may not include interest, investment gains and equity-method income
                    ie = intexp or 0
                    cands = [e + nonop, e - ie + nonop, e - ie + ii + nonop, e - ie + ii + gi + eq_ + nonop, e - ie + ii + eq_ + nonop]
                    return min(abs(c - pretax) for c in cands) / abs(pretax)
                d0 = tie(ebit)
                note = ""
                if d0 > 0.01 and not self.get("ebit", y).derived:
                    # Rule 5.11: re-read once. A tagged 'operating income' that does not tie to pre-tax income is usually a
                    # segment total (e.g. companies with no operating-income line on the face): use the Appendix B
                    # single definition (pre-tax + interest expense − interest income − investment gains − equity-method).
                    try:
                        out = INPUTS["ebit"].fallback(self, y)
                    except Missing:
                        out = None
                    alt = Value(out[0], "Derived", True, out[1], "", "", self.end_of.get(y, ""),
                                "Derived: " + INPUTS["ebit"].fallback_text + " — re-read (rule 5.11): the tagged operating income "
                                "did not tie to pre-tax income") if out else None
                    if alt is not None and tie(alt.val) <= 0.01:
                        self._cache[("v", "ebit", y)] = alt
                        note = f" — re-read: tagged {ebit:,.0f} replaced by the Appendix B definition {alt.val:,.0f} (Derived)"
                        ebit, d0 = alt.val, tie(alt.val)
                ok("ebit", y, d0 <= 0.01, f"Operating income {ebit:,.0f} + non-operating {nonop:,.0f} vs pre-tax {pretax:,.0f} ({d0:.2%}){note}",
                   "Operating income + non-operating = pre-tax income (±1%)")
            ni, tax = g("ni", y), g("tax", y)
            if None not in (ni, pretax, tax) and ni:
                target = pretax - tax
                eqm = g("eqMethodInc", y) or 0
                pl = g("profitLoss", y)
                cands = [ni] + ([pl] if pl is not None else [])
                tgts = [target, target + eqm]
                diff = min(abs(t - c) / abs(c) for c in cands for t in tgts if c)
                ok("ni", y, diff <= 0.03, f"Net income {ni:,.0f} vs pre-tax − tax {target:,.0f} ({diff:.2%})", "Net income = pre-tax income − tax (±3%)")
            dil, eps = self.get("dil", y), self.get("eps", y)
            annual = dil is not None and dil.method == "Fiscal year (10-K)"  # weighted shares only comparable on a full fiscal year
            if annual and ni is not None and eps is not None and dil.val and eps.val:
                implied = ni / dil.val
                diff = abs(implied - eps.val) / abs(eps.val)
                ok("dil", y, diff <= 0.02, f"Net income ÷ diluted shares = {implied:.2f} vs reported diluted EPS {eps.val:.2f} ({diff:.2%})",
                   "Net income ÷ diluted shares = diluted EPS (±2%)")
            ta, tl, eqt, tmp = g("ta", y), self.get("tl", y), g("eqTotal", y), g("tempEq", y) or 0
            if ta is not None and tl is not None and eqt is not None and not tl.derived:
                diff = abs(ta - (tl.val + eqt + tmp)) / abs(ta)
                ok("ta", y, diff <= 0.001, f"Total assets {ta:,.0f} vs liabilities {tl.val:,.0f} + equity {eqt + tmp:,.0f} ({diff:.3%})",
                   "Total assets = total liabilities + equity")

    def check_failed(self, name, year):
        c = self.checks.get((name, year))
        if c and not c["ok"]:
            return c
        if name == "tl":
            return self.check_failed("ta", year)
        return None


FALLBACK_PARTS = {
    "cogs": ["gp"], "gp": ["cogs"], "sga": ["sm", "ga"], "ebit": ["pretax"], "da": ["dep", "amort"], "inv": ["invFG", "invRM"],
    "intang": ["intangFin", "intangIndef"], "tl": ["lse"], "ltd": ["ltdCur", "ltdNon"], "cl_contract": ["clc", "clnc"],
    "dwcRaw": [], "costs": [], "leaseLiab": ["leaseLiabCur", "leaseLiabNon"], "invGross": ["invReserve"],
    "regAssets": ["regAssetsCur", "regAssetsNon"],
}


def _fallback_parts(spec):
    return FALLBACK_PARTS.get(spec.name, [])
