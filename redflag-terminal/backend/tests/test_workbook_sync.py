"""The workbook is the source. These checks fail when RedFlag_Industry_Map.xlsx changes in a way the code has not caught up with:
  * a formula whose text changed since its evaluator was written (tests/formula_snapshot.json) — review the evaluator, then
    run this file with --update to accept;
  * an active flag with no evaluator;
  * a Tag Map row the code does not map to an input."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import engine, inputs  # noqa: E402
from app.formulas import S  # noqa: E402

SNAP = Path(__file__).with_name("formula_snapshot.json")


def current():
    snap = {}
    for f in engine.FLAGS:
        if f["formula"] and engine._rep[f["formula"]] in S:
            snap.setdefault(engine._rep[f["formula"]], f["formula"])
    return snap


def main(update=False):
    cur = current()
    if update:
        SNAP.write_text(json.dumps(cur, indent=0, ensure_ascii=False))
        print("snapshot updated", len(cur))
        return
    old = json.loads(SNAP.read_text())
    changed = [k for k in cur if old.get(k) != cur[k]]
    assert not changed, f"formula text changed for {len(changed)} evaluators, review them: {changed[:10]}"
    missing = [f["id"] for f in engine.FLAGS if f["applies"] == "Yes" and engine.SPEC_OF.get(f["id"]) is None]
    assert not missing, missing[:10]
    assert not inputs.TAGMAP_UNMAPPED, inputs.TAGMAP_UNMAPPED
    print("WORKBOOK IN SYNC:", len(cur), "formulas,", sum(1 for f in engine.FLAGS if f["applies"] == "Yes"), "active flags")


if __name__ == "__main__":
    main("--update" in sys.argv)
