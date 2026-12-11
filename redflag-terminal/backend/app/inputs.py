"""INPUT RULES — how every number is obtained (applies to every company; never a rule for one company).

1.  Standard inputs, not single tags: try the tags in order, take the first one with a value for that period.
    If none has a value, use the fallback formula and mark the value "Derived". Only if that fails is it missing.
1a. Reported always wins: the fallback is used ONLY for periods where no tag has a value; derived years are listed.
2.  Right period: annual figures come only from a 10-K (10-K/A, 20-F, 40-F) and cover 350–380 days ending on the
    fiscal-year end. Quarterly or year-to-date values are never used as annual.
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
from dataclasses import dataclass, field
from datetime import date, timedelta

ANNUAL_FORMS = ("10-K", "10-K/A", "10-KT", "20-F", "20-F/A", "40-F", "40-F/A")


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


INPUTS = {}


def inp(name, label, kind, scope, tags, **kw):
    INPUTS[name] = Input(name, label, kind, scope, list(tags), **kw)


# ---------------------------------------------------------------- standard inputs (user's rule list) ----
inp("rev", "Revenue", "flow", "IS", ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet"],
    fallback=lambda r, y: r.sum_lines(y), fallback_text="sum of revenue line items")
inp("cogs", "Cost of revenue", "flow", "IS", ["CostOfGoodsAndServicesSold", "CostOfRevenue"],
    fallback=lambda r, y: r.combo(y, ["rev", "-gp"]), fallback_text="revenue − gross profit")
inp("gp", "Gross profit", "flow", "IS", ["GrossProfit"], fallback=lambda r, y: r.combo(y, ["rev", "-cogs"]), fallback_text="revenue − cost of revenue")
inp("sga", "SG&A", "flow", "IS", ["SellingGeneralAndAdministrativeExpense"],
    fallback=lambda r, y: r.combo(y, ["sm", "ga"]), fallback_text="selling & marketing + G&A (both required)")
inp("sm", "Selling & marketing expense", "flow", "IS", ["SellingAndMarketingExpense"])
inp("ga", "General & administrative expense", "flow", "IS", ["GeneralAndAdministrativeExpense"])
inp("rnd", "R&D expense", "flow", "IS", ["ResearchAndDevelopmentExpense", "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost"])
inp("ebit", "Operating income", "flow", "IS", ["OperatingIncomeLoss"],
    fallback=lambda r, y: r.combo(y, ["pretax", "intexp", "-intinc"]), fallback_text="pre-tax income + interest expense − interest income")
inp("intexp", "Interest expense", "flow", "IS", ["InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt"])
inp("intinc", "Interest income", "flow", "IS", ["InvestmentIncomeInterest", "InterestIncomeOther", "InvestmentIncomeInterestAndDividend"])
inp("pretax", "Pre-tax income (continuing)", "flow", "IS", [
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"])
inp("tax", "Income tax expense", "flow", "IS", ["IncomeTaxExpenseBenefit"])
inp("nonop", "Non-operating income (expense)", "flow", "IS", ["NonoperatingIncomeExpense"])
inp("othnonop", "Other non-operating income (expense)", "flow", "IS", ["OtherNonoperatingIncomeExpense"])
inp("ni", "Net income (continuing)", "flow", "IS", ["NetIncomeLoss"])  # tags switch to continuing basis when needed
inp("dil", "Diluted weighted-average shares", "flow", "IS", ["WeightedAverageNumberOfDilutedSharesOutstanding"], unit="shares")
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
    fallback=lambda r, y: r.combo(y, ["lse", "-eqTotal", "-tempEq?"]), fallback_text="liabilities & equity − total equity − temporary equity")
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
inp("ap", "Accounts payable", "instant", "BS", ["AccountsPayableCurrent", "AccountsPayableTradeCurrent"])
inp("accrued", "Accrued liabilities, current", "instant", "BS", ["AccruedLiabilitiesCurrent"])
inp("ppe", "PP&E, net", "instant", "BS", ["PropertyPlantAndEquipmentNet"])
inp("ppeg", "PP&E, gross", "instant", "BS", ["PropertyPlantAndEquipmentGross"])
inp("cip", "Construction in progress", "instant", "BS", ["ConstructionInProgressGross"])
inp("goodwill", "Goodwill", "instant", "BS", ["Goodwill"])
inp("intangGrossFin", "Finite-lived intangibles, gross", "instant", "BS", ["FiniteLivedIntangibleAssetsGross"])
inp("re", "Retained earnings", "instant", "BS", ["RetainedEarningsAccumulatedDeficit"])
inp("ltd", "Long-term debt (total, incl. current)", "instant", "BS", ["LongTermDebt", "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities"],
    fallback=lambda r, y: r.combo(y, ["ltdCur", "ltdNon"], allow_na=True), fallback_text="current + non-current long-term debt")
inp("ltdCur", "Long-term debt, current", "instant", "BS", ["LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent"])
inp("ltdNon", "Long-term debt, non-current", "instant", "BS", ["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations"])
inp("stb", "Short-term borrowings / commercial paper", "instant", "BS", ["ShortTermBorrowings", "CommercialPaper", "DebtCurrent"])
inp("cl_contract", "Contract liabilities (deferred revenue), total", "instant", "BS", ["ContractWithCustomerLiability"],
    fallback=lambda r, y: r.combo(y, ["clc", "clnc"], allow_na=True), fallback_text="current + non-current contract liabilities")
inp("clc", "Contract liabilities, current", "instant", "BS", ["ContractWithCustomerLiabilityCurrent", "DeferredRevenueCurrent"])
inp("clnc", "Contract liabilities, non-current", "instant", "BS", ["ContractWithCustomerLiabilityNoncurrent", "DeferredRevenueNoncurrent"])
inp("contractAssets", "Contract assets", "instant", "BS", ["ContractWithCustomerAssetNetCurrent", "ContractWithCustomerAssetNet"])
inp("rpo", "Remaining performance obligations", "instant", "BS", ["RevenueRemainingPerformanceObligation"])
inp("dcl", "Increase in contract liabilities (cash flow)", "flow", "CF", ["IncreaseDecreaseInContractWithCustomerLiability", "IncreaseDecreaseInDeferredRevenue"])
inp("dwcRaw", "Cash used by changes in operating assets & liabilities", "flow", "CF", ["IncreaseDecreaseInOperatingCapital"],
    fallback=lambda r, y: r.combo(y, ["ni", "da", "sbc", "-cfo"]), fallback_text="net income + D&A + stock pay − operating cash flow")
inp("sbc", "Share-based compensation", "flow", "CF", ["ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"])
inp("buyb", "Share repurchases", "flow", "CF", ["PaymentsForRepurchaseOfCommonStock"])
inp("div", "Dividends paid", "flow", "CF", ["PaymentsOfDividends", "PaymentsOfDividendsCommonStock"])
inp("acq", "Acquisitions, net of cash", "flow", "CF", ["PaymentsToAcquireBusinessesNetOfCashAcquired"])
inp("cff", "Net cash from financing", "flow", "CF", ["NetCashProvidedByUsedInFinancingActivities"])
inp("capsw", "Capitalised software development", "flow", "CF", ["PaymentsToDevelopSoftware", "PaymentsForSoftware"])
inp("opex", "Total operating expenses", "flow", "IS", ["OperatingExpenses", "CostsAndExpenses"])
inp("costs", "Total costs and expenses", "flow", "IS", ["CostsAndExpenses"], fallback=lambda r, y: r.combo(y, ["rev", "-ebit"]), fallback_text="revenue − operating income")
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
inp("refundLiab", "Reserve for sales returns and refunds", "instant", "BS", ["ContractWithCustomerRefundLiabilityCurrent", "ContractWithCustomerRefundLiability"])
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
inp("contractCost", "Capitalised costs to obtain contracts", "instant", "BS", ["CapitalizedContractCostNet"])
# banks / specialty finance
inp("nii", "Net interest income", "flow", "IS", ["InterestIncomeExpenseNet", "InterestIncomeExpenseAfterProvisionForLoanLoss"])
inp("nonIntInc", "Non-interest income", "flow", "IS", ["NoninterestIncome"])
inp("nonIntExp", "Non-interest expense", "flow", "IS", ["NoninterestExpense"])
inp("provision", "Provision for credit losses", "flow", "IS", ["ProvisionForLoanLeaseAndOtherLosses", "ProvisionForLoanAndLeaseLosses", "ProvisionForCreditLosses", "CreditLossExpense"])
inp("loans", "Loans, gross", "instant", "BS", ["LoansAndLeasesReceivableNetOfDeferredIncome", "FinancingReceivableExcludingAccruedInterestBeforeAllowanceForCreditLoss", "LoansAndLeasesReceivableGrossCarryingAmount"])
inp("allowance", "Allowance for credit losses on loans", "instant", "BS", ["FinancingReceivableAllowanceForCreditLossExcludingAccruedInterest", "LoansAndLeasesReceivableAllowance", "FinancingReceivableAllowanceForCreditLosses"])
inp("nonaccrual", "Non-accrual loans", "instant", "BS", ["FinancingReceivableExcludingAccruedInterestNonaccrual", "FinancingReceivableRecordedInvestmentNonaccrualStatus"])
inp("nco", "Net charge-offs", "flow", "IS", ["FinancingReceivableAllowanceForCreditLossesWriteOffsNet", "AllowanceForLoanAndLeaseLossesWriteOffsNet"])
inp("pastDue", "Loans past due", "instant", "BS", ["FinancingReceivableExcludingAccruedInterestPastDue", "FinancingReceivableRecordedInvestmentPastDue"])
inp("deposits", "Total deposits", "instant", "BS", ["Deposits"])
inp("repo", "Securities sold under repurchase agreements", "instant", "BS", ["SecuritiesSoldUnderAgreementsToRepurchase"])
inp("fhlb", "FHLB advances", "instant", "BS", ["AdvancesFromFederalHomeLoanBanks"])
inp("secGains", "Gains on securities sales", "flow", "IS", ["DebtSecuritiesAvailableForSaleRealizedGainLoss", "MarketableSecuritiesRealizedGainLoss", "AvailableForSaleSecuritiesGrossRealizedGainLossNet"])
inp("afsLoss", "Unrealised losses on AFS securities", "instant", "BS", ["AvailableForSaleDebtSecuritiesGrossUnrealizedLoss", "AvailableForSaleSecuritiesGrossUnrealizedLoss"])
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
inp("slRent", "Straight-line rent adjustment", "flow", "IS", ["StraightLineRent", "StraightLineRentAdjustments"])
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


class Resolver:
    """Resolves standard inputs for fiscal years from SEC companyfacts, applying the input rules."""

    def __init__(self, facts, revenue_lines_total=None, latest_fy=None):
        self.facts = facts
        self.lines_total = revenue_lines_total  # $M, latest fiscal year only
        self._cache = {}
        self.fy_ends = self._fiscal_year_ends()
        self.years = [_d(e).year for e in self.fy_ends]
        self.end_of = dict(zip(self.years, self.fy_ends))
        self.latest_end = self.fy_ends[-1] if self.fy_ends else None
        self.disc_ops = self._has_disc_ops()
        self.checks = {}  # (input, year) -> {"name", "ok", "detail"}
        self.used_tags = set()

    # ---------------- raw access ----------------
    def _units(self, concept, unit):
        for ns in ("us-gaap", "ifrs-full", "dei"):
            node = self.facts.get("facts", {}).get(ns, {}).get(concept)
            if node and unit in node.get("units", {}):
                return node["units"][unit]
        return []

    def _annual(self, concept, unit, kind):
        key = (concept, unit, kind)
        if key in self._cache:
            return self._cache[key]
        out = {}
        for e in self._units(concept, unit):
            if not e.get("form", "").startswith(ANNUAL_FORMS):  # rule 2: 10-K family only
                continue
            if kind == "flow":
                if not e.get("start"):
                    continue
                days = (_d(e["end"]) - _d(e["start"])).days
                if not 350 <= days <= 380:
                    continue
            elif e.get("start"):
                continue
            prev = out.get(e["end"])
            if prev is None or e["filed"] >= prev["filed"]:  # rule 3: latest filing wins
                out[e["end"]] = e
        self._cache[key] = out
        return out

    def _fiscal_year_ends(self):
        ends = set()
        for c in ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "NetIncomeLoss", "NetCashProvidedByUsedInOperatingActivities"):
            ends |= set(self._annual(c, "USD", "flow").keys())
        merged = []
        for e in sorted(ends):
            if merged and (_d(e) - _d(merged[-1])).days < 300:
                merged[-1] = e
            else:
                merged.append(e)
        return merged[-5:]

    def _at(self, table, end):
        t = _d(end)
        best = None
        for k, e in table.items():
            diff = abs((_d(k) - t).days)
            if diff <= 10 and (best is None or diff < best[0]):
                best = (diff, e)
        return best[1] if best else None

    def _has_disc_ops(self):
        for c in DISC_TAGS:
            for end in self.fy_ends[-4:]:
                e = self._at(self._annual(c, "USD", "flow"), end)
                if e and abs(e["val"]) > 0:
                    return True
        return False

    def tags_for(self, name):
        spec = INPUTS[name]
        if self.disc_ops and name in CONTINUING:
            return CONTINUING[name][0]
        return spec.tags

    def _scale(self, spec):
        return 1e6 if spec.unit == "USD" else (1e6 if spec.unit == "shares" else 1.0)

    # ---------------- rule 1 / 1a: tags in order, then fallback ----------------
    def get(self, name, year):
        key = ("v", name, year)
        if key in self._cache:
            return self._cache[key]
        spec = INPUTS[name]
        end = self.end_of.get(year)
        res = None
        if end:
            unit = {"USD": "USD", "shares": "shares", "USD/shares": "USD/shares"}[spec.unit]
            for tag in self.tags_for(name):
                e = self._at(self._annual(tag, unit, spec.kind), end)
                if e is not None:
                    res = Value(e["val"] / self._scale(spec), tag, False, [], e.get("form", ""), e.get("filed", ""), e["end"])
                    self.used_tags.add(tag)
                    break
            if res is None:
                fb = spec.fallback
                if self.disc_ops and name in CONTINUING and CONTINUING[name][1]:
                    fb = CONTINUING[name][1]
                if fb is not None:
                    try:
                        out = fb(self, year)
                    except Missing:
                        out = None
                    if out is not None:
                        val, parts = out
                        res = Value(val, "Derived", True, parts, "10-K", "", end)
        self._cache[key] = res
        return res

    def combo(self, year, terms, allow_na=False):
        """Sum of inputs; '-x' subtracts; 'x?' is optional (0 if absent). Every required part must be found (rule 5).
        allow_na: a part that has not appeared in any filing for five years counts as zero (it does not exist),
        as long as at least one part was found — e.g. no non-current deferred revenue, no work-in-process inventory."""
        total, parts, found = 0.0, [], 0
        for t in terms:
            neg, opt = t.startswith("-"), t.endswith("?")
            n = t.strip("-?")
            v = self.get(n, year)
            if v is None:
                if opt or (allow_na and self.missing_reason(n) == "na"):
                    continue
                return None
            found += 1
            total += -v.val if neg else v.val
            parts.append(n)
        if not found:
            return None
        return total, parts

    def sum_lines(self, year):
        if self.lines_total and year == self.years[-1]:
            return self.lines_total, ["revenue line items"]
        return None

    # ---------------- rule 8: which grey ----------------
    def appeared_recently(self, name):
        """True if any of the input's tags appears in any filing (any form) in the last five years."""
        if not self.latest_end:
            return False
        since = _d(self.latest_end) - timedelta(days=5 * 366)
        spec = INPUTS[name]
        tags = set(spec.tags) | set(CONTINUING.get(name, ([], None, ""))[0])
        for tag in tags:
            for unit in ("USD", "shares", "USD/shares"):
                for e in self._units(tag, unit):
                    if _d(e["end"]) >= since:
                        return True
        return any(self.appeared_recently(p) for p in _fallback_parts(spec))
        return False

    def missing_reason(self, name):
        spec = INPUTS[name]
        if spec.untagged:
            return "text"
        return "notfound" if self.appeared_recently(name) else "na"

    # ---------------- rule 7: checks ----------------
    def run_checks(self, years):
        def ok(name, y, passed, detail, check):
            self.checks[(name, y)] = {"input": name, "year": y, "check": check, "ok": passed, "detail": detail}

        def g(n, y):
            v = self.get(n, y)
            return None if v is None else v.val

        for y in years:
            rev = g("rev", y)
            if rev is not None and self.lines_total and y == self.years[-1]:
                diff = abs(rev - self.lines_total) / abs(rev) if rev else 1
                ok("rev", y, diff <= 0.005, f"Revenue {rev:,.0f} vs line items {self.lines_total:,.0f} ({diff:.2%})", "Revenue = sum of line items (±0.5%)")
            ebit, nonop, pretax, intexp = g("ebit", y), g("nonop", y), g("pretax", y), g("intexp", y)
            if None not in (ebit, nonop, pretax) and pretax:
                a = abs(ebit + nonop - pretax) / abs(pretax)
                b = abs(ebit - (intexp or 0) + nonop - pretax) / abs(pretax) if intexp is not None else a
                ok("ebit", y, min(a, b) <= 0.01, f"Operating income {ebit:,.0f} + non-operating {nonop:,.0f} vs pre-tax {pretax:,.0f} ({min(a, b):.2%})",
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
            if ni is not None and dil is not None and eps is not None and dil.val and eps.val:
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
