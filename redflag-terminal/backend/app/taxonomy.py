"""45-sub-industry taxonomy (Industry Map v2): SIC anchor + deterministic line-item tagger.

Tagging rule (Sub_Industries sheet): tag each revenue line to the sub-industry whose description fits best; match on
meaning; use 'Not here' to break ties. A line that fits nothing falls back to the company's SIC anchor."""
import json
import re
from pathlib import Path

LIB = json.loads((Path(__file__).resolve().parent / "data" / "library.json").read_text())
SUBS = {s["id"]: s for s in LIB["subIndustries"]}
SUB_NAMES = {k: v["name"] for k, v in SUBS.items()}

SIC_EXACT = {
    7372: "S1.1", 7370: "S1.4", 7374: "S1.4", 7371: "S1.5", 7373: "S1.5", 7379: "S1.5", 3674: "S1.2", 3559: "S1.2", 3825: "S1.2",
    5961: "S2.2", 5810: "S2.5", 5812: "S2.5", 7011: "S2.6", 7990: "S2.6", 7996: "S2.6", 4700: "S2.6", 3911: "S2.4",
    3812: "S3.1", 4512: "S3.4", 4953: "S3.6", 4955: "S3.6", 2834: "S4.1", 2835: "S4.3", 2836: "S4.2", 5047: "S4.3",
    6324: "S4.5", 8731: "S4.6", 3826: "S4.6", 2911: "S5.3", 3533: "S5.2", 6726: "S6.6", 6311: "S6.5", 6321: "S6.5",
    6331: "S6.4", 6351: "S6.4", 6399: "S6.4", 6411: "S6.4", 6798: "S7.1", 4813: "S8.3", 4812: "S8.3", 4841: "S8.4",
    4832: "S8.5", 4833: "S8.5", 2711: "S8.5", 2721: "S8.5", 7841: "S8.1", 7812: "S8.1", 7819: "S8.1", 7822: "S8.1",
    7389: "S3.6", 6199: "S6.2", 6141: "S6.2", 6153: "S6.2", 6159: "S6.2", 6162: "S6.2",
}
SIC_RANGES = [
    (100, 999, "S2.3"), (1000, 1299, "S5.6"), (1300, 1379, "S5.1"), (1380, 1389, "S5.2"), (1400, 1499, "S5.6"),
    (1500, 1531, "S7.6"), (1540, 1799, "S3.2"), (2000, 2199, "S2.3"), (2200, 2399, "S2.4"), (2400, 2699, "S3.5"),
    (2700, 2799, "S8.5"), (2800, 2829, "S3.5"), (2830, 2836, "S4.1"), (2840, 2844, "S2.3"), (2845, 2899, "S3.5"),
    (2900, 2999, "S5.3"), (3000, 3099, "S3.5"), (3100, 3199, "S2.4"), (3200, 3299, "S3.5"), (3300, 3399, "S3.5"),
    (3400, 3499, "S3.2"), (3500, 3569, "S3.2"), (3570, 3579, "S1.3"), (3580, 3599, "S3.2"), (3600, 3659, "S3.2"),
    (3660, 3699, "S1.3"), (3700, 3719, "S3.3"), (3720, 3729, "S3.1"), (3730, 3759, "S3.3"), (3760, 3769, "S3.1"),
    (3770, 3799, "S3.3"), (3800, 3839, "S1.3"), (3840, 3851, "S4.3"), (3852, 3999, "S2.3"), (4000, 4699, "S3.4"),
    (4700, 4799, "S3.4"), (4800, 4829, "S8.3"), (4830, 4839, "S8.5"), (4840, 4899, "S8.4"), (4900, 4919, "S5.4"),
    (4920, 4925, "S5.3"), (4930, 4949, "S5.4"), (4950, 4959, "S3.6"), (4960, 4999, "S5.4"), (5000, 5199, "S3.6"),
    (5200, 5960, "S2.1"), (5962, 5999, "S2.1"), (6000, 6099, "S6.1"), (6100, 6199, "S6.2"), (6200, 6299, "S6.3"),
    (6300, 6399, "S6.4"), (6400, 6411, "S6.4"), (6500, 6599, "S7.6"), (6700, 6799, "S6.2"), (7000, 7099, "S2.6"),
    (7200, 7369, "S3.6"), (7370, 7379, "S1.5"), (7380, 7389, "S3.6"), (7800, 7899, "S8.1"), (7900, 7999, "S2.6"),
    (8000, 8099, "S4.4"), (8100, 8999, "S3.6"),
]


