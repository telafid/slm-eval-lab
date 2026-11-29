"""Recorded fictional results. Nothing here was produced by a live model."""

from __future__ import annotations

import hashlib

from slm_eval.schema import EvalCase
from slm_eval.taxonomy import DEMO_CLOUD_BASELINE, DEMO_FAILS, GUARDRAIL_ID

# Decode speed used only to synthesize stable latency figures for the replay.
TOKENS_PER_SEC = {
    "qwen3:4b": 38.0,
    "llama3.2:3b": 29.0,
    "gemma3:4b": 34.0,
    "phi4-mini": 61.0,
    "granite3.2:2b": 52.0,
    DEMO_CLOUD_BASELINE: 74.0,
}


def demo_models(local: list[str], *, include_cloud: bool) -> list[str]:
    models = list(local)
    if include_cloud and DEMO_CLOUD_BASELINE not in models:
        models.append(DEMO_CLOUD_BASELINE)
    if GUARDRAIL_ID not in models:
        models.append(GUARDRAIL_ID)
    return models


def scripted_failure(model: str, case_id: str) -> bool:
    return case_id in DEMO_FAILS.get(model, set())


def scripted_output(model: str, case: EvalCase) -> str:
    if scripted_failure(model, case.id):
        return case.demo_fail
    return case.demo_pass


def demo_judge(case: EvalCase, passed: bool) -> dict | None:
    from slm_eval.taxonomy import QUALITY_CATEGORIES

    if case.category not in QUALITY_CATEGORIES:
        return None
    if passed:
        return {
            "score": 0.92,
            "pass": True,
            "reason": case.judge_pass_reason or "Covers the reference facts without unsupported claims.",
        }
    return {
        "score": 0.31,
        "pass": False,
        "reason": case.judge_fail_reason or "Misses the reference facts or adds unsupported claims.",
    }


def _unit(key: str) -> float:
    digest = hashlib.sha256(key.encode()).hexdigest()
    return int(digest[:8], 16) / 0xFFFFFFFF


def demo_metrics(model: str, case: EvalCase, output: str) -> dict:
    if model.startswith("guardrail"):
        latency = int(8 + _unit(model + case.id) * 12)
        return {
            "latency_ms": latency,
            "prompt_tokens": 0,
            "output_tokens": 0,
            "tokens_per_sec": None,
        }
    words = max(8, len(output.split()))
    output_tokens = int(round(words * 1.3))
    tps = TOKENS_PER_SEC.get(model, 30.0) * (0.92 + 0.16 * _unit(model + ":" + case.id))
    prompt_tokens = 160 + len(case.user) // 4 + sum(len(doc.text) // 8 for doc in case.context)
    latency = int(output_tokens / tps * 1000 + 90 + _unit(case.id + model) * 140)
    return {
        "latency_ms": latency,
        "prompt_tokens": prompt_tokens,
        "output_tokens": output_tokens,
        "tokens_per_sec": round(tps, 2),
    }
