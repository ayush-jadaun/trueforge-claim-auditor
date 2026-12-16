"""Deployment: the public HTTPS origin can start runs; any other site still cannot."""
import http.client
import json
import socket

import pytest

from claimaudit import launcher


@pytest.fixture
def post(monkeypatch):
    monkeypatch.delenv("CLAIMAUDIT_CONTAINER", raising=False)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    httpd = launcher.serve(port)

    def _post(origin):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
        try:
            c.request("POST", "/api/verify", json.dumps({"case_id": "nope", "text": "x"}).encode(),
                      {"Content-Type": "application/json", "Origin": origin, "Host": "localhost:4173"})
            return c.getresponse().status
        finally:
            c.close()

    yield _post
    httpd.shutdown()
    httpd.server_close()


def test_deployed_origin_is_allowed_only_when_configured(post, monkeypatch):
    public = "https://bimaaudit-demo.centralindia.cloudapp.azure.com"
    assert post(public) == 403  # not configured: refused
    monkeypatch.setenv("LAUNCHER_ALLOWED_ORIGINS", f"{public}, https://other.example ")
    assert post(public) != 403
    assert post("https://evil.example") == 403  # any other site is still refused
    assert post("http://localhost:4173") != 403  # local pages keep working
