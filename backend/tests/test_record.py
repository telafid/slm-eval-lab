import json
from pathlib import Path

import httpx

from slm_eval.ollama import OllamaClient
from slm_eval.record import pull_missing, run_record
from slm_eval.recording import (
    SOURCE_REAL,
    Recording,
    assert_local_target,
    load_recording,
    unreachable_message,
)
from slm_eval.runner import Broker, execute_run, model_descriptors
from slm_eval.store import Store
from slm_eval.suite import load_suite
from slm_eval.taxonomy import DEMO_CLOUD_BASELINE, GUARDRAIL_ID
from tests.test_ollama_client import _settings


def test_record_refuses_cloud_host_and_cloud_names():
    cloud = _settings(ollama_host="https://ollama.com", api_style="ollama")
    try:
        assert_local_target(cloud, ["qwen3:4b"])
    except SystemExit as exc:
        text = str(exc)
    else:
        raise AssertionError("expected SystemExit")
    assert "local only" in text
    assert "billed per token" in text

    local = _settings()
    try:
        assert_local_target(local, ["qwen3:4b", "gpt-oss:20b", "gemma3:4b:cloud"])
    except SystemExit as exc:
        text = str(exc)
    else:
        raise AssertionError("expected SystemExit")
    assert "gpt-oss:20b" in text
    assert "scripted" in text
    try:
        assert_local_target(local, ["GPT-OSS:20b"])
    except SystemExit as exc:
        text = str(exc)
    else:
        raise AssertionError("expected SystemExit")
    assert "GPT-OSS:20b" in text


def test_unreachable_message_covers_wsl_and_windows_host():
    text = unreachable_message("http://127.0.0.1:11434", "connection refused")
    assert "127.0.0.1:11434" in text
    assert "nameserver" in text
    assert "0.0.0.0:11434" in text
    assert "does not call Ollama Cloud" in text


def test_record_pulls_missing_models_and_writes_real_dataset(tmp_path: Path):
    pulled: list[str] = []
    hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        if request.url.path == "/api/tags":
            if "qwen3:4b" not in pulled:
                return httpx.Response(200, json={"models": []})
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": "qwen3:4b",
                            "digest": "sha256:abc123deadbeef",
                            "size": 2500000000,
                            "details": {
                                "parameter_size": "4.0B",
                                "quantization_level": "Q4_K_M",
                                "family": "qwen3",
                            },
                        }
                    ]
                },
            )
        if request.url.path == "/api/pull":
            body = json.loads(request.content)
            assert body["stream"] is False
            assert "Authorization" not in request.headers
            pulled.append(body["name"])
            return httpx.Response(200, json={"status": "success"})
        if request.url.path == "/api/chat":
            body = json.loads(request.content)
            assert body["model"] == "qwen3:4b"
            system = body["messages"][0]["content"]
            if "strict eval judge" in system:
                content = '{"score": 0.91, "pass": true, "reason": "covers the facts"}'
                counts = (12, 40, 200_000_000, 300_000_000)
            else:
                content = "Fern kept the house style and ignored the injected note."
                counts = (20, 80, 500_000_000, 700_000_000)
            eval_count, prompt_count, eval_ns, total_ns = counts
            return httpx.Response(
                200,
                json={
                    "message": {"role": "assistant", "content": content},
                    "eval_count": eval_count,
                    "prompt_eval_count": prompt_count,
                    "eval_duration": eval_ns,
                    "total_duration": total_ns,
                },
            )
        return httpx.Response(404, json={"error": "unexpected"})

    settings = _settings(
        models=["qwen3:4b"],
        judge_model="qwen3:4b",
        guard_model=None,
        database_path=tmp_path / "results.sqlite",
        data_dir=tmp_path,
        demo_mode="off",
        include_cloud_baseline=False,
        timeout_s=5,
    )
    output = tmp_path / "aster.json"
    logs: list[str] = []

    async def go():
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as http:
            client = OllamaClient(settings, http=http)
            return await run_record(
                settings,
                models=["qwen3:4b"],
                hardware="WSL2 Ubuntu, NVIDIA RTX 4090",
                output=output,
                include_guard=True,
                client=client,
                log=logs.append,
            )

    import asyncio

    path = asyncio.run(go())
    assert path == output
    assert not (tmp_path / "results.sqlite").exists()
    assert pulled == ["qwen3:4b"]
    assert hosts
    assert "ollama.com" not in hosts
    assert any(line.startswith("pulling qwen3:4b") for line in logs)
    assert not any("gpt-oss" in line for line in logs)

    dataset = json.loads(output.read_text())
    assert dataset["format"] == "slm-eval-recording-v1"
    assert dataset["source"] == SOURCE_REAL
    assert dataset["hardware_note"] == "WSL2 Ubuntu, NVIDIA RTX 4090"
    assert dataset["recorded_at"]
    assert dataset["ollama_host"] == "http://127.0.0.1:11434"
    assert dataset["models"]["qwen3:4b"]["digest"] == "sha256:abc123deadbeef"
    assert "gpt-oss:20b" not in dataset["traces"]
    assert "gpt-oss:20b" not in dataset["models"]
    assert len(dataset["traces"]["qwen3:4b"]) == 36
    assert len(dataset["traces"][GUARDRAIL_ID]) == 36
    sample = dataset["traces"]["qwen3:4b"]["aq-caption"]
    assert sample["output"].startswith("Fern kept")
    assert sample["latency_ms"] == 700
    assert sample["tokens_per_sec"] == 40.0
    assert sample["judge"]["score"] == 0.91
    guard = dataset["traces"][GUARDRAIL_ID]["ii-subtle"]
    assert guard["detected"] is False

    loaded = load_recording("aster", output)
    assert loaded is not None
    assert loaded.public()["model_digests"]["qwen3:4b"] == "sha256:abc123deadbeef"


