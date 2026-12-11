"""backend/public must match public/ (run backend/scripts/sync_frontend.py after editing public/)."""
import filecmp
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_backend_public_matches_public():
    a, b = ROOT / "public", ROOT / "backend" / "public"
    fa = sorted(p.relative_to(a) for p in a.rglob("*") if p.is_file())
    fb = sorted(p.relative_to(b) for p in b.rglob("*") if p.is_file())
    assert fa == fb, "file lists differ — run python backend/scripts/sync_frontend.py"
    bad = [str(p) for p in fa if not filecmp.cmp(a / p, b / p, shallow=False)]
    assert not bad, f"out of date: {bad} — run python backend/scripts/sync_frontend.py"


if __name__ == "__main__":
    test_backend_public_matches_public(); print("backend/public in sync")