def sic_anchor(sic):
    try:
        s = int(sic)
    except (TypeError, ValueError):
        return None
    if s in SIC_EXACT:
        return SIC_EXACT[s]
    for lo, hi, sub in SIC_RANGES:
        if lo <= s <= hi:
            return sub
    return None


# Ordered: most specific first. Built from the 'Typical revenue line items' column of the Sub_Industries sheet.
RULES = [
    (r"\b(game|gaming software|in-game|interactive entertainment|console)", "S8.2"),
    (r"\b(streaming|theatrical|studio|content licens|film|music|live entertainment)", "S8.1"),
    (r"\b(parks?(,| and) experiences|experiences segment|theme parks?|resorts? and vacations|cruise line|^experiences( segment)?$)", "S2.6"),
    (r"\b(wireless service|wireline|fixed-line|fibre|fiber|telecom|postpaid|prepaid)", "S8.3"),
    (r"\b(video subscri|broadband|cable|satellite)", "S8.4"),
    (r"\b(broadcast|retransmission|publishing|advertising agenc|agency fees|outdoor advertising|radio|television)", "S8.5"),
    (r"\b(premiums?\b|policyholder|annuit|reinsurance|underwriting)", "INS"),
    (r"\b(net interest income|interest income on loans|deposit|consumer and community banking|commercial banking)", "S6.1"),
    # Rule 3.1a routing: payment processing, merchant acquiring, gateways, networks and POS software sold with processing
    # go to S1.6 (never S6.2); interest and fees on loans the company holds go to S6.2.
    (r"\b(payment processing|transaction processing|merchant (acquiring|services)|payment (gateway|network|services|platform)|"
     r"transaction (revenue|fees)|processing fees|card network|issuer processing|transaction-based|total payment volume|"
     r"interchange|point-of-sale)", "S1.6"),
    (r"\b(payment|data processing)", "S1.6"),
    (r"\b(consumer loan|credit card|lending|loan fees|interest and fees on loans|buy now|personal loan|auto loan|student loan)", "S6.2"),
    (r"\b(management fees|performance fees|asset management|wealth|trading|brokerage|advisory|underwriting fees|exchange|clearing)", "S6.3"),
    (r"\b(mortgage loans and securities|mortgage-backed)", "S7.5"),
    (r"\b(home sales|homebuilding|land sales|lots closed|condominium)", "S7.6"),
    (r"\b(apartment|residential|single-family rental|student housing)", "S7.2"),
    (r"\b(industrial propert|warehouse|logistics propert|data cent(er|re) (leasing|rental)|colocation|interconnection)", "S7.3"),
    (r"\b(tower|self-storage|storage rental|healthcare facility|senior housing|timberland|gaming propert)", "S7.4"),
    (r"\b(office|shopping cent|mall|retail propert|percentage rent|tenant reimbursement)", "S7.1"),
    (r"\b(oil and gas sales|crude|natural gas liquids|ngl|upstream|exploration|production revenue)", "S5.1"),
    (r"\b(drilling|well completion|fractur|oilfield|offshore rig|day rates?)", "S5.2"),
    (r"\b(pipeline|midstream|gathering|refin|storage and terminal|terminalling|downstream|energy products)", "S5.3"),
    (r"\b(electric utility|gas distribution|water revenue|utility|wholesale power|regulated)", "S5.4"),
    (r"\b(solar|wind|energy storage|battery storage|hydrogen|power purchase agreement|clean energy|renewable|energy generation)", "S5.5"),
    (r"\b(copper|gold|iron ore|coal|lithium|mining|mineral|concentrate)", "S5.6"),
    (r"\b(pharmaceutical|drug|vaccine|generic|biopharma|innovative medicine|oncology|immunology|primary care|specialty care)", "S4.1"),
    (r"\b(collaboration revenue|milestone|grant revenue|licen[cs]e and milestone)", "S4.2"),
    (r"\b(medical device|med ?tech|surgical|diagnostic|imaging|orthopa|cardiovascular|diabetes care)", "S4.3"),
    (r"\b(patient service|hospital|outpatient|clinic|home health|senior care|physician)", "S4.4"),
    (r"\b(medicare advantage|medicaid|commercial health|health benefits|pharmacy benefit|managed care|unitedhealthcare|optum rx)", "S4.5"),
    (r"\b(life science|life-science|reagent|contract research|cro\b|contract drug manufactur|laboratory)", "S4.6"),
    (r"\b(aircraft|aerospace|defen[cs]e|space systems|aftermarket parts|missiles)", "S3.1"),
    (r"\b(vehicle|automotive|ev\b|regulatory credit|auto parts)", "S3.3"),
    (r"\b(passenger|freight|cargo|rail|trucking|shipping|logistics|parcel|delivery services)", "S3.4"),
    (r"\b(chemical|industrial gas|packaging|paper|forest products|construction materials|plastics|coatings|steel)", "S3.5"),
    (r"\b(staffing|facilities|security services|waste|payroll|outsourc|professional services|education|training)", "S3.6"),
    (r"\b(machinery|electrical equipment|pumps|valves|hvac|building products|tools|agricultur|construction machinery|power systems|automation)", "S3.2"),
    (r"\b(restaurant|franchise royalt|food service|food-service)", "S2.5"),
    (r"\b(room revenue|hotel|resort|cruise|casino|theme park|travel booking|vacation ownership|leisure)", "S2.6"),
    (r"\b(apparel|footwear|handbag|jewel|watches|luxury|clothing)", "S2.4"),
    (r"\b(packaged food|beverage|snack|household products|personal care|tobacco|pet food|beauty|grooming|fabric)", "S2.3"),
    (r"\b(online|e-?commerce|direct-to-consumer|dtc|subscription box|online grocery)", "S2.2"),
    (r"\b(comparable store|merchandise|stores?\b|grocery|pharmacy|home improvement|department store|club)", "S2.1"),
    (r"\b(semiconductor|integrated circuit|wafer|memory|chip|data center|compute and networking|graphics|gpu|processor)", "S1.2"),
    (r"\b(iphone|ipad|mac\b|wearable|networking equipment|servers?|storage systems|pcs?\b|peripheral|devices?|hardware|components|connectors)", "S1.3"),
    (r"\b(advertising|marketplace|search|social|platform fees|commission)", "S1.4"),
    (r"\b(it consulting|systems integration|managed services|application support|consulting|technology services)", "S1.5"),
    (r"\b(subscription|cloud|saas|software|licen[cs]e|maintenance|platform|aws\b|web services|azure|productivity and business|intelligent cloud)", "S1.1"),
]


