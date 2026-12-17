"""The independent checker used for the Part H accuracy figure must itself be right."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import accuracy  # noqa: E402


def f(s, e, v, form="10-Q", filed="2025-11-01"):
    d = {"end": e, "val": v, "form": form, "filed": filed}
    if s:
        d["start"] = s
    return d


def main():
    rows = [f("2024-01-01", "2024-12-31", 400, "10-K", "2025-02-15"),
            f("2024-01-01", "2024-03-31", 90), f("2024-01-01", "2024-06-30", 190), f("2024-01-01", "2024-09-30", 300),
            f("2025-01-01", "2025-03-31", 100), f("2025-01-01", "2025-06-30", 210), f("2025-01-01", "2025-09-30", 330),
            f(None, "2025-09-30", 777), f(None, "2025-09-30", 780, filed="2026-02-01")]
    cf = {"facts": {"us-gaap": {"Revenues": {"units": {"USD": rows[:7]}}, "Assets": {"units": {"USD": rows[7:]}}}}}
    # four discrete quarters: Q4'24 = 400 − 300 = 100, Q1 = 100, Q2 = 110, Q3 = 120 → 430 (= rule 4.4: 400 + 330 − 300)
    assert accuracy.ttm_by_quarters(cf, "Revenues", "2025-09-30") == 430
    assert accuracy.balance_at(cf, "Assets", "2025-09-30") == 780  # the later-filed figure wins (rule 4.2)
    fl = {"g": "≤ 15%", "y": "≤ 30%", "r": "> 30%"}
    assert [accuracy.regrade(fl, v) for v in (15, 15.01, 30, 31)] == ["G", "Y", "Y", "R"]
    fl = {"g": "≥ 1.00", "y": "≥ 0.70", "r": "< 0.70"}
    assert [accuracy.regrade(fl, v) for v in (1.0, 0.7, 0.69)] == ["G", "Y", "R"]
    print("ACCURACY CHECKER TESTS PASS")


if __name__ == "__main__":
    main()
