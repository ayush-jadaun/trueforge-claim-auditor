"""Server-side safety controls (the prompt is never the only defence).

- MCP endpoint auth: every request must carry the shared secret header, so no other local process (or an agent
  attached to the connector without approval gates) can call submit_grievance directly. The secret is created on
  first start in .mcp_token (git-ignored) and registered on the TrueForge connector by scripts/setup_agent.py.
- Input limits: bill rows and file sizes, so a hostile or broken input stops with a named flag.
- Letter limits: a letter the human must read before approving is at most MAX_LETTER_CHARS; after MAX_REFUSALS refused
  drafts for the same audit the server stops accepting drafts (nothing is sent).
"""
import json
import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HEADER = "x-claimaudit-token"
MAX_ROWS = 300
MAX_BYTES = {".csv": 2_000_000, ".pdf": 10_000_000, ".json": 200_000}
MAX_LETTER_CHARS = 6000
MAX_REFUSALS = 3


def token_path() -> Path:
    return Path(os.getenv("MCP_TOKEN_FILE", ROOT / ".mcp_token"))


def get_or_create_token() -> str:
    """MCP_TOKEN from the environment, else the token file (created on first use)."""
    if os.getenv("MCP_TOKEN"):
        return os.environ["MCP_TOKEN"]
    p = token_path()
    if p.exists() and p.read_text(encoding="utf-8").strip():
        return p.read_text(encoding="utf-8").strip()
    tok = secrets.token_urlsafe(32)
    p.write_text(tok, encoding="utf-8")
    return tok


class TokenAuth:
    """ASGI middleware: HTTP requests without the right header get 401. Lifespan events pass through."""

    def __init__(self, app, token: str):
        self.app, self.token = app, token.encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            got = dict(scope.get("headers") or []).get(HEADER.encode(), b"")
            if not secrets.compare_digest(got, self.token):
                await send({"type": "http.response.start", "status": 401,
                            "headers": [(b"content-type", b"application/json")]})
                await send({"type": "http.response.body", "body": b'{"error": "missing or wrong x-claimaudit-token"}'})
                return
        await self.app(scope, receive, send)


def file_too_large(path: Path) -> str | None:
    limit = MAX_BYTES.get(path.suffix.lower())
    if limit and path.exists() and path.stat().st_size > limit:
        return f"{path.name} is {path.stat().st_size:,} bytes; the limit is {limit:,}"
    return None


# ---- refused drafts per (kind, case, audit fingerprint)
def _refusals_path(outbox: Path) -> Path:
    return outbox / "refusals.json"


def refusals(outbox: Path, key: str) -> int:
    try:
        return json.loads(_refusals_path(outbox).read_text(encoding="utf-8")).get(key, 0)
    except (OSError, json.JSONDecodeError):
        return 0


def add_refusal(outbox: Path, key: str) -> int:
    p = _refusals_path(outbox)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        data = {}
    data[key] = data.get(key, 0) + 1
    outbox.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return data[key]
