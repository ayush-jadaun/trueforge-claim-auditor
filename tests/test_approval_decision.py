"""A decision sent through the launcher (POST /api/sessions/{sid}/approval) reaches TrueForge in a form it accepts."""
from claimaudit import webapi

IDS = {"turn_id": "turn-1", "thread_id": "main", "tool_call_id": "call-1"}


class _Sessions:
    def __init__(self):
        self.sent = []

    def create_turn_events(self, session_id, turn_id, events):
        self.sent += events


class _TF:
    def __init__(self):
        self.sessions = _Sessions()


def _decide(monkeypatch, body, tool="send_email"):
    monkeypatch.setattr(webapi, "_turn_pending", lambda tf, sid, turn: [{"kind": "approval", "tool_name": tool, **IDS}])
    tf = _TF()
    code, out = webapi.approval(tf, "session-1", {**IDS, **body})
    assert code == 200 and out["tool_name"] == tool
    return tf.sessions.sent[-1].approval


def test_declining_without_a_reason_leaves_the_reason_out(monkeypatch):
    """TrueForge 0.188 answers 400 to reason: null ("expected string, received null"), so no reason means no field."""
    for body in ({"allow": False}, {"allow": False, "reason": "   "}):
        sent = _decide(monkeypatch, body).model_dump(mode="json", exclude_unset=True)
        assert sent == {"status": "deny"}


def test_a_reason_is_passed_on_as_typed(monkeypatch):
    sent = _decide(monkeypatch, {"allow": False, "reason": " Make it shorter. "}).model_dump(mode="json", exclude_unset=True)
    assert sent["reason"] == "Make it shorter."


def test_approving_sends_an_allow(monkeypatch):
    sent = _decide(monkeypatch, {"allow": True})
    assert type(sent).__name__ == "ApprovalAllow"
