"""Demo delivery: after an approved send is written to the mock outbox, a copy goes to ONE team-owned demo inbox.

Off unless ACS_CONNECTION_STRING, ACS_SENDER and DEMO_INBOX are all set. The recipient is always DEMO_INBOX, whoever
the letter is addressed to (the hospital, the insurer, a regulator are never emailed). Best effort: runs in a daemon
thread, never raises into the filing, and only logs the Azure Communication Services operation id or the error.
"""
import base64
import hashlib
import hmac
import json
import logging
import os
import threading
import urllib.request
from email.utils import formatdate
from urllib.parse import urlparse

log = logging.getLogger("claimaudit.delivery")
API = "/emails:send?api-version=2023-03-31"


def _config() -> tuple[str, str, str, str] | None:
    """(endpoint, access key, sender, demo inbox) or None when delivery is off."""
    conn, sender, inbox = (os.getenv(k, "").strip() for k in ("ACS_CONNECTION_STRING", "ACS_SENDER", "DEMO_INBOX"))
    if not (conn and sender and inbox):
        return None
    parts = dict(p.split("=", 1) for p in conn.split(";") if "=" in p)
    endpoint, key = parts.get("endpoint", "").rstrip("/"), parts.get("accesskey", "")
    return (endpoint, key, sender, inbox) if endpoint and key else None


def signed_request(endpoint: str, key: str, path_and_query: str, body: bytes, method: str = "POST") -> urllib.request.Request:
    """An ACS REST request signed with HMAC-SHA256 (x-ms-date;host;x-ms-content-sha256)."""
    host = urlparse(endpoint).netloc
    date = formatdate(usegmt=True)
    content_hash = base64.b64encode(hashlib.sha256(body).digest()).decode()
    to_sign = f"{method}\n{path_and_query}\n{date};{host};{content_hash}"
    sig = base64.b64encode(hmac.new(base64.b64decode(key), to_sign.encode(), hashlib.sha256).digest()).decode()
    headers = {"x-ms-date": date, "x-ms-content-sha256": content_hash, "Content-Type": "application/json",
               "Authorization": f"HMAC-SHA256 SignedHeaders=x-ms-date;host;x-ms-content-sha256&Signature={sig}"}
    return urllib.request.Request(endpoint + path_and_query, data=body if method == "POST" else None,
                                  headers=headers, method=method)


def _send(cfg, subject: str, text: str) -> None:
    endpoint, key, sender, inbox = cfg
    body = json.dumps({"senderAddress": sender, "recipients": {"to": [{"address": inbox}]},
                       "content": {"subject": subject, "plainText": text}}).encode()
    try:
        with urllib.request.urlopen(signed_request(endpoint, key, API, body), timeout=10) as r:
            op = r.headers.get("operation-location") or r.headers.get("Operation-Location") or ""
            log.warning("demo email accepted: status %s, operation %s", r.status, op.rsplit("/", 1)[-1].split("?")[0])
    except Exception as e:  # best effort: the filing already succeeded
        log.warning("demo email failed: %s", e)


def deliver(kind: str, subject: str, text: str, party_label: str) -> threading.Thread | None:
    """Queue a copy of an approved, already-recorded send to DEMO_INBOX only. Never raises."""
    try:
        cfg = _config()
        if not cfg:
            return None
        subj = f"[BimaAudit demo -> {party_label}] {subject}"[:250]
        note = (f"Demo copy. In BimaAudit this {kind} was approved by a person and saved to the mock outbox. "
                f"It was NOT sent to {party_label}.\n\n")
        t = threading.Thread(target=_send, args=(cfg, subj, note + str(text)), daemon=True, name="demo-email")
        t.start()
        return t
    except Exception as e:
        log.warning("demo email not queued: %s", e)
        return None
