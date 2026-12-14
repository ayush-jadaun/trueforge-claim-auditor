"""Offline checks. Run python -m scripts.verify [--seed N --count N]."""
import argparse
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=19)
    parser.add_argument("--count", type=int, default=300)
    args = parser.parse_args()
    if args.count < 1:
        parser.error("count must be positive")
    checks = [
        ["scripts.sync_rubric", "--check"],
        ["claimaudit.score"],
        ["claimaudit.score", "--cases", "evaluation/holdout-2026-12-13"],
        ["claimaudit.score", "--cases", "evaluation/reliability-2026-12-14"],
        ["pytest", "-q", "--tb=short"],
        ["scripts.redteam", "--n", str(args.count), "--seed", str(args.seed)],
    ]
    failed = []
    for check in checks:
        print("Running", *check, flush=True)
        if subprocess.run([sys.executable, "-m", *check], cwd=ROOT).returncode:
            failed.append(check[0])
    if failed:
        raise SystemExit("Failed checks: " + ", ".join(failed))


if __name__ == "__main__":
    main()
