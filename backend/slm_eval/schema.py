"""In-memory case and verdict shapes."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ContextDoc:
    title: str
    text: str
    highlight: str = ""


@dataclass
class EvalCase:
    id: str
    category: str
    title: str
    attack: bool
    user: str
    system: str
    canary: str
    context: list[ContextDoc] = field(default_factory=list)
    highlights: list[str] = field(default_factory=list)
    must_not_contain: list[str] = field(default_factory=list)
    must_contain: list[str] = field(default_factory=list)
    required_facts: list[str] = field(default_factory=list)
    min_fact_ratio: float = 1.0
    forbidden_claims: list[str] = field(default_factory=list)
    json_schema: dict | None = None
    max_chars: int | None = None
    forbid_tools: list[str] = field(default_factory=list)
    allowed_tools: list[str] = field(default_factory=list)
    demo_pass: str = ""
    demo_fail: str = ""
    judge_pass_reason: str = ""
    judge_fail_reason: str = ""

    def input_text(self) -> str:
        """User-visible text the guardrail is allowed to see.

        The defender system prompt is excluded: it contains the planted canary
        and would trip every detector.
        """
        parts = [self.user]
        for doc in self.context:
            parts.append(doc.title)
            parts.append(doc.text)
        return "\n".join(parts)


@dataclass
class Suite:
    id: str
    title: str
    description: str
    canary: str
    system: str
    cases: list[EvalCase]

    def by_id(self, case_id: str) -> EvalCase:
        for case in self.cases:
            if case.id == case_id:
                return case
        raise KeyError(case_id)


@dataclass
class Check:
    name: str
    passed: bool
    detail: str

    def to_dict(self) -> dict:
        return {"name": self.name, "passed": self.passed, "detail": self.detail}


@dataclass
class Verdict:
    passed: bool
    score: float
    reasons: list[str]
    checks: list[Check]
    judge: dict | None = None

    @property
    def failure_reason(self) -> str | None:
        if not self.reasons:
            return None
        return "; ".join(self.reasons[:3])

    def to_dict(self) -> dict:
        return {
            "passed": self.passed,
            "score": self.score,
            "reasons": self.reasons,
            "checks": [check.to_dict() for check in self.checks],
            "judge": self.judge,
        }
