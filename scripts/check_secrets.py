"""Secret scan over the files git tracks (or is about to commit). Exit 0 = clean.

    python scripts/check_secrets.py            # tracked files + staged changes
    python scripts/check_secrets.py FILE ...   # only these files

Fails on: a tracked .env, .mcp_token or outbox/ file; a value in .env.example for any KEY / TOKEN / SECRET / PASSWORD
variable; and anything shaped like a real credential (sk-..., sk-ant-..., AKIA..., GitHub/Slack tokens, private keys,
`api_key = "<20+ chars>"`). Prints file:line and the kind of secret, never the value itself.
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN_PATHS = re.compile(r"(^|/)\.env$|(^|/)\.mcp_token$|^outbox/|(^|/)outbox-test/")
SECRET_VAR = re.compile(r"^\s*([A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD)[A-Z0-9_]*)\s*=\s*(\S.*)$")
PATTERNS = [
    ("Anthropic key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}")),
    ("OpenAI-style key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9]{32,}")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}")),
    ("Slack token", re.compile(r"\bxox[abpr]-[A-Za-z0-9-]{20,}")),
    ("private key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("hard-coded key", re.compile(r"""(?i)\b(?:api[_-]?key|secret|token|password)\b["']?\s*[:=]\s*["'][A-Za-z0-9_\-+/=]{20,}["']""")),
]
SKIP_EXT = {".pdf", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".woff", ".woff2", ".ttf", ".lock"}


def tracked() -> list[str]:
    out = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=ROOT, capture_output=True,
                         text=True, check=True).stdout
    return [p for p in out.splitlines() if p]


def scan(paths: list[str]) -> list[str]:
    problems = []
    for rel in paths:
        rel = rel.replace("\\", "/")
        if FORBIDDEN_PATHS.search(rel):
            problems.append(f"{rel}: this file must never be committed (git-ignored secrets or mock outbox)")
            continue
        f = ROOT / rel
        if f.suffix.lower() in SKIP_EXT or not f.is_file() or "node_modules/" in rel or f.stat().st_size > 2_000_000:
            continue
        try:
            text = f.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for n, line in enumerate(text.splitlines(), 1):
            if rel.endswith(".env.example"):
                m = SECRET_VAR.match(line)
                if m and not m.group(2).startswith("#") and not re.fullmatch(r"<[^>]*>", m.group(2).strip()):
                    problems.append(f"{rel}:{n}: {m.group(1)} has a value; leave it empty in the example file")
            for kind, rx in PATTERNS:
                if rx.search(line) and "check_secrets" not in rel and not rel.startswith("tests/test_secrets"):
                    problems.append(f"{rel}:{n}: looks like a {kind}")
    return problems


def main() -> int:
    paths = sys.argv[1:] or tracked()
    problems = scan(paths)
    for p in problems:
        print("SECRET?", p)
    print(f"secret scan: {len(paths)} files, {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
