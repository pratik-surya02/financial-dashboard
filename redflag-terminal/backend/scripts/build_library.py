"""Convert RedFlag_Industry_Map.xlsx into the JSON the engine and dashboard read.

Usage:  python backend/scripts/build_library.py [path/to/RedFlag_Industry_Map.xlsx]
Writes: backend/app/data/library.json  and  public/data/library.json
Re-run this whenever the Excel changes; no code edits are needed for threshold or Yes/No changes."""
import json
import re
import sys
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[2]
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "backend" / "data" / "RedFlag_Industry_Map.xlsx"


def clean(v):
    if isinstance(v, str):
        v = v.replace(" ", " ").strip()
        return v or None
    return v


def main():
    wb = openpyxl.load_workbook(SRC, data_only=False)

    # ---- Flag Library (merged cells are filled down) ----
    ws = wb["Flag Library"]
    keys = ["industry", "subRaw", "cat", "catName", "applies", "fill", "note", "id", "name", "formula", "inputs", "g", "y", "r", "why", "greenMeans", "basis", "fallback"]
    flags, carry = [], {}
    for row in ws.iter_rows(min_row=2, values_only=True):
        d = {k: clean(v) for k, v in zip(keys, row)}
        for k in ("industry", "subRaw", "cat", "catName", "applies", "fill"):
            if d[k] is None:
                d[k] = carry.get(k)
            else:
                carry[k] = d[k]
        if d["cat"] != carry.get("_cat"):
            carry["_cat"], carry["note"] = d["cat"], d["note"]
        elif d["note"] is None:
            d["note"] = carry.get("note")
        if not d["id"]:
            continue
        m = re.match(r"(S\d+\.\d+)\s+(.*)", d.pop("subRaw"))
        d["sub"], d["subName"] = m.group(1), m.group(2).strip()
        d["cat"] = int(d["cat"])
        d["gate"] = "[GATE]" in (d["name"] or "")
        d["text"] = "[TEXT]" in ((d["name"] or "") + (d["formula"] or "") + (d["inputs"] or ""))
        d["basis"] = d.get("basis") or "Quarterly (TTM / BS)"
        flags.append(d)

    # ---- Categories per main industry ----
    ws = wb["Categories"]
    rows = list(ws.iter_rows(values_only=True))
    industries = [clean(c) for c in rows[0][1:] if clean(c)]
    categories = {ind: {} for ind in industries}
    for r in rows[1:]:
        if isinstance(r[0], (int, float)):
            for i, ind in enumerate(industries):
                categories[ind][int(r[0])] = clean(r[i + 1])

    # ---- Sub-industries ----
    ws = wb["Sub_Industries"]
    subs = []
    for r in ws.iter_rows(min_row=2, values_only=True):
        if r[0] and re.match(r"S\d+\.\d+$", str(r[0]).strip()):
            subs.append({"id": str(r[0]).strip(), "industry": clean(r[1]), "name": clean(r[2]),
                         "counts": clean(r[6]), "typical": clean(r[7]), "notHere": clean(r[8])})
    tagging_rule = next((clean(r[0]) for r in ws.iter_rows(values_only=True) if r[0] and str(r[0]).startswith("Tagging rules")), None)

    # The v5 workbook holds data only; every instruction (settings, Appendix A text rules, Appendix B tags, Appendix C
    # wording) lives in RedFlag_Rulebook.pdf, transcribed into backend/data/rulebook_data.json.
    if "How the AI Uses This" not in wb.sheetnames:
        rb = json.loads((ROOT / "backend" / "data" / "rulebook_data.json").read_text())
        out = {"source": SRC.name, "rulebook": rb["source"], "industries": industries, "categories": categories, "subIndustries": subs,
               "taggingRule": tagging_rule, "settings": rb["settings"], "textRules": rb["textRules"], "textGeneral": [],
               "tagMap": rb["tagMap"], "publicWording": rb["publicWording"], "flags": flags}
        for dest in (ROOT / "backend" / "app" / "data" / "library.json", ROOT / "public" / "data" / "library.json",
                     ROOT / "backend" / "public" / "data" / "library.json"):
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
        print(f"{len(flags)} flags, {len(subs)} sub-industries, {len(industries)} industries, settings={rb['settings']} (rulebook data)")
        return

    # ---- Score settings (yellow cells) ----
    ws = wb["How the AI Uses This"]
    settings, in_block = {}, False
    names = {1: "pointsGreen", 2: "pointsYellow", 3: "pointsRed", 4: "criticalCap", 5: "lowConfidence", 6: "bandStrong", 7: "bandWatch", 8: "bandWeak", 9: "trendTrigger"}
    for r in ws.iter_rows(values_only=True):
        if r[0] == "Settings the code reads":
            in_block = True
            continue
        if in_block and isinstance(r[0], int) and r[0] in names:
            settings[names[r[0]]] = r[3]
        elif in_block and r[0] == "The rules, in the order the code runs them":
            break

    # ---- Text flag rules + public wording ----
    ws = wb["Text Flag Rules"]
    text_rules = [dict(zip(["flag", "where", "extract", "colour", "grey"], [clean(c) for c in r[:5]]))
                  for r in ws.iter_rows(min_row=3, values_only=True) if r[0] and r[1] and r[0] != "Flag ID"]
    # Text Flag Rules (v4 layout): a header row "Flag name in the Flag Library", then one row per flag family with its IDs
    ws = wb["Text Flag Rules"]
    rows = list(ws.iter_rows(values_only=True))
    hdr = next((i for i, r in enumerate(rows) if r and r[0] and str(r[0]).startswith("Flag name in the Flag Library")), None)
    if hdr is not None:
        text_rules = []
        for r in rows[hdr + 1:]:
            if not r or not r[0]:
                continue
            ids = [x.strip() for x in str(r[1] or "").replace(";", ",").split(",") if x.strip()]
            text_rules.append({"flag": str(r[0]).strip(), "ids": ids, "where": r[2] or "", "extract": r[3] or "", "grey": r[4] or "",
                               "colour": "", "neverGrey": bool(re.search(r"never grey|means 0|= green|not grey", str(r[4] or ""), re.I))})
        general = [{"id": r[0], "topic": r[1], "rule": r[2]} for r in rows[:hdr] if r and r[0] and re.match(r"^T\d+$", str(r[0]))]
    ws = wb["Tag Map"] if "Tag Map" in wb.sheetnames else None
    tag_map = []
    if ws is not None:
        rows = list(ws.iter_rows(values_only=True))
        hdr2 = next((i for i, r in enumerate(rows) if r and r[0] and str(r[0]).startswith("Input (as named")), None)
        for r in rows[(hdr2 or 0) + 1:]:
            if not r or not r[0]:
                continue
            tags = [t.strip() for t in str(r[1] or "").split(";") if t.strip() and "+" not in t and not t.strip().startswith("(")]
            tag_map.append({"input": str(r[0]).strip(), "tags": tags, "derive": r[2] or "", "readBeforeZero": r[3] or ""})
    ws = wb["Public Wording"]
    wording = [dict(zip(["area", "rule", "example"], [clean(c) for c in r[:3]])) for r in ws.iter_rows(min_row=4, values_only=True) if r[0] and r[1]]

    out = {"source": SRC.name, "industries": industries, "categories": categories, "subIndustries": subs,
           "taggingRule": tagging_rule, "settings": settings, "textRules": text_rules, "textGeneral": general if hdr is not None else [], "tagMap": tag_map,
           "publicWording": wording, "flags": flags}
    for dest in (ROOT / "backend" / "app" / "data" / "library.json", ROOT / "public" / "data" / "library.json",
                 ROOT / "backend" / "public" / "data" / "library.json"):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    print(f"{len(flags)} flags, {len(subs)} sub-industries, {len(industries)} industries, settings={settings}")


if __name__ == "__main__":
    main()
