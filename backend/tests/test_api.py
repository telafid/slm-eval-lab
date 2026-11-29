from pathlib import Path

from fastapi.testclient import TestClient

from slm_eval.api import create_app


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