def humanize(member_qname: str) -> str:
    name = member_qname.split(":")[-1]
    name = re.sub(r"Member$", "", name)
    name = re.sub(r"([a-z])and([A-Z])", r"\1And\2", name)
    name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name)
    return name.replace("And", "and").strip()


def tag_line(label: str, anchor):
    text = label.lower()
    industry = SUBS.get(anchor, {}).get("industry")
    # Device makers' "Services" (App Store, subscriptions, cloud) are digital/software revenue.
    if anchor == "S1.3" and re.search(r"\bservices?\b", text):
        return "S1.1"
    # Media companies' subscription and affiliate fees (streaming, cable networks) are media revenue, not software.
    if (anchor or "").startswith("S8.") and re.search(r"\b(subscription|affiliate fees?|advertising|theatrical|content|tv/svod|home entertainment|licens|^entertainment)", text):
        return "S8.4" if re.search(r"affiliate fees?|cable|linear", text) and anchor == "S8.4" else "S8.1"
    for pat, sub in RULES:
        if re.search(pat, text):
            if sub == "INS":
                sub = "S6.5" if re.search(r"life|annuit|policyholder", text) else "S6.4"
            # A generic word may not pull a line into Financials/Real Estate unless the anchor is there too.
            if SUBS[sub]["industry"] in ("Financials", "Real Estate") and industry not in ("Financials", "Real Estate"):
                continue
            return sub
    return anchor


def llm_prompt(lines, anchor, company):
    ids = "\n".join(f"{s['id']} {s['name']} — counts here: {s['counts']} Not here: {s['notHere']}" for s in LIB["subIndustries"])
    items = "\n".join(f"{i}. {l['name']} (${l['rev']:,.0f}M)" for i, l in enumerate(lines))
    return (f"Company: {company}. SIC-anchored sub-industry: {anchor}.\n{LIB.get('taggingRule') or ''}\n\n"
            f"Sub-industries (fixed list — never invent IDs):\n{ids}\n\nRevenue lines:\n{items}\n\n"
            'Reply with JSON only: {"tags": ["S1.3", null, ...]} in line order; use null for a line that fits none.')
