"""AI filing reader: quotes must come from the filing; the code grades the numbers; 'nothing found' follows the sheet.
Runs offline: the SEC download and the Claude call are replaced by fixed text."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["ANTHROPIC_API_KEY"] = "test"
from app import engine, textai  # noqa: E402

TENK = """Item 1A. Risk Factors
We may receive subpoenas from regulators in the future.
Item 1B. Unresolved Staff Comments
None.
Item 3. Legal Proceedings
In March 2026, the Company received a subpoena from the SEC requesting documents related to revenue recognition.
Note 6. Property and Equipment
Effective January 1, 2026, we changed the estimated useful lives of our servers from four to six years, which reduced depreciation expense by $240 million.
Leasing activity
Occupied percentage | 91.2% | 94.0%
"""
SUB = {"filings": {"recent": {
    "form": ["10-K", "8-K", "8-K"], "filingDate": ["2026-02-10", "2026-05-01", "2025-08-01"], "reportDate": ["2025-12-31", "", ""],
    "accessionNumber": ["0001-26-1", "0001-26-2", "0001-25-3"], "primaryDocument": ["k.htm", "e.htm", "f.htm"], "items": ["", "5.02,9.01", "2.02,9.01"]}}}
textai._doc_text = lambda cik, f, doc=None, cap=0: TENK if f["form"] == "10-K" else "Item 5.02 The Chief Financial Officer resigned effective immediately."
calls = []


def fake_claude(prompt, key, max_tokens=4000):
    calls.append(prompt)
    return {"flags": [
        {"id": "S1.1-04-2", "found": True, "value": 4.0, "unit": "%", "status": "G", "doc": "D1",
         "quote": "we changed the estimated useful lives of our servers from four to six years, which reduced depreciation expense by $240 million",
         "calc": "240 / 6000 = 4.0%", "summary": "Server lives extended from four to six years."},
        {"id": "S1.4-10-2", "found": True, "value": 1, "unit": "count", "status": "Y", "doc": "D1",
         "quote": "The Company received a consent order from the FTC and paid a fine of $900 million", "summary": "Invented."},
        {"id": "S6.1-12-2", "found": False},
        {"id": "S7.1-03-1", "found": False},
    ]}


textai._call_claude = fake_claude


def main():
    F = {f["id"]: f for f in engine.FLAGS}
    ids = ["S1.1-04-2", "S1.4-10-2", "S6.1-12-2", "S7.1-03-1"]
    flags = [F[i] for i in ids]
    specs = {i: engine.SPEC_OF[i] for i in ids}
    grade = lambda fl, v: engine.grade_value(fl, engine.Spec(kind="calc"), v, None, 0, custom=True)  # noqa: E731
    out, events, status = textai.read("320193", "TEST", SUB, [2026], ["2026-03-31"], flags, specs, engine.LIB["textRules"],
                                      {2026: {"Pre-tax income": 6000.0}}, grade)
    r = {i: out[i][2026] for i in ids}
    # 1) real quote, value graded by the code (4.0% of pre-tax income > 3% → Red under the library thresholds)
    assert r["S1.1-04-2"]["status"] == "R" and r["S1.1-04-2"]["quote"], r["S1.1-04-2"]
    # 2) invented quote → rejected, Grey
    assert r["S1.4-10-2"]["status"] == "GREY" and "could not be matched" in r["S1.4-10-2"]["detail"], r["S1.4-10-2"]
    # 3) nothing found: supervisory actions rule says no disclosure = none → Green; occupancy has no such rule → Grey
    assert r["S6.1-12-2"]["status"] == "G", r["S6.1-12-2"]
    assert r["S7.1-03-1"]["status"] == "GREY" and "was not found" in r["S7.1-03-1"]["detail"], r["S7.1-03-1"]
    # 4) the risk-factor hypothetical is never sent; the 8-K list is built with item labels
    assert "We may receive subpoenas" not in calls[0]
    assert events[2026][0]["labels"] == ["Officer / director change"], events
    # 5) second run uses the cache (no new Claude call)
    n = len(calls)
    textai.read("320193", "TEST", SUB, [2026], ["2026-03-31"], flags, specs, engine.LIB["textRules"], {2026: {"Pre-tax income": 6000.0}}, grade)
    assert len(calls) == n
    print("AI READER TESTS PASS", {i: r[i]["status"] for i in ids})


if __name__ == "__main__":
    import shutil
    shutil.rmtree(textai.CACHE, ignore_errors=True)
    textai.CACHE.mkdir(parents=True, exist_ok=True)
    main()
