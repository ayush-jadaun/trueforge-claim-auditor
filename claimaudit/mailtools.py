"""A second, small MCP server: the three tools for writing an email to the hospital or the insurer.

It is separate from the claim auditor's tools (claimaudit/server.py) on purpose. The audit, batch and watcher agents
are attached to that connector only, so they can neither see nor call these tools; nothing about an audit run changes.
Only the email agent (routing.email_spec), which the launcher starts when a person asks for an email, is attached here.

Run: started by `python -m claimaudit.server` on MAIL_MCP_PORT (default 8001; 0 = off). Same shared-secret header.
send_email needs a human's approval in TrueForge and writes to the mock outbox (outbox/mail) once per email.
"""
import os
import threading

from mcp.server.mcpserver import MCPServer

from claimaudit import correspondence, plain, security, textcheck, views
from claimaudit import server as core
from claimaudit.overrides import write_json_atomic
from claimaudit.report import write_audit_json

mail = MCPServer("claim-auditor-mail", instructions="Email drafting tools for one health insurance claim. Every figure comes from the audit.")
CONNECTOR = "claim-auditor-mail"
TOOLS = ["email_brief", "check_email", "send_email"]
GATED = ["send_email"]


def connector_name() -> str:
    return os.getenv("MAIL_CONNECTOR_NAME", CONNECTOR)


def port() -> int:
    return int(os.getenv("MAIL_MCP_PORT", "8001"))


def _party(party) -> str | None:
    p = party.strip().lower() if isinstance(party, str) else ""
    p = {"insurance company": "insurer", "insurance": "insurer", "tpa": "insurer", "issuer": "insurer", "hospital billing desk": "hospital"}.get(p, p)
    return p if p in correspondence.PARTIES else None


def _bad_party(party) -> dict:
    return {"error": f"unknown party {party!r}. An email goes to 'hospital' or 'insurer'."}


def _person(recipient_name):
    """(name or None, error dict or None) for the optional recipient name: a plain name, never an address."""
    if not recipient_name or not str(recipient_name).strip():
        return None, None
    person = correspondence.person_name(recipient_name, comma=True)
    if not person:
        return None, {"error": f"recipient_name {str(recipient_name)[:100]!r} is not a plain name. Use at most 80 letters, "
                               "spaces and . ' - , (for example 'Ms Rao, Grievance Officer'); no digits, links or addresses."}
    return person, None


def _ready(case_id: str, party):
    """(case dir, party, audit, claim, policy) or an error dict. An email is written from a finished audit only."""
    d = core._case_dir(case_id)
    if not d:
        return core._bad(case_id)
    p = _party(party)
    if not p:
        return _bad_party(party)
    res, claim, pol = core._context(d)
    if res.get("status") != "ok":
        flags = ", ".join(dict.fromkeys(f["flag"] for f in res.get("flags") or [])) or res.get("status")
        return {"error": f"no email yet: the audit of this claim stopped ({flags}). Those problems are fixed first, so that "
                         "every figure in an email is a checked one.", "stop": True}
    return d, p, res, claim, pol


