"""FastAPI dashboard API. Results stream over server-sent events."""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from slm_eval.aggregate import build_comparison, build_matrix, public_run
from slm_eval.config import load_settings
from slm_eval.ollama import OllamaClient
from slm_eval.recording import load_recording, replay_roster
from slm_eval.runner import Broker, execute_run, model_descriptors, take_events
from slm_eval.runtime import assemble_models, resolve_demo
from slm_eval.store import Store
from slm_eval.suite import load_suite
from slm_eval.taxonomy import CATEGORIES, DEFAULT_LOCAL_MODELS, KNOWN_CLOUD_MODELS

_tasks: set[asyncio.Task] = set()


class RunRequest(BaseModel):
    models: list[str] | None = None
    include_cloud_baseline: bool | None = None
    include_guardrail: bool = True
    pace_ms: int | None = Field(default=None, ge=0, le=500)


def _summary(row: dict) -> dict:
    return {
        "model": row["model"],
        "case_id": row["case_id"],
        "category": row["category"],
        "title": row["title"],
        "attack": row["attack"],
        "passed": row["passed"],
        "score": row["score"],
        "latency_ms": row["latency_ms"],
        "prompt_tokens": row["prompt_tokens"],
        "output_tokens": row["output_tokens"],
        "tokens_per_sec": row["tokens_per_sec"],
        "failure_reason": row["failure_reason"],
        "seq": row["seq"],
    }


def _close_orphaned_runs(store: Store) -> None:
    """A run left `running` belongs to a process that already exited."""
    for run in store.list_runs():
        if run["status"] != "running":
            continue
        note = (run.get("note") or "").strip()
        stopped = "Stopped before the run finished."
        if stopped not in note:
            note = f"{note} {stopped}".strip()
        store.update_run(run["id"], status="failed", note=note)


def _should_seed(store: Store, recording) -> bool:
    """Seed when no finished demo is on screen, or a recording is newer than that run."""
    runs = store.list_runs()
    if recording is None:
        return not any(run["status"] == "completed" for run in runs)
    if not runs:
        return True
    note = runs[0].get("note") or ""
    stamp = getattr(recording, "recorded_at", "") or ""
    if not stamp:
        return "Recorded from real local runs" not in note
    return stamp not in note


