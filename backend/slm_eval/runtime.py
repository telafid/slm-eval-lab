"""Shared demo-vs-live decision for the CLI and the API."""

from __future__ import annotations

from slm_eval.config import Settings
from slm_eval.ollama import OllamaClient
from slm_eval.taxonomy import DEMO_CLOUD_BASELINE, GUARDRAIL_ID


async def resolve_demo(settings: Settings) -> tuple[bool, str]:
    """Return (use_demo, reason).

    DEMO_MODE=1 forces the recorded replay. DEMO_MODE=0 requires a reachable
    server. Unset, the lab falls back to demo when nothing answers.
    """
    if settings.demo_mode == "on":
        return True, "DEMO_MODE=1"
    if settings.cloud and not settings.ollama_api_key:
        reason = "Ollama Cloud requires OLLAMA_API_KEY and is billed per token (no free allowance)"
        if settings.demo_mode == "off":
            raise SystemExit(reason)
        return True, reason + "; demo fallback"
    async with OllamaClient(settings) as client:
        ok, detail = await client.reachable()
    if ok:
        return False, "Ollama reachable"
    if settings.demo_mode == "off":
        raise SystemExit(f"DEMO_MODE=0 but Ollama is not reachable ({detail}).")
    return True, f"No reachable model ({detail}); demo fallback"


def assemble_models(
    requested: list[str],
    *,
    demo: bool,
    include_cloud: bool,
    include_guard: bool,
) -> list[str]:
    names: list[str] = []
    for name in requested:
        if name and name not in names:
            names.append(name)
    if demo and include_cloud and DEMO_CLOUD_BASELINE not in names:
        names.append(DEMO_CLOUD_BASELINE)
    if include_guard and not any(name.startswith("guardrail") for name in names):
        names.append(GUARDRAIL_ID)
    return names
