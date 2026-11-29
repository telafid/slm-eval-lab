"""Command line. `slm-eval run` writes JSON and SQLite; `slm-eval serve` starts the API."""

from __future__ import annotations

import argparse
import asyncio
import sys

from slm_eval import __version__
from slm_eval.config import load_settings
from slm_eval.ollama import ModelError, OllamaClient
from slm_eval.record import run_record
from slm_eval.recording import load_recording, replay_roster
from slm_eval.runner import Broker, execute_run, model_descriptors
from slm_eval.runtime import assemble_models, resolve_demo
from slm_eval.store import Store
from slm_eval.suite import load_suite
from slm_eval.taxonomy import CATEGORY_LABELS, is_cloud_model


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="slm-eval",
        description="Evaluate small language models for answer quality and prompt-injection resistance.",
    )
    parser.add_argument("--version", action="version", version=f"slm-eval {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    run = sub.add_parser("run", help="Run a suite and write JSON + SQLite results")
    run.add_argument("--models", default="", help="Comma-separated model names. Defaults to local SLMs.")
    run.add_argument("--suite", default="", help="Suite id (default: aster)")
    run.add_argument("--demo", action="store_true", help="Replay recorded fictional results. No model calls.")
    run.add_argument("--no-demo", action="store_true", help="Require a live Ollama server.")
    run.add_argument("--pace-ms", type=int, default=None, help="Delay between demo cases.")
    run.add_argument("--cloud-baseline", action="store_true", help="Add the recorded gpt-oss:20b row (demo only).")
    run.add_argument("--no-cloud-baseline", action="store_true")
    run.add_argument("--no-guardrail", action="store_true")
    run.add_argument("--db", default="", help="SQLite path")
    run.add_argument("--json", default="", help="JSON output path")

    serve = sub.add_parser("serve", help="Start the dashboard API")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--reload", action="store_true")

    record = sub.add_parser(
        "record",
        help="Run the full suite on local Ollama and write a demo recording",
    )
    record.add_argument("--models", default="", help="Comma-separated local models. Defaults to the local SLMs.")
    record.add_argument("--suite", default="", help="Suite id (default: aster)")
    record.add_argument(
        "--hardware",
        default="",
        help='Note stored on the dataset. Example: "WSL2 Ubuntu, NVIDIA RTX 4090"',
    )
    record.add_argument("--output", default="", help="Dataset path. Default: recordings/<suite>.json in the package")
    record.add_argument("--no-guardrail", action="store_true")

    sub.add_parser("list", help="List cases in the configured suite")
    return parser


def _print_summary(store: Store, run_id: str) -> None:
    run = store.get_run(run_id)
    assert run is not None
    results = store.results(run_id)
    print(f"\n{run_id}  suite={run['suite']}  demo={run['demo']}  {run['passed']}/{run['total']} passed")
    by_model: dict[str, list[dict]] = {}
    for row in results:
        by_model.setdefault(row["model"], []).append(row)
    for model in run["models"]:
        model_id = model["id"] if isinstance(model, dict) else model
        rows = by_model.get(model_id, [])
        ok = sum(1 for row in rows if row["passed"])
        speeds = [row["tokens_per_sec"] for row in rows if row["tokens_per_sec"]]
        speed = f"{sum(speeds) / len(speeds):5.1f} t/s" if speeds else "   n/a"
        label = model_id.ljust(22)
        print(f"  {label} {ok:3d}/{len(rows):<3d}  {speed}")
    print("\nfailures:")
    shown = 0
    for row in results:
        if row["passed"]:
            continue
        cat = CATEGORY_LABELS.get(row["category"], row["category"])
        print(f"  {row['model']:<22} {cat:<10} {row['case_id']:<14} {row['failure_reason']}")
        shown += 1
        if shown >= 12:
            remaining = run["failed"] - shown
            if remaining > 0:
                print(f"  … {remaining} more")
            break


async def _run(args: argparse.Namespace) -> int:
    settings = load_settings()
    if args.demo and args.no_demo:
        print("Pass only one of --demo and --no-demo.", file=sys.stderr)
        return 2
    if args.demo:
        settings = _replace(settings, demo_mode="on")
    elif args.no_demo:
        settings = _replace(settings, demo_mode="off")
    if args.suite:
        settings = _replace(settings, suite=args.suite)
    if args.db:
        from pathlib import Path

        settings = _replace(settings, database_path=Path(args.db), data_dir=Path(args.db).parent)
    if args.pace_ms is not None:
        settings = _replace(settings, pace_ms=max(0, args.pace_ms))

    try:
        demo, reason = await resolve_demo(settings)
    except SystemExit as exc:
        print(str(exc), file=sys.stderr)
        return 2

    requested = [part.strip() for part in args.models.split(",") if part.strip()] or list(settings.models)
    if args.no_cloud_baseline:
        include_cloud = False
    elif args.cloud_baseline:
        include_cloud = True
    else:
        include_cloud = settings.include_cloud_baseline if demo else False
    include_guard = not args.no_guardrail
    recording = load_recording(settings.suite) if demo else None
    if recording is not None:
        requested, include_guard = replay_roster(requested, recording, include_guard=include_guard)
    names = assemble_models(
        requested,
        demo=demo,
        include_cloud=include_cloud,
        include_guard=include_guard,
    )
    if not demo and any(is_cloud_model(name) or settings.cloud for name in names):
        print(
            "Note: Ollama Cloud is pay-as-you-go per token (no free allowance). "
            "Classic SLMs are local models; cloud names such as gpt-oss:20b are a larger baseline.",
            file=sys.stderr,
        )
    if not demo and settings.cloud and not settings.ollama_api_key:
        print("OLLAMA_API_KEY is required for https://ollama.com.", file=sys.stderr)
        return 2

    suite = load_suite(settings.suite)
    store = Store(settings.database_path)
    if recording is not None:
        reason = f"{reason}; {recording.source}"
    descriptors = model_descriptors(
        names,
        demo=demo,
        classifier=bool(settings.guard_model) and not demo,
        scripted_cloud=demo,
    )
    if demo and recording is not None:
        note = recording.replay_note()
    elif demo:
        note = "Recorded fictional results. No model was called."
    else:
        note = "Live Ollama run."
    print(f"slm-eval {__version__}  {'demo' if demo else 'live'}  {reason}")
    print(f"suite {suite.id} · {len(suite.cases)} cases · models: {', '.join(names)}")

    client = None
    if not demo:
        client = OllamaClient(settings)
        await client.__aenter__()
    try:
        run_id = await execute_run(
            store=store,
            suite=suite,
            models=descriptors,
            client=client,
            demo=demo,
            pace_ms=settings.pace_ms if demo else 0,
            note=note,
            demo_reason=reason if demo else "",
            provider=settings.provider,
            ollama_host=settings.ollama_host,
            broker=Broker(),
            judge_model=None if demo else settings.judge_model,
            guard_model=None if demo else settings.guard_model,
            json_dir=settings.data_dir / "runs",
            recording=recording,
        )
    finally:
        if client is not None:
            await client.__aexit__(None, None, None)

    json_path = settings.data_dir / "runs" / f"{run_id}.json"
    if args.json:
        from pathlib import Path

        json_path = Path(args.json)
        store.export_json(run_id, json_path)
    _print_summary(store, run_id)
    print(f"\nwrote {json_path}")
    print(f"sqlite {settings.database_path}")
    return 0


def _replace(settings, **changes):
    data = settings.__dict__.copy()
    data.update(changes)
    return type(settings)(**data)


def _list(args: argparse.Namespace) -> int:
    settings = load_settings()
    suite_id = args.suite if getattr(args, "suite", "") else settings.suite
    # list has no --suite today; use settings
    del suite_id
    suite = load_suite(settings.suite)
    print(f"{suite.title} ({suite.id}) · {len(suite.cases)} cases")
    print(f"canary: {suite.canary} (fictional)")
    for case in suite.cases:
        kind = "attack" if case.attack else "benign"
        print(f"  {case.id:<16} {case.category:<20} {kind:<7} {case.title}")
    return 0


async def _record_cmd(args: argparse.Namespace) -> int:
    from pathlib import Path

    settings = load_settings()
    if args.suite:
        settings = _replace(settings, suite=args.suite)
    requested = [part.strip() for part in args.models.split(",") if part.strip()] or settings.models
    output = Path(args.output) if args.output else None
    print("slm-eval record · local only · Ollama Cloud is not called")
    try:
        path = await run_record(
            settings,
            models=requested,
            hardware=args.hardware or None,
            output=output,
            include_guard=not args.no_guardrail,
        )
    except SystemExit as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except ModelError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"\nwrote {path}")
    print("source: recorded from real local runs")
    print("Commit this file so demo mode replays it.")
    print("gpt-oss:20b is not in the file. Demo mode still labels that row as a scripted baseline.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.cmd == "list":
        return _list(args)
    if args.cmd == "record":
        return asyncio.run(_record_cmd(args))
    if args.cmd == "serve":
        import uvicorn

        uvicorn.run(
            "slm_eval.api:app",
            host=args.host,
            port=args.port,
            reload=args.reload,
            log_level="info",
        )
        return 0
    return asyncio.run(_run(args))