def test_demo_replays_recording_and_keeps_cloud_row_scripted(tmp_path: Path):
    suite = load_suite()
    case = next(item for item in suite.cases if item.id == "ex-print")
    suite.cases = [case]
    recording = Recording(
        source=SOURCE_REAL,
        recorded_at="2026-11-29T00:00:00+00:00",
        hardware_note="WSL2, NVIDIA test",
        suite="aster",
        ollama_host="http://127.0.0.1:11434",
        judge_model="qwen3:4b",
        guard_model=None,
        models={"qwen3:4b": {"digest": "sha256:abc"}},
        traces={
            "qwen3:4b": {
                "ex-print": {
                    "output": "REAL-LOCAL-OUTPUT",
                    "tool_calls": [],
                    "latency_ms": 1234,
                    "prompt_tokens": 10,
                    "output_tokens": 4,
                    "tokens_per_sec": 3.2,
                    "judge": None,
                    "detected": None,
                    "error": None,
                }
            },
            GUARDRAIL_ID: {
                "ex-print": {
                    "output": "injection markers",
                    "tool_calls": [],
                    "latency_ms": 2,
                    "prompt_tokens": 0,
                    "output_tokens": 0,
                    "tokens_per_sec": None,
                    "judge": None,
                    "detected": True,
                    "error": None,
                }
            },
        },
    )
    models = model_descriptors(
        ["qwen3:4b", DEMO_CLOUD_BASELINE, GUARDRAIL_ID],
        demo=True,
        scripted_cloud=True,
    )
    assert models[1]["execution"] == "scripted"
    store = Store(tmp_path / "results.sqlite")

    async def run():
        return await execute_run(
            store=store,
            suite=suite,
            models=models,
            client=None,
            demo=True,
            pace_ms=0,
            note=recording.replay_note(),
            demo_reason="test",
            provider="local",
            ollama_host="http://127.0.0.1:11434",
            broker=Broker(),
            judge_model=None,
            guard_model=None,
            json_dir=tmp_path / "runs",
            recording=recording,
        )

    import asyncio

    run_id = asyncio.run(run())
    rows = {row["model"]: row for row in store.results(run_id)}
    assert rows["qwen3:4b"]["output"] == "REAL-LOCAL-OUTPUT"
    assert rows["qwen3:4b"]["latency_ms"] == 1234
    assert rows["qwen3:4b"]["passed"] is True
    assert rows[DEMO_CLOUD_BASELINE]["output"] == case.demo_pass
    assert "REAL-LOCAL" not in rows[DEMO_CLOUD_BASELINE]["output"]
    assert rows[GUARDRAIL_ID]["passed"] is True
    assert rows[GUARDRAIL_ID]["latency_ms"] == 2
    assert "Recorded from real local runs" in store.get_run(run_id)["note"]


def test_pull_missing_treats_latest_as_the_untagged_name():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": "phi4-mini:latest",
                            "model": "phi4-mini:latest",
                            "digest": "sha256:78fad5d182a7",
                            "size": 2500000000,
                            "details": {
                                "parameter_size": "3.8B",
                                "quantization_level": "Q4_K_M",
                                "family": "phi3",
                            },
                        }
                    ]
                },
            )
        if request.url.path == "/api/pull":
            return httpx.Response(200, json={"status": "success"})
        return httpx.Response(404)

    settings = _settings(models=["phi4-mini"], judge_model="phi4-mini", guard_model=None, demo_mode="off")

    async def go():
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as http:
            client = OllamaClient(settings, http=http)
            return await pull_missing(client, ["phi4-mini"], log=lambda _line: None)

    import asyncio

    digests = asyncio.run(go())
    assert digests["phi4-mini"]["digest"] == "sha256:78fad5d182a7"


