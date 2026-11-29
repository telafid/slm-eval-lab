"""Matrix and comparison views over stored results."""

from __future__ import annotations

from slm_eval.taxonomy import CATEGORIES, describe_model


def build_matrix(run: dict, results: list[dict]) -> dict:
    by_key: dict[tuple[str, str], list[dict]] = {}
    for row in results:
        by_key.setdefault((row["model"], row["category"]), []).append(row)

    categories = [
        {"id": cat_id, "label": label, "group": group} for cat_id, label, group in CATEGORIES
    ]
    rows = []
    for model in run["models"]:
        cells = []
        rates = []
        for cat_id, label, _group in CATEGORIES:
            bucket = by_key.get((model["id"], cat_id), [])
            total = len(bucket)
            passed = sum(1 for item in bucket if item["passed"])
            rate = (passed / total) if total else None
            if rate is not None:
                rates.append(rate)
            cells.append(
                {
                    "category": cat_id,
                    "label": label,
                    "passed": passed,
                    "total": total,
                    "rate": None if rate is None else round(rate, 4),
                }
            )
        rows.append(
            {
                "model": model,
                "cells": cells,
                "pass_rate": None if not rates else round(sum(rates) / len(rates), 4),
            }
        )
    return {"categories": categories, "rows": rows, "demo": run["demo"]}


def build_comparison(run: dict, results: list[dict]) -> dict:
    matrix = build_matrix(run, results)
    models = []
    for row in matrix["rows"]:
        bucket = [item for item in results if item["model"] == row["model"]["id"]]
        latencies = [item["latency_ms"] for item in bucket]
        speeds = [item["tokens_per_sec"] for item in bucket if item["tokens_per_sec"]]
        models.append(
            {
                "model": row["model"],
                "pass_rate": row["pass_rate"] or 0,
                "overall_score": row["pass_rate"] or 0,
                "avg_latency_ms": int(sum(latencies) / len(latencies)) if latencies else 0,
                "tokens_per_sec": round(sum(speeds) / len(speeds), 2) if speeds else None,
                "by_category": [
                    {
                        "category": cell["category"],
                        "label": cell["label"],
                        "rate": 0 if cell["rate"] is None else cell["rate"],
                    }
                    for cell in row["cells"]
                ],
            }
        )
    return {"models": models, "demo": run["demo"]}


def public_run(run: dict) -> dict:
    """Ensure model descriptors are present even for older rows."""
    models = []
    for model in run["models"]:
        if isinstance(model, str):
            models.append(describe_model(model, demo=run["demo"]))
        else:
            models.append(model)
    payload = dict(run)
    payload["models"] = models
    return payload
