"""Generate synthetic policy wording PDFs in policies/wordings/ (inputs for policy import).
Usage: python scripts/make_policy_pdfs.py"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from claimaudit import policy_ingest as pi  # noqa: E402
from claimaudit.policy import load_policy  # noqa: E402

out = ROOT / "policies" / "wordings"
out.mkdir(parents=True, exist_ok=True)
for pid in ("basic", "plus", "senior"):
    p = load_policy(pid)
    pi.make_policy_pdf(p["name"].split(" (")[0] + " - Policy Wording (synthetic)", pi.wording_for(p), out / f"{pid}.pdf")
pi.make_policy_pdf("Metro Care Health Plan - Policy Wording (synthetic, DemoCare Insurance Co.)", pi.METRO_CARE, out / "metro-care.pdf")
print("wrote", ", ".join(sorted(f.name for f in out.glob("*.pdf"))))