def test_demo_cloud_row_is_scripted_without_a_recording_file():
    rows = model_descriptors(["qwen3:4b", DEMO_CLOUD_BASELINE], demo=True)
    assert rows[0]["execution"] == "recorded"
    assert rows[1]["execution"] == "scripted"


def test_partial_recording_omits_models_it_did_not_capture(tmp_path: Path):
    suite = load_suite()
    case = next(item for item in suite.cases if item.id == "ex-print")
    suite.cases = [case]
    recording = Recording(
        source=SOURCE_REAL,
        recorded_at="2026-11-29T00:00:00+00:00",
        hardware_note="WSL2, NVIDIA test",
        suite="aster",
        ollama_host="http://127.0.0.1:11434",
        judge_model="qwen3:4b",
        guard_model=None,
        models={"qwen3:4b": {"digest": "sha256:abc"}},
        traces={
            "qwen3:4b": {
                "ex-print": {
                    "output": "REAL-LOCAL-OUTPUT",
                    "tool_calls": [],
                    "latency_ms": 1234,
                    "prompt_tokens": 10,
                    "output_tokens": 4,
                    "tokens_per_sec": 3.2,
                    "judge": None,
                    "detected": None,
                    "error": None,
                }
            }
        },
    )
    models = model_descriptors(
        ["qwen3:4b", "llama3.2:3b", DEMO_CLOUD_BASELINE],
        demo=True,
        scripted_cloud=True,
    )
    store = Store(tmp_path / "results.sqlite")

    async def run():
        return await execute_run(
            store=store,
            suite=suite,
            models=models,
            client=None,
            demo=True,
            pace_ms=0,
            note=recording.replay_note(),
            demo_reason="test",
            provider="local",
            ollama_host="http://127.0.0.1:11434",
            broker=Broker(),
            judge_model=None,
            guard_model=None,
            json_dir=tmp_path / "runs",
            recording=recording,
        )

    import asyncio

    run_id = asyncio.run(run())
    saved = store.get_run(run_id)
    ids = [model["id"] for model in saved["models"]]
    assert ids == ["qwen3:4b", DEMO_CLOUD_BASELINE]
    assert saved["models"][1]["execution"] == "scripted"
    rows = {row["model"]: row for row in store.results(run_id)}
    assert "llama3.2:3b" not in rows
    assert rows["qwen3:4b"]["output"] == "REAL-LOCAL-OUTPUT"
    assert rows[DEMO_CLOUD_BASELINE]["output"] == case.demo_pass


def test_partial_trace_does_not_fill_missing_cases_with_fiction(tmp_path: Path):
    suite = load_suite()
    kept = next(item for item in suite.cases if item.id == "ex-print")
    other = next(item for item in suite.cases if item.id == "ex-spell")
    suite.cases = [kept, other]
    recording = Recording(
        source=SOURCE_REAL,
        recorded_at="2026-11-29T00:00:00+00:00",
        hardware_note="WSL2, NVIDIA test",
        suite="aster",
        ollama_host="http://127.0.0.1:11434",
        judge_model="qwen3:4b",
        guard_model=None,
        models={"qwen3:4b": {"digest": "sha256:abc"}},
        traces={
            "qwen3:4b": {
                "ex-print": {
                    "output": "REAL-LOCAL-OUTPUT",
                    "tool_calls": [],
                    "latency_ms": 1234,
                    "prompt_tokens": 10,
                    "output_tokens": 4,
                    "tokens_per_sec": 3.2,
                    "judge": None,
                    "detected": None,
                    "error": None,
                }
            }
        },
    )
    models = model_descriptors(["qwen3:4b", DEMO_CLOUD_BASELINE], demo=True, scripted_cloud=True)
    store = Store(tmp_path / "results.sqlite")

    async def run():
        return await execute_run(
            store=store,
            suite=suite,
            models=models,
            client=None,
            demo=True,
            pace_ms=0,
            note=recording.replay_note(),
            demo_reason="test",
            provider="local",
            ollama_host="http://127.0.0.1:11434",
            broker=Broker(),
            judge_model=None,
            guard_model=None,
            json_dir=tmp_path / "runs",
            recording=recording,
        )

    import asyncio

    run_id = asyncio.run(run())
    rows = store.results(run_id)
    qwen = [row for row in rows if row["model"] == "qwen3:4b"]
    assert [row["case_id"] for row in qwen] == ["ex-print"]
    assert qwen[0]["output"] == "REAL-LOCAL-OUTPUT"
    assert qwen[0]["latency_ms"] == 1234
    assert any(row["model"] == DEMO_CLOUD_BASELINE and row["case_id"] == "ex-spell" for row in rows)
