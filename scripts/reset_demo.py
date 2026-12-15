"""Reset run state before a demo: removes audit results, extracted bills, human overrides, insurer replies and the
mock outbox, so every sample starts from its committed inputs. --policies also removes imported policy packs.
Usage: python scripts/reset_demo.py [--policies]"""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
removed = []
for pattern in ("audit.json", "bill.extracted.csv", "bill.extracted.json", "overrides.json", "insurer_reply.json"):
    for f in (ROOT / "cases").glob(f"*/{pattern}"):
        f.unlink()
        removed.append(str(f.relative_to(ROOT)))
if (ROOT / "outbox").exists():
    shutil.rmtree(ROOT / "outbox")
    removed.append("outbox/")
if "--policies" in sys.argv and (ROOT / "policies" / "custom").exists():
    shutil.rmtree(ROOT / "policies" / "custom")
    removed.append("policies/custom/")
print("removed:", ", ".join(removed) or "nothing")
