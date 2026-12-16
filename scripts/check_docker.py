"""Check the published Docker app. --live also spends model credits on one read-only policy lookup."""
import argparse
import json
import time
import urllib.request

BASE = "http://127.0.0.1:4173"


def request(path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, headers={"Content-Type": "application/json", "Origin": BASE})
    with urllib.request.urlopen(req, timeout=15) as response:
        return json.load(response)


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    require(request("/api/health").get("ok"), "Launcher unavailable")
    cache = request("/api/cache")["backend"]
    require(cache in ("judge", "redis"), f"Unexpected cache mode: {cache}")
    config = request("/api/config")
    expected = {m["name"] for m in config["models"]}
    if config.get("easy_model"):
        expected.add(config["easy_model"])
    models = {m["name"] for m in request("/tf/api/v1/models")["data"]}
    require(expected and expected <= models, f"Check model registrations: {sorted(expected - models)}")
    require("data" in request("/tf/api/v1/sessions?limit=1"), "TrueForge session proxy unavailable")
    print(f"Launcher OK; cache: {cache}; configured models: {len(expected)}; cases: {len(request('/api/cases'))}")
    if not args.live:
        return
    require(cache == "redis", "Turn off judge mode for a live Redis replay test.")
    body = {"policy_id": "basic", "instruction": "Give me a short summary of this policy"}
    run = request("/api/runs", {**body, "fresh": True})
    deadline = time.monotonic() + 180
    while run["state"] in ("queued", "running") and time.monotonic() < deadline:
        time.sleep(1)
        run = request("/api/runs/" + run["run_id"])
    require(run["state"] == "done" and run["session_id"] and not run["cached"], "Fresh policy lookup failed")
    print(f"Live session: {run['session_id']} ({run['elapsed']} s)")
    hit = request("/api/runs", body)
    require(hit["cached"] and hit["saved"]["source"] == "Redis" and not hit["session_id"]
            and hit["tokens_in"] == hit["tokens_out"] == 0 and hit["answer"], "Expected a zero-token Redis replay")
    print(f"Redis hit: {hit['elapsed']} s, no new session or model tokens")


if __name__ == "__main__":
    main()
