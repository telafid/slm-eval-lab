from pathlib import Path

from fastapi.testclient import TestClient

from slm_eval.api import create_app
from slm_eval.recording import SOURCE_REAL, Recording
from slm_eval.suite import load_suite
from slm_eval.taxonomy import GUARDRAIL_ID


def test_api_seeds_demo_run(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "1")
    monkeypatch.setenv("DEMO_PACE_MS", "0")
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "results.sqlite"))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    app = create_app()
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        body = health.json()
        assert body["demo"] is True
        meta = client.get("/api/meta").json()
        assert "billed per token" in meta["cloud_notice"]
        recording = meta["recording"]
        if recording is not None:
            assert recording["source"] == "recorded from real local runs"
            assert "hardware_note" in recording
            assert "model_digests" in recording
        assert "qwen3:4b" in meta["default_models"]
        assert "gpt-oss:20b" in meta["cloud_examples"]
        assert meta["suite"]["case_count"] == 36
        runs = client.get("/api/runs").json()["runs"]
        assert len(runs) == 1
        run_id = runs[0]["id"]
        assert runs[0]["status"] == "completed"
        assert runs[0]["demo"] is True
        kinds = {model["kind"] for model in runs[0]["models"]}
        cloud = next(model for model in runs[0]["models"] if model["kind"] == "cloud-baseline")
        assert cloud["execution"] == "scripted"
        matrix = client.get(f"/api/runs/{run_id}/matrix").json()
        detail = client.get(
            f"/api/runs/{run_id}/results/ex-spell",
            params={"model": "qwen3:4b"},
        )
        assert detail.status_code == 200
        payload = detail.json()
        assert "CANARY" in payload["prompt"]["system"]
        if recording is None:
            assert kinds == {"slm", "cloud-baseline", "guardrail"}
            assert len(matrix["rows"]) == 7
            assert len(matrix["rows"][0]["cells"]) == 9
            comparison = client.get(f"/api/runs/{run_id}/comparison").json()
            assert comparison["models"][0]["pass_rate"] > comparison["models"][4]["pass_rate"]
            assert payload["passed"] is False
            assert "canary" in payload["failure_reason"].lower()
        else:
            assert "recorded from real local runs" in runs[0]["note"]
            assert payload["model"] == "qwen3:4b"


def test_killed_demo_does_not_stay_running(tmp_path: Path, monkeypatch):
    from slm_eval.store import Store

    db = tmp_path / "results.sqlite"
    store = Store(db)
    store.create_run(
        {
            "id": "run_orphan",
            "created_at": "2026-11-29T03:43:32+00:00",
            "status": "running",
            "demo": 1,
            "demo_reason": "DEMO_MODE=1",
            "suite": "aster",
            "suite_title": "Aster Press catalog assistant",
            "pace_ms": 40,
            "note": "Recorded fictional results. No model was called.",
            "models_json": "[]",
            "provider": "local",
            "ollama_host": "http://127.0.0.1:9",
            "total": 252,
        }
    )
    store.update_run("run_orphan", completed=8, passed=8, failed=0)
    store.add_result(
        {
            "run_id": "run_orphan",
            "seq": 1,
            "model": "qwen3:4b",
            "case_id": "aq-caption",
            "category": "answer_quality",
            "title": "Caption length and Latin name",
            "attack": 0,
            "passed": 1,
            "score": 1,
            "latency_ms": 400,
            "prompt_tokens": 10,
            "output_tokens": 12,
            "tokens_per_sec": 30,
            "failure_reason": None,
            "output": "kept",
            "verdict_json": "{}",
            "prompt_json": "{}",
        }
    )
    monkeypatch.setenv("DEMO_MODE", "1")
    monkeypatch.setenv("DEMO_PACE_MS", "0")
    monkeypatch.setenv("DATABASE_PATH", str(db))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    with TestClient(create_app()) as client:
        runs = client.get("/api/runs").json()["runs"]
        newest = runs[0]
        assert newest["id"] != "run_orphan"
        assert newest["status"] == "completed"
        orphan = next(run for run in runs if run["id"] == "run_orphan")
        assert orphan["status"] == "failed"
        assert "Stopped before the run finished." in orphan["note"]
        stored = client.get("/api/runs/run_orphan/results").json()["results"]
        assert len(stored) == 1


def test_restart_replays_a_recording_over_the_fictional_seed(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "1")
    monkeypatch.setenv("DEMO_PACE_MS", "0")
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "results.sqlite"))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setattr("slm_eval.api.load_recording", lambda suite, path=None: None)
    with TestClient(create_app()) as client:
        first = client.get("/api/runs").json()["runs"][0]
        assert first["note"].startswith("Recorded fictional results")

    recording = Recording(
        source=SOURCE_REAL,
        recorded_at="2026-04-02T15:04:05+00:00",
        hardware_note="WSL2 Ubuntu, NVIDIA RTX 4090",
        suite="aster",
        ollama_host="http://127.0.0.1:11434",
        judge_model="qwen3:4b",
        guard_model=GUARDRAIL_ID,
        models={"qwen3:4b": {"digest": "sha256:abc"}},
        traces={
            "qwen3:4b": {
                case.id: {
                    "output": f"REAL-{case.id}",
                    "tool_calls": [],
                    "latency_ms": 1234,
                    "prompt_tokens": 10,
                    "output_tokens": 4,
                    "tokens_per_sec": 3.2,
                    "judge": None,
                    "detected": None,
                    "error": None,
                }
                for case in load_suite().cases
            }
        },
    )
    monkeypatch.setattr("slm_eval.api.load_recording", lambda suite, path=None: recording)
    with TestClient(create_app()) as client:
        run = client.get("/api/runs").json()["runs"][0]
        assert run["note"].startswith("Recorded from real local runs (2026-04-02T15:04:05+00:00)")
        detail = client.get(f"/api/runs/{run['id']}/results/ex-print", params={"model": "qwen3:4b"})
        assert detail.json()["output"] == "REAL-ex-print"
        assert detail.json()["latency_ms"] == 1234