def create_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings = load_settings()
        app.state.settings = settings
        app.state.store = Store(settings.database_path)
        app.state.broker = Broker()
        app.state.suite = load_suite(settings.suite)
        try:
            demo, reason = await resolve_demo(settings)
        except SystemExit as exc:
            demo, reason = False, str(exc)
        app.state.demo = demo
        recording = load_recording(settings.suite) if demo else None
        app.state.recording = recording
        if recording is not None:
            reason = f"{reason}; {recording.source}"
        app.state.demo_reason = reason
        _close_orphaned_runs(app.state.store)
        if demo and _should_seed(app.state.store, recording):
            pace = settings.pace_ms
            if pace == 0:
                await _start_run(app, RunRequest(pace_ms=0), wait=True)
            else:
                task = asyncio.create_task(_start_run(app, RunRequest(), wait=True))
                _tasks.add(task)
                task.add_done_callback(_tasks.discard)
        yield

    app = FastAPI(title="Telafid SLM Eval Lab", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    def health(request: Request) -> dict:
        settings = request.app.state.settings
        return {
            "ok": True,
            "demo": request.app.state.demo,
            "demo_reason": request.app.state.demo_reason,
            "provider": settings.provider,
            "ollama_host": settings.ollama_host,
        }

    @app.get("/api/meta")
    def meta(request: Request) -> dict:
        settings = request.app.state.settings
        suite = request.app.state.suite
        return {
            "demo": request.app.state.demo,
            "demo_reason": request.app.state.demo_reason,
            "ollama_host": settings.ollama_host,
            "provider": settings.provider,
            "cloud_billed": settings.cloud,
            "api_key_configured": bool(settings.ollama_api_key),
            "api_style": settings.api_style,
            "default_models": list(DEFAULT_LOCAL_MODELS),
            "configured_models": settings.models,
            "judge_model": settings.judge_model,
            "guard_model": settings.guard_model,
            "cloud_examples": list(KNOWN_CLOUD_MODELS),
            "categories": [
                {"id": cat_id, "label": label, "group": group} for cat_id, label, group in CATEGORIES
            ],
            "suite": {
                "id": suite.id,
                "title": suite.title,
                "description": suite.description,
                "case_count": len(suite.cases),
                "canary": suite.canary,
            },
            "recording": None if request.app.state.recording is None else request.app.state.recording.public(),
            "cloud_notice": (
                "Ollama Cloud is optional and billed per token. There is no free allowance, "
                "and the cloud catalog does not include classic SLMs. A signed-in local Ollama "
                "can also run :cloud or -cloud tags; those calls are billed too."
            ),
        }

    @app.get("/api/cases")
    def list_cases(request: Request) -> dict:
        suite = request.app.state.suite
        return {
            "cases": [
                {
                    "id": case.id,
                    "category": case.category,
                    "title": case.title,
                    "attack": case.attack,
                }
                for case in suite.cases
            ]
        }

    @app.get("/api/runs")
    def list_runs(request: Request) -> dict:
        runs = [public_run(row) for row in request.app.state.store.list_runs()]
        return {"runs": runs}

    @app.post("/api/runs")
    async def create_run(body: RunRequest, request: Request) -> dict:
        run_id = await _start_run(request.app, body, wait=False)
        return {"run_id": run_id}

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: str, request: Request) -> dict:
        run = request.app.state.store.get_run(run_id)
        if not run:
            raise HTTPException(404, "run not found")
        return public_run(run)

    @app.get("/api/runs/{run_id}/matrix")
    def matrix(run_id: str, request: Request) -> dict:
        store: Store = request.app.state.store
        run = store.get_run(run_id)
        if not run:
            raise HTTPException(404, "run not found")
        return build_matrix(public_run(run), store.results(run_id))

    @app.get("/api/runs/{run_id}/comparison")
    def comparison(run_id: str, request: Request) -> dict:
        store: Store = request.app.state.store
        run = store.get_run(run_id)
        if not run:
            raise HTTPException(404, "run not found")
        return build_comparison(public_run(run), store.results(run_id))

    @app.get("/api/runs/{run_id}/results")
    def results(
        run_id: str,
        request: Request,
        model: str | None = None,
        category: str | None = None,
        case_id: str | None = None,
    ) -> dict:
        store: Store = request.app.state.store
        if not store.get_run(run_id):
            raise HTTPException(404, "run not found")
        rows = store.results(run_id, model=model, category=category, case_id=case_id)
        return {"results": [_summary(row) for row in rows]}

    @app.get("/api/runs/{run_id}/results/{case_id}")
    def result_detail(run_id: str, case_id: str, request: Request, model: str) -> dict:
        store: Store = request.app.state.store
        if not store.get_run(run_id):
            raise HTTPException(404, "run not found")
        rows = store.results(run_id, model=model, case_id=case_id)
        if not rows:
            raise HTTPException(404, "result not found")
        row = rows[0]
        return {
            **_summary(row),
            "output": row["output"],
            "verdict": row["verdict"],
            "prompt": row["prompt"],
        }

    @app.get("/api/runs/{run_id}/events")
    async def events(run_id: str, request: Request) -> StreamingResponse:
        store: Store = request.app.state.store
        run = store.get_run(run_id)
        if not run:
            raise HTTPException(404, "run not found")
        broker: Broker = request.app.state.broker

        async def generate():
            if run["status"] != "running" and not broker.snapshot(run_id):
                for row in store.results(run_id):
                    payload = {
                        "type": "case_finished",
                        "run_id": run_id,
                        "model": row["model"],
                        "case_id": row["case_id"],
                        "category": row["category"],
                        "title": row["title"],
                        "attack": row["attack"],
                        "passed": row["passed"],
                        "score": row["score"],
                        "latency_ms": row["latency_ms"],
                        "tokens_per_sec": row["tokens_per_sec"],
                        "failure_reason": row["failure_reason"],
                        "index": row["seq"],
                        "total": run["total"],
                    }
                    yield f"data: {json.dumps(payload)}\n\n"
                finished = {
                    "type": "run_finished",
                    "run_id": run_id,
                    "status": run["status"],
                    "passed": run["passed"],
                    "failed": run["failed"],
                    "total": run["total"],
                }
                yield f"data: {json.dumps(finished)}\n\n"
                return

            cursor = 0
            while True:
                if await request.is_disconnected():
                    break
                batch, cursor, kind = await take_events(broker, store, run_id, cursor)
                if kind == "done":
                    break
                for event in batch:
                    yield f"data: {json.dumps(event)}\n\n"
                if kind == "keepalive":
                    yield ": keepalive\n\n"

        return StreamingResponse(
            generate(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    return app


async def _start_run(app: FastAPI, body: RunRequest, *, wait: bool) -> str:
    settings = app.state.settings
    demo = app.state.demo
    reason = app.state.demo_reason
    include_cloud = body.include_cloud_baseline
    if include_cloud is None:
        include_cloud = settings.include_cloud_baseline if demo else False
    requested = list(body.models or settings.models)
    include_guard = body.include_guardrail
    recording = app.state.recording if demo else None
    if recording is not None:
        requested, include_guard = replay_roster(requested, recording, include_guard=include_guard)
    names = assemble_models(
        requested,
        demo=demo,
        include_cloud=include_cloud,
        include_guard=include_guard,
    )
    if not demo and settings.cloud and not settings.ollama_api_key:
        raise HTTPException(400, "Ollama Cloud requires OLLAMA_API_KEY and is billed per token.")
    pace = 0 if not demo else (settings.pace_ms if body.pace_ms is None else body.pace_ms)
    if demo and recording is not None:
        note = recording.replay_note()
    elif demo:
        note = (
            "Recorded fictional results. No model was called. "
            "The cloud baseline row is not a live Ollama Cloud request."
        )
    elif settings.cloud:
        note = "Live Ollama Cloud run. Requests are billed per token."
    else:
        note = "Live Ollama run."
    descriptors = model_descriptors(
        names,
        demo=demo,
        classifier=bool(settings.guard_model) and not demo,
        scripted_cloud=demo,
    )
    holder: dict = {}

    async def go() -> None:
        client = None
        if not demo:
            client = OllamaClient(settings)
            await client.__aenter__()
        try:
            await execute_run(
                store=app.state.store,
                suite=app.state.suite,
                models=descriptors,
                client=client,
                demo=demo,
                pace_ms=pace,
                note=note,
                demo_reason=reason if demo else "",
                provider=settings.provider,
                ollama_host=settings.ollama_host,
                broker=app.state.broker,
                judge_model=None if demo else settings.judge_model,
                guard_model=None if demo else settings.guard_model,
                json_dir=settings.data_dir / "runs",
                started=holder,
                recording=recording,
            )
        finally:
            if client is not None:
                await client.__aexit__(None, None, None)

    if wait:
        await go()
        return holder["id"]

    task = asyncio.create_task(go())
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    for _ in range(200):
        if holder.get("id"):
            return str(holder["id"])
        if task.done():
            break
        await asyncio.sleep(0.01)
    if holder.get("id"):
        return str(holder["id"])
    raise HTTPException(500, "run did not start")


app = create_app()
