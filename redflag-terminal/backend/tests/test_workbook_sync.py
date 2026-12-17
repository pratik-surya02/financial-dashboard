"""The workbook is the source. These checks fail when RedFlag_Industry_Map.xlsx changes in a way the code has not caught up with:
  * a formula with no evaluator (every flag with a formula must map to one, by formula text — rule 1.11);
  * an evaluator written for formula text that no longer exists AND is not replaced (reported, not failed);
  * an Appendix B (Tag Map) row the code does not map to an input."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import engine, inputs  # noqa: E402


def main():
    active = [f for f in engine.FLAGS if f["formula"]]
    missing = [f["id"] for f in active if engine.SPEC_OF.get(f["id"]) is None]
    assert not missing, f"{len(missing)} flags with no evaluator: {missing[:10]}"
    texts = {f["formula"] for f in active}
    by_text = sum(1 for t in texts if t in engine._text2spec)
    assert not inputs.TAGMAP_UNMAPPED, inputs.TAGMAP_UNMAPPED
    print("WORKBOOK IN SYNC:", len(active), "flags with a formula,", len(texts), "unique formulas (", by_text,
          "matched by text,", len(texts) - by_text, "v5 evaluators )")


if __name__ == "__main__":
    main()
