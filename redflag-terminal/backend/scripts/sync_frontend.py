"""Copy the dashboard (repo-root public/) into backend/public.

Why: if the Vercel project's Root Directory is `backend`, Vercel only uploads that folder, so the
dashboard must exist inside it too. Run this after editing anything in public/:
    python backend/scripts/sync_frontend.py
"""
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC, DST = ROOT / "public", ROOT / "backend" / "public"

if __name__ == "__main__":
    if DST.exists():
        shutil.rmtree(DST)
    shutil.copytree(SRC, DST)
    print(f"Copied {sum(1 for p in DST.rglob('*') if p.is_file())} files to {DST.relative_to(ROOT)}")