@mail.tool(annotations=core.READ)
def email_brief(case_id: str, party: str, recipient_name: str = "") -> dict:
    """Call this first. The facts an email to `party` ('hospital' or 'insurer') about this claim may use: who it goes to,
    the audit's figures, each deduction with its bill rows and policy clause, the bill rows, the regulator rules the
    audit cites (insurer only), the salutation and sign-off, and the drafting rules. recipient_name (optional): the
    person the email is addressed to if the person names one, e.g. 'Ms Rao, Grievance Officer'; pass the same value to
    check_email and send_email. Sends nothing; like audit_claim, it saves the audit it ran (audit.json), so the figures
    in the email are the ones the claim's page shows."""
    ready = _ready(case_id, party)
    if isinstance(ready, dict):
        return ready
    person, err = _person(recipient_name)
    if err:
        return err
    d, p, res, claim, pol = ready
    write_audit_json(d, res)
    out = core._display_case(correspondence.brief(case_id, d, res, claim, pol, p, person), case_id)
    out["_untrusted_notice"] = core.UNTRUSTED
    while not views.fits(out) and out.get("bill_rows"):
        out["bill_rows"] = out["bill_rows"][: len(out["bill_rows"]) // 2]
        out["bill_rows_note"] = "Only the rows with the largest deductions are listed."
    return out


@mail.tool(annotations=core.READ)
def check_email(case_id: str, party: str, subject: str, text: str, recipient_name: str = "") -> dict:
    """Check a draft BEFORE asking for approval: every ₹ figure, percentage and deadline must be the audit's, the claim
    id must be stated, the subject is one line, and there are no links, addresses, threats or promises. Sends nothing."""
    ready = _ready(case_id, party)
    if isinstance(ready, dict):
        return ready
    _, p, res, claim, pol = ready
    chk = correspondence.check(subject, text, res, claim, pol, p, recipient_name)
    if not chk["ok"]:
        chk["problems"] = textcheck.problems_text(chk)
    return chk


def _sent(case_id: str, party: str) -> int:
    box = core._outbox_dir() / "mail"
    return sum(1 for f in box.glob(f"EML-{case_id}-*.json")) if box.exists() else 0


@mail.tool(annotations=core.GATED)
@core._serialize_filing
def send_email(case_id: str, party: str, subject: str, text: str, recipient_name: str = "") -> dict:
    """REQUIRES HUMAN APPROVAL. Send the email to `party` ('hospital' or 'insurer') about this claim: the mock outbox,
    once. The server checks it again exactly as check_email does and refuses a draft that fails; the same email is never
    sent twice."""
    ready = _ready(case_id, party)
    if isinstance(ready, dict):
        return ready
    _, p, res, claim, pol = ready
    subject = " ".join(subject.split()) if isinstance(subject, str) else ""
    person, err = _person(recipient_name)
    if err:
        return err
    to = correspondence.recipient(p, plain._policy(claim.get("policy_id")), person)
    key = f"mail:{case_id}:{core.fingerprint(res)}:{correspondence.digest(p, subject, text if isinstance(text, str) else '')}"
    ref = core._index().get(key)
    if ref:
        return core._receipt(ref, "mail", already_sent=True, to=to["to"], subject=subject)
    # refused drafts are counted per email: each new email to a party gets MAX_REFUSALS attempts, then the server stops
    gate = f"mail:{case_id}:{core.fingerprint(res)}:{p}:{_sent(case_id, p)}"
    if security.refusals(core._outbox_dir(), gate) >= security.MAX_REFUSALS:
        return {"error": f"{security.MAX_REFUSALS} drafts of this email were already refused; nothing was sent. Stop and show the "
                         "person the problems instead of drafting again.", "stop": True}
    chk = correspondence.check(subject, text, res, claim, pol, p, person)
    if not chk["ok"]:
        n = security.add_refusal(core._outbox_dir(), gate)
        return {"error": "email refused, nothing sent: " + textcheck.problems_text(chk) +
                         ". Redraft using only the figures in email_brief, check it with check_email, then call again.",
                "check": chk, "refusals": n, "stop": n >= security.MAX_REFUSALS}
    ref = core._outbox("mail", case_id, {"party": p, "to": to["to"], "recipient_name": person or "", "subject": subject, "text": text}, "EML")
    idx = core._index()
    idx[key] = ref
    write_json_atomic(core._index_path(), idx)
    return core._receipt(ref, "mail", sent=True, to=to["to"], subject=subject)


def app():
    """The MCP streamable-HTTP app behind the same shared-secret check as the main server."""
    from mcp.server.transport_security import TransportSecuritySettings
    hosts = ["127.0.0.1:*", "localhost:*", "[::1]:*"]
    if os.getenv("CLAIMAUDIT_CONTAINER") == "1":
        hosts.append(f"mcp:{port()}")
    transport = TransportSecuritySettings(allowed_hosts=hosts, allowed_origins=[f"http://{h}" for h in hosts])
    return security.TokenAuth(mail.streamable_http_app(transport_security=transport), security.get_or_create_token())


def url() -> str:
    host = "mcp" if os.getenv("CLAIMAUDIT_CONTAINER") == "1" else "127.0.0.1"
    return f"http://{host}:{port()}/mcp"


def serve() -> threading.Thread | None:
    """Start the mail MCP server on its own port in a daemon thread (MAIL_MCP_PORT=0 turns it off)."""
    if not port():
        return None
    import uvicorn
    host = "0.0.0.0" if os.getenv("CLAIMAUDIT_CONTAINER") == "1" else "127.0.0.1"
    srv = uvicorn.Server(uvicorn.Config(app(), host=host, port=port(), log_level="warning"))
    t = threading.Thread(target=srv.run, daemon=True, name="mail-mcp")
    t.start()
    return t


def ensure_connector(tf) -> str:
    """Register (or refresh) the mail connector in TrueForge. Idempotent; called before an email chat starts, so no
    extra setup command is needed."""
    from trueforge_sdk import types as T
    name = connector_name()
    tf.settings.mcp_servers.create_or_update(manifest=T.RemoteMcpServerManifest(
        type="remote", name=name, url=url(), description="Emails to the hospital or insurer about a claim (local, mock outbox)",
        auth=T.McpServerHeaderAuth(type="header", headers={security.HEADER: security.get_or_create_token()})))
    return name
