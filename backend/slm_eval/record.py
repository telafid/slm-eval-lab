"""Pull local models, run the suite, and write the demo recording."""

from __future__ import annotations

import tempfile
from datetime import datetime, timezone
from pathlib import Path

from slm_eval.config import Settings
from slm_eval.ollama import ModelError, OllamaClient
from slm_eval.recording import (
    assert_local_target,
    build_dataset,
    detect_hardware,
    recording_path,
    unreachable_message,
    write_recording,
)
from slm_eval.runner import Broker, execute_run, model_descriptors
from slm_eval.runtime import assemble_models
from slm_eval.store import Store
from slm_eval.suite import load_suite


def _unique(names: list[str]) -> list[str]:
    picked: list[str] = []
    for name in names:
        if name and name not in picked:
            picked.append(name)
    return picked


async def pull_missing(client: OllamaClient, names: list[str], log=print) -> dict:
    installed = await client.list_models()
    for name in names:
        if name in installed:
            digest = (installed[name].get("digest") or "")[:19]
            log(f"present {name} {digest}")
            continue
        log(f"pulling {name}")
        await client.pull(name)
    installed = await client.list_models()
    missing = [name for name in names if name not in installed]
    if missing:
        raise ModelError("Ollama did not list models after pull: " + ", ".join(missing))
    return {name: installed[name] for name in names}


async def run_record(
    settings: Settings,
    *,
    models: list[str],
    hardware: str | None,
    output: Path | None,
    include_guard: bool = True,
    client: OllamaClient | None = None,
    log=print,
) -> Path:
    judge = settings.judge_model
    guard = settings.guard_model if include_guard else None
    assert_local_target(settings, _unique(models + [judge, guard or ""]))
    owns = client is None
    if client is None:
        client = OllamaClient(settings)
        await client.__aenter__()
    try:
        ok, detail = await client.reachable()
        if not ok:
            raise SystemExit(unreachable_message(settings.ollama_host, detail))
        needed = _unique(models + [judge] + ([guard] if guard else []))
        log(f"local Ollama {settings.ollama_host}")
        digests = await pull_missing(client, needed, log=log)
        suite = load_suite(settings.suite)
        names = assemble_models(models, demo=False, include_cloud=False, include_guard=include_guard)
        capture: list[dict] = []
        note = "Live local recording. Ollama Cloud was not called."
        # Scratch database. The lab's results.sqlite stays empty so demo mode
        # can still seed the labeled replay of this file.
        with tempfile.TemporaryDirectory(prefix="slm-eval-record-") as scratch:
            scratch_path = Path(scratch)
            store = Store(scratch_path / "record.sqlite")
            await execute_run(
                store=store,
                suite=suite,
                models=model_descriptors(names, demo=False, classifier=bool(guard)),
                client=client,
                demo=False,
                pace_ms=0,
                note=note,
                demo_reason="",
                provider="local",
                ollama_host=settings.ollama_host,
                broker=Broker(),
                judge_model=judge,
                guard_model=guard,
                json_dir=scratch_path / "runs",
                capture=capture,
            )
        recorded_at = datetime.now(timezone.utc).isoformat()
        dataset = build_dataset(
            suite_id=suite.id,
            capture=capture,
            digests=digests,
            hardware_note=detect_hardware(hardware),
            ollama_host=settings.ollama_host,
            judge_model=judge,
            guard_model=guard,
            recorded_at=recorded_at,
        )
        path = output or recording_path(suite.id)
        write_recording(path, dataset)
        return path
    finally:
        if owns and client is not None:
            await client.__aexit__(None, None, None)
