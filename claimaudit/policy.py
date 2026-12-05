"""Policy rule packs and the bill category keyword table (policies/*.yaml)."""
import re
from pathlib import Path

import yaml

POLICY_DIR = Path(__file__).resolve().parent.parent / "policies"
CATEGORIES = (
    "room_rent", "icu_rent", "nursing", "doctor_fee", "surgeon_fee", "ot_charges",
    "pharmacy", "consumables", "implants", "diagnostics", "non_payable", "other_medical",
)


def load_policy(policy_id: str) -> dict | None:
    if not isinstance(policy_id, str) or not re.fullmatch(r"[a-z0-9_-]+", policy_id) or policy_id == "categories":
        return None
    path = POLICY_DIR / f"{policy_id}.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else None


def load_categories() -> dict[str, list[str]]:
    return yaml.safe_load((POLICY_DIR / "categories.yaml").read_text(encoding="utf-8"))
