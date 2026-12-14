"""Run python -m scripts.sync_rubric [--check] from the project root."""
import argparse
from pathlib import Path

from claimaudit.policy import load_categories

RUBRIC = Path(__file__).resolve().parents[1] / "RUBRIC.md"


def render(source):
    start = source.index("| Category | Keywords |")
    end = source.index("\n## 2.", start)
    table = ["| Category | Keywords |", "|---|---|"]
    for category, terms in load_categories().items():
        table.append(f"| {category} | {', '.join(terms)} |")
    return source[:start] + "\n".join(table) + "\n" + source[end:]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    current = RUBRIC.read_text(encoding="utf-8")
    updated = render(current)
    if args.check and current != updated:
        raise SystemExit("Stale table. Run python -m scripts.sync_rubric")
    if not args.check:
        RUBRIC.write_text(updated, encoding="utf-8")
