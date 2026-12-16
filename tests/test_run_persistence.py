"""Runs survive a launcher restart (claimaudit/launcher.py save_runs / load_runs)."""
import json

import pytest

from claimaudit import launcher


@pytest.fixture
def runs(monkeypatch):
    monkeypatch.setattr(launcher, "RUNS", {})
    return launcher.RUNS


def _restart(monkeypatch):
    monkeypatch.setattr(launcher, "RUNS", {})
    return launcher.RUNS


def test_round_trip_and_in_flight_run_is_interrupted(runs, tmp_path, monkeypatch):
    done = launcher.new_run("sample-normal", "Audit claim sample-normal")
    done.update(state="done", step="finished", result_line="Result: underpaid")
    waiting = launcher.new_run("sample-hard", "Audit claim sample-hard")
    waiting.update(state="waiting_approval", step="waiting for your approval in TrueForge")
    f = tmp_path / "runs.json"
    launcher.save_runs(f)

    runs = _restart(monkeypatch)
    assert launcher.load_runs(f) == 2
    assert runs[done["run_id"]]["state"] == "done"
    assert runs[done["run_id"]]["result_line"] == "Result: underpaid"
    w = runs[waiting["run_id"]]
    assert w["state"] == "failed" and w["step"] == "interrupted by a restart" and "Start it again" in w["error"]
    assert launcher._public(w)["run_id"] == waiting["run_id"]  # still served by /api/runs


@pytest.mark.parametrize("content", ["{not json", '{"a": 1}', "[1, 2]"])
def test_corrupt_file_is_tolerated(runs, tmp_path, content):
    f = tmp_path / "runs.json"
    f.write_text(content, encoding="utf-8")
    assert launcher.load_runs(f) == 0
    assert runs == {}
    assert launcher.load_runs(tmp_path / "missing.json") == 0


def test_keeps_only_newest(runs, tmp_path):
    for i in range(launcher.KEEP_RUNS + 10):
        launcher.new_run("sample-normal", "Audit claim sample-normal")["started"] = 1000.0 + i
    f = tmp_path / "runs.json"
    launcher.save_runs(f)
    saved = json.loads(f.read_text(encoding="utf-8"))
    assert len(saved) == launcher.KEEP_RUNS
    assert min(r["started"] for r in saved) == 1010.0
