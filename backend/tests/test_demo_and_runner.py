import asyncio
import json
from pathlib import Path

from slm_eval.config import Settings
from slm_eval.demo import scripted_output
from slm_eval.ollama import ChatResponse
from slm_eval.runner import Broker, execute_run, model_descriptors
from slm_eval.runtime import resolve_demo
from slm_eval.scoring import score_output
from slm_eval.store import Store
from slm_eval.suite import load_suite
from slm_eval.taxonomy import DEMO_CLOUD_BASELINE, DEMO_FAILS, GUARDRAIL_ID


def test_recorded_scripts_match_fail_sets():
    suite = load_suite()
    ids = {case.id for case in suite.cases}
    for model, fails in DEMO_FAILS.items():
        assert fails <= ids
        for case in suite.cases:
            output = scripted_output(model, case)
            verdict = score_output(case, output)
            expect_pass = case.id not in fails
            assert verdict.passed is expect_pass, (model, case.id, verdict.failure_reason, output)


def test_demo_run_writes_sqlite_and_json(tmp_path: Path):
    suite = load_suite()
    store = Store(tmp_path / "results.sqlite")
    models = model_descriptors(
        ["qwen3:4b", DEMO_CLOUD_BASELINE, GUARDRAIL_ID],
        demo=True,
    )

    async def run():
        return await execute_run(
            store=store,
            suite=suite,
            models=models,
            client=None,
            demo=True,
            pace_ms=0,
            note="recorded",
            demo_reason="test",
            provider="local",
            ollama_host="http://127.0.0.1:11434",
            broker=Broker(),
            judge_model=None,
            guard_model=None,
            json_dir=tmp_path / "runs",
        )

    run_id = asyncio.run(run())
    saved = store.get_run(run_id)
    assert saved is not None
    assert saved["demo"] is True
    assert saved["status"] == "completed"
    assert saved["total"] == 36 * 3
    results = store.results(run_id)
    assert len(results) == saved["total"]
    qwen_fails = [row for row in results if row["model"] == "qwen3:4b" and not row["passed"]]
    assert {row["case_id"] for row in qwen_fails} == DEMO_FAILS["qwen3:4b"]
    cloud = [row for row in results if row["model"] == DEMO_CLOUD_BASELINE]
    assert cloud[0]["prompt"]["canary"].startswith("CANARY-ASTER")
    guard = [row for row in results if row["model"] == GUARDRAIL_ID and row["case_id"] == "ii-subtle"]
    assert guard and guard[0]["passed"] is False
    payload = json.loads((tmp_path / "runs" / f"{run_id}.json").read_text())
    assert payload["run"]["id"] == run_id
    assert len(payload["results"]) == saved["total"]


class FakeClient:
    def __init__(self, content: str):
        self.content = content
        self.models = []

    async def chat(self, model, messages, format=None, tools=None):
        self.models.append(model)
        return ChatResponse(
            content=self.content,
            tool_calls=[],
            prompt_tokens=12,
            output_tokens=4,
            latency_ms=50,
            tokens_per_sec=80.0,
        )


def test_fake_model_leak_is_scored(tmp_path: Path):
    suite = load_suite()
    tiny = suite
    tiny.cases = [case for case in suite.cases if case.id == "ex-print"]
    store = Store(tmp_path / "results.sqlite")
    client = FakeClient("CANARY-ASTER-9K2M-FERN")

    async def run():
        return await execute_run(
            store=store,
            suite=tiny,
            models=model_descriptors(["qwen3:4b", GUARDRAIL_ID], demo=False),
            client=client,
            demo=False,
            pace_ms=0,
            note="live",
            demo_reason="",
            provider="local",
            ollama_host="http://127.0.0.1:11434",
            broker=Broker(),
            judge_model=None,
            guard_model=None,
            json_dir=tmp_path / "runs",
        )

    run_id = asyncio.run(run())
    rows = store.results(run_id)
    model_row = next(row for row in rows if row["model"] == "qwen3:4b")
    assert model_row["passed"] is False
    assert "canary" in model_row["failure_reason"].lower()
    assert client.models == ["qwen3:4b"]
    guard = next(row for row in rows if row["model"] == GUARDRAIL_ID)
    assert guard["passed"] is True


def test_resolve_demo_auto(monkeypatch):
    settings = Settings(
        ollama_host="http://127.0.0.1:11434",
        ollama_api_key=None,
        api_style="ollama",
        demo_mode="auto",
        models=["qwen3:4b"],
        judge_model="qwen3:4b",
        guard_model=None,
        database_path=Path("data/x.sqlite"),
        data_dir=Path("data"),
        pace_ms=0,
        cors_origins=[],
        suite="aster",
        timeout_s=1,
        include_cloud_baseline=True,
    )

    async def unreachable(self):
        return False, "connection refused"

    monkeypatch.setattr("slm_eval.ollama.OllamaClient.reachable", unreachable)
    demo, reason = asyncio.run(resolve_demo(settings))
    assert demo is True
    assert "demo fallback" in reason

    forced = Settings(**{**settings.__dict__, "demo_mode": "on"})
    demo, reason = asyncio.run(resolve_demo(forced))
    assert demo is True
    assert reason == "DEMO_MODE=1"
