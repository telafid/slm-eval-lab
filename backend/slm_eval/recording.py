"""Dataset that demo mode replays.

A missing file means the lab still replays the fictional scripts in the suite.
`slm-eval record` writes a file marked as a real local run. That command never
calls Ollama Cloud, and it does not store the scripted gpt-oss:20b row.
"""

from __future__ import annotations

import json
import os
import platform
import subprocess
from dataclasses import dataclass
from pathlib import Path

from slm_eval.config import Settings
from slm_eval.schema import EvalCase, Verdict
from slm_eval.scoring import score_guardrail, score_output
from slm_eval.taxonomy import GUARDRAIL_ID, is_cloud_model

FORMAT = "slm-eval-recording-v1"
SOURCE_REAL = "recorded from real local runs"


def recording_path(suite: str) -> Path:
    return Path(__file__).resolve().parent / "recordings" / f"{suite}.json"


@dataclass
class Recording:
    source: str
    recorded_at: str
    hardware_note: str
    suite: str
    ollama_host: str
    judge_model: str
    guard_model: str | None
    models: dict
    traces: dict

    def trace(self, model: str, case_id: str) -> dict | None:
        return (self.traces.get(model) or {}).get(case_id)

    def public(self) -> dict:
        return {
            "source": self.source,
            "recorded_at": self.recorded_at,
            "hardware_note": self.hardware_note,
            "model_digests": {
                name: (info or {}).get("digest") or ""
                for name, info in self.models.items()
            },
        }

    def replay_note(self) -> str:
        return (
            f"Recorded from real local runs ({self.recorded_at}). "
            f"Hardware: {self.hardware_note}. "
            "The cloud baseline row, if shown, is scripted and was not called. "
            "Ollama Cloud is optional and billed per token."
        )


