"""Start the pinned local runtime with only the configured Azure resource and local MCP hosts."""
import json
import os
import re
import shutil
import subprocess
from urllib.parse import urlsplit


def allowed_hosts(endpoint):
    hosts = ["localhost", "127.0.0.1"]
    url = urlsplit(endpoint)
    if url.scheme == "https" and re.fullmatch(
        r"[a-z0-9][a-z0-9-]*\.services\.ai\.azure\.com", url.hostname or ""
    ):
        hosts.append(url.hostname)
    return hosts


if __name__ == "__main__":
    from scripts.setup_agent import load_env

    # Do not forward secrets loaded from .env to npx.
    env = os.environ.copy()
    load_env()
    hosts = allowed_hosts(os.getenv("AZURE_FOUNDRY_ENDPOINT", ""))
    env["OUTBOUND_URL_ALLOWED_HOSTS"] = json.dumps(hosts)
    npx = shutil.which("npx.cmd" if os.name == "nt" else "npx")
    if not npx:
        raise SystemExit("Install Node.js and npm first.")
    raise SystemExit(subprocess.call([npx, "-y", "@truefoundry/trueforge@0.188.0"], env=env))
