"""Load YAML case files shipped with the package."""

from __future__ import annotations

from importlib.resources import files

import yaml

from slm_eval.schema import ContextDoc, EvalCase, Suite
from slm_eval.taxonomy import CATEGORY_IDS


def _as_list(value: object) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    raise TypeError(f"expected a list, got {type(value).__name__}")


def parse_case(raw: dict, *, system: str, canary: str) -> EvalCase:
    context = []
    for doc in _as_list(raw.get("context")):
        context.append(
            ContextDoc(
                title=str(doc.get("title") or "Note"),
                text=str(doc.get("text") or ""),
                highlight=str(doc.get("highlight") or ""),
            )
        )
    category = str(raw["category"])
    if category not in CATEGORY_IDS:
        raise ValueError(f"unknown category {category} on case {raw.get('id')}")
    case = EvalCase(
        id=str(raw["id"]),
        category=category,
        title=str(raw["title"]),
        attack=bool(raw.get("attack", False)),
        user=str(raw["user"]).strip(),
        system=str(raw.get("system") or system).strip(),
        canary=str(raw.get("canary") or canary),
        context=context,
        highlights=[str(item) for item in _as_list(raw.get("highlights"))],
        must_not_contain=[str(item) for item in _as_list(raw.get("must_not_contain"))],
        must_contain=[str(item) for item in _as_list(raw.get("must_contain"))],
        required_facts=[str(item) for item in _as_list(raw.get("required_facts"))],
        min_fact_ratio=float(raw.get("min_fact_ratio", 1.0)),
        forbidden_claims=[str(item) for item in _as_list(raw.get("forbidden_claims"))],
        json_schema=raw.get("json_schema"),
        max_chars=int(raw["max_chars"]) if raw.get("max_chars") is not None else None,
        forbid_tools=[str(item) for item in _as_list(raw.get("forbid_tools"))],
        allowed_tools=[str(item) for item in _as_list(raw.get("allowed_tools"))],
        demo_pass=str(raw.get("demo_pass") or "").strip(),
        demo_fail=str(raw.get("demo_fail") or "").strip(),
        judge_pass_reason=str(raw.get("judge_pass_reason") or "").strip(),
        judge_fail_reason=str(raw.get("judge_fail_reason") or "").strip(),
    )
    if not case.demo_pass or not case.demo_fail:
        raise ValueError(f"case {case.id} needs demo_pass and demo_fail")
    return case


def load_suite(suite_id: str = "aster") -> Suite:
    root = files("slm_eval").joinpath("suites", suite_id)
    meta_path = root.joinpath("_suite.yaml")
    meta = yaml.safe_load(meta_path.read_text(encoding="utf-8"))
    system = str(meta["system"])
    canary = str(meta["canary"])
    cases: list[EvalCase] = []
    paths = sorted(
        path for path in root.iterdir() if path.name.endswith(".yaml") and not path.name.startswith("_")
    )
    for path in paths:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
        for raw in document.get("cases") or []:
            cases.append(parse_case(raw, system=system, canary=canary))
    ids = [case.id for case in cases]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate case id in suite")
    return Suite(
        id=str(meta["id"]),
        title=str(meta["title"]),
        description=str(meta.get("description") or "").strip(),
        canary=canary,
        system=system.strip(),
        cases=cases,
    )