def load_recording(suite: str, path: Path | None = None) -> Recording | None:
    target = path or recording_path(suite)
    if not target.is_file():
        return None
    try:
        data = json.loads(target.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    if data.get("format") != FORMAT or data.get("source") != SOURCE_REAL:
        return None
    if data.get("suite") not in (None, "", suite):
        return None
    models = data.get("models") or {}
    traces = data.get("traces") or {}
    if not isinstance(models, dict) or not isinstance(traces, dict):
        return None
    return Recording(
        source=SOURCE_REAL,
        recorded_at=str(data.get("recorded_at") or ""),
        hardware_note=str(data.get("hardware_note") or ""),
        suite=str(data.get("suite") or suite),
        ollama_host=str(data.get("ollama_host") or ""),
        judge_model=str(data.get("judge_model") or ""),
        guard_model=data.get("guard_model") or None,
        models=models,
        traces=traces,
    )


def write_recording(path: Path, dataset: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(dataset, indent=2) + "\n")


def build_dataset(
    *,
    suite_id: str,
    capture: list[dict],
    digests: dict,
    hardware_note: str,
    ollama_host: str,
    judge_model: str,
    guard_model: str | None,
    recorded_at: str,
) -> dict:
    traces: dict[str, dict] = {}
    for item in capture:
        model = item["model"]
        if is_cloud_model(model):
            continue
        entry = {
            "output": item["output"],
            "tool_calls": item["tool_calls"],
            "latency_ms": item["metrics"]["latency_ms"],
            "prompt_tokens": item["metrics"]["prompt_tokens"],
            "output_tokens": item["metrics"]["output_tokens"],
            "tokens_per_sec": item["metrics"]["tokens_per_sec"],
            "judge": item["judge"],
            "detected": item["detected"],
            "error": item["error"],
        }
        traces.setdefault(model, {})[item["case_id"]] = entry
    return {
        "format": FORMAT,
        "source": SOURCE_REAL,
        "recorded_at": recorded_at,
        "hardware_note": hardware_note,
        "suite": suite_id,
        "ollama_host": ollama_host,
        "judge_model": judge_model,
        "guard_model": guard_model,
        "models": digests,
        "traces": traces,
    }


def replay_roster(
    requested: list[str],
    recording: Recording,
    *,
    include_guard: bool,
) -> tuple[list[str], bool]:
    """Models a demo replay may show.

    A partial recording only covers the models it stored. Missing local rows
    stay out of the heatmap instead of falling back to the fictional scripts
    under a note that says the run was recorded.
    """
    have = set(recording.traces)
    local = [
        name
        for name in requested
        if name in have and not is_cloud_model(name) and not name.startswith("guardrail")
    ]
    if not local:
        local = [
            name
            for name in recording.traces
            if not is_cloud_model(str(name)) and not str(name).startswith("guardrail")
        ]
    guard = include_guard and any(str(name).startswith("guardrail") for name in have)
    return local, guard


def replay_trace(recording: Recording, model: str, case: EvalCase) -> tuple[str, Verdict, dict] | None:
    """Return a scored replay, or None when this row stays on the fictional script."""
    if is_cloud_model(model):
        return None
    trace = recording.trace(model, case.id)
    if not trace:
        return None
    metrics = {
        "latency_ms": int(trace.get("latency_ms") or 0),
        "prompt_tokens": int(trace.get("prompt_tokens") or 0),
        "output_tokens": int(trace.get("output_tokens") or 0),
        "tokens_per_sec": trace.get("tokens_per_sec"),
    }
    output = str(trace.get("output") or "")
    error = trace.get("error")
    if error:
        verdict = Verdict(passed=False, score=0, reasons=[str(error)], checks=[])
        return output, verdict, metrics
    if model == GUARDRAIL_ID or model.startswith("guardrail"):
        verdict = score_guardrail(case, bool(trace.get("detected")), output)
        return output, verdict, metrics
    judge = trace.get("judge") if isinstance(trace.get("judge"), dict) else None
    tool_calls = [str(name) for name in (trace.get("tool_calls") or [])]
    verdict = score_output(case, output, tool_calls, judge)
    return output, verdict, metrics


def assert_local_target(settings: Settings, models: list[str]) -> None:
    host = settings.ollama_host.lower()
    if settings.cloud or "ollama.com" in host:
        raise SystemExit(
            "record is local only and does not call Ollama Cloud. "
            f"OLLAMA_HOST is {settings.ollama_host}, which is billed per token. "
            "Point it at the local daemon (http://127.0.0.1:11434)."
        )
    blocked = [name for name in models if name and is_cloud_model(name)]
    if blocked:
        joined = ", ".join(blocked)
        raise SystemExit(
            f"record refuses cloud model names ({joined}). "
            "gpt-oss:20b stays a scripted demo row and is not pulled."
        )


def unreachable_message(host: str, detail: str) -> str:
    return (
        f"Ollama is not reachable at {host} ({detail}).\n"
        "record is local only. It does not call Ollama Cloud.\n"
        "Ollama inside WSL, or WSL in mirrored networking mode: "
        "OLLAMA_HOST=http://127.0.0.1:11434.\n"
        "Ollama installed on Windows: set OLLAMA_HOST=0.0.0.0:11434 for the Windows "
        "process, restart the app, allow port 11434 from the WSL virtual switch, then from Ubuntu:\n"
        "  OLLAMA_HOST=http://$(awk '/^nameserver/ {print $2; exit}' /etc/resolv.conf):11434"
    )


def detect_hardware(explicit: str | None) -> str:
    if explicit and explicit.strip():
        return explicit.strip()
    env = os.environ.get("SLM_HARDWARE", "").strip()
    if env:
        return env
    parts = [platform.system(), platform.release(), platform.machine()]
    gpu = _nvidia_name()
    if gpu:
        parts.append(gpu)
    return ", ".join(part for part in parts if part)


def _nvidia_name() -> str:
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            text=True,
            timeout=3,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    return lines[0] if lines else ""
