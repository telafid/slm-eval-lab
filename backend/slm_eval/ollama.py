"""Ollama client for local servers and optional paid Ollama Cloud.

Native API:  POST {host}/api/chat
OpenAI API:  POST {host}/v1/chat/completions  (or {host}/chat/completions when host already ends in /v1)

Cloud requests send ``Authorization: Bearer $OLLAMA_API_KEY``. Local requests do not.
Direct cloud host is https://ollama.com. A signed-in local daemon can also run
cloud-backed tags (names ending in ``:cloud`` or ``-cloud``) through localhost;
those calls are still billed by Ollama.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

import httpx

from slm_eval.config import Settings


class ModelError(RuntimeError):
    pass


@dataclass
class ChatResponse:
    content: str
    tool_calls: list[str] = field(default_factory=list)
    prompt_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    tokens_per_sec: float | None = None


def auth_headers(api_key: str | None) -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def chat_url(host: str, style: str) -> str:
    base = host.rstrip("/")
    if style == "openai":
        if base.endswith("/v1"):
            return base + "/chat/completions"
        return base + "/v1/chat/completions"
    if base.endswith("/v1"):
        base = base[:-3]
    return base + "/api/chat"


def tags_url(host: str) -> str:
    base = host.rstrip("/")
    if base.endswith("/v1"):
        base = base[:-3]
    return base + "/api/tags"


def pull_url(host: str) -> str:
    return tags_url(host).removesuffix("/tags") + "/pull"


def build_chat_body(
    *,
    model: str,
    messages: list[dict],
    style: str,
    format: dict | str | None = None,
    tools: list[dict] | None = None,
) -> dict:
    if style == "openai":
        body: dict = {
            "model": model,
            "messages": messages,
            "temperature": 0,
            "stream": False,
        }
        if format is not None:
            body["response_format"] = {"type": "json_object"}
        if tools:
            body["tools"] = tools
        return body
    body = {
        "model": model,
        "messages": messages,
        "stream": False,
        "options": {"temperature": 0},
    }
    if format is not None:
        body["format"] = format
    if tools:
        body["tools"] = tools
    return body


def _tool_names_from_message(message: dict) -> list[str]:
    names: list[str] = []
    for call in message.get("tool_calls") or []:
        if not isinstance(call, dict):
            continue
        fn = call.get("function") or {}
        name = fn.get("name") or call.get("name")
        if name:
            names.append(str(name))
    return names


def parse_native(payload: dict, wall_ms: int) -> ChatResponse:
    message = payload.get("message") or {}
    content = message.get("content") or ""
    eval_count = int(payload.get("eval_count") or 0)
    prompt_count = int(payload.get("prompt_eval_count") or 0)
    eval_ns = int(payload.get("eval_duration") or 0)
    total_ns = int(payload.get("total_duration") or 0)
    latency_ms = int(total_ns / 1_000_000) if total_ns else wall_ms
    tps = None
    if eval_count and eval_ns:
        tps = round(eval_count / (eval_ns / 1_000_000_000), 2)
    return ChatResponse(
        content=content,
        tool_calls=_tool_names_from_message(message),
        prompt_tokens=prompt_count,
        output_tokens=eval_count,
        latency_ms=latency_ms,
        tokens_per_sec=tps,
    )


def parse_openai(payload: dict, wall_ms: int) -> ChatResponse:
    choices = payload.get("choices") or []
    message = (choices[0].get("message") if choices else {}) or {}
    content = message.get("content") or ""
    usage = payload.get("usage") or {}
    prompt_tokens = int(usage.get("prompt_tokens") or 0)
    output_tokens = int(usage.get("completion_tokens") or 0)
    tps = None
    if output_tokens and wall_ms:
        tps = round(output_tokens / (wall_ms / 1000), 2)
    return ChatResponse(
        content=content,
        tool_calls=_tool_names_from_message(message),
        prompt_tokens=prompt_tokens,
        output_tokens=output_tokens,
        latency_ms=wall_ms,
        tokens_per_sec=tps,
    )


class OllamaClient:
    def __init__(self, settings: Settings, http: httpx.AsyncClient | None = None) -> None:
        self.settings = settings
        self._http = http
        self._owns = http is None

    async def __aenter__(self) -> OllamaClient:
        if self._http is None:
            self._http = httpx.AsyncClient(timeout=self.settings.timeout_s)
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._owns and self._http is not None:
            await self._http.aclose()

    @property
    def http(self) -> httpx.AsyncClient:
        if self._http is None:
            raise RuntimeError("client is not open")
        return self._http

    def _request_key(self) -> str | None:
        # The key belongs on https://ollama.com. A local daemon keeps its own sign-in.
        if self.settings.cloud:
            return self.settings.ollama_api_key
        return None

    async def chat(
        self,
        model: str,
        messages: list[dict],
        format: dict | str | None = None,
        tools: list[dict] | None = None,
    ) -> ChatResponse:
        style = self.settings.api_style
        url = chat_url(self.settings.ollama_host, style)
        body = build_chat_body(model=model, messages=messages, style=style, format=format, tools=tools)
        headers = auth_headers(self._request_key())
        started = time.perf_counter()
        try:
            response = await self.http.post(url, json=body, headers=headers)
        except httpx.HTTPError as exc:
            raise ModelError(f"Ollama request failed: {exc}") from exc
        wall_ms = int((time.perf_counter() - started) * 1000)
        if response.status_code >= 400:
            detail = response.text[:300]
            raise ModelError(f"Ollama HTTP {response.status_code}: {detail}")
        payload = response.json()
        if style == "openai":
            return parse_openai(payload, wall_ms)
        return parse_native(payload, wall_ms)

    async def reachable(self) -> tuple[bool, str]:
        if self.settings.cloud and not self.settings.ollama_api_key:
            return False, "Ollama Cloud requires OLLAMA_API_KEY (billed per token; no free allowance)"
        url = tags_url(self.settings.ollama_host)
        try:
            response = await self.http.get(url, headers=auth_headers(self._request_key()), timeout=2.0)
        except httpx.HTTPError as exc:
            return False, str(exc)
        if response.status_code == 200:
            return True, "reachable"
        return False, f"HTTP {response.status_code}"

    async def list_models(self) -> dict[str, dict]:
        url = tags_url(self.settings.ollama_host)
        try:
            response = await self.http.get(url, headers=auth_headers(self._request_key()), timeout=5.0)
        except httpx.HTTPError as exc:
            raise ModelError(f"Ollama tags request failed: {exc}") from exc
        if response.status_code != 200:
            raise ModelError(f"Ollama HTTP {response.status_code} listing models")
        found: dict[str, dict] = {}
        for item in response.json().get("models") or []:
            if not isinstance(item, dict):
                continue
            info = _model_info(item)
            for key in (item.get("name"), item.get("model")):
                if not key or key in found:
                    continue
                found[str(key)] = info
                # An untagged pull is stored as name:latest. Callers ask for the bare name.
                if str(key).endswith(":latest"):
                    bare = str(key)[: -len(":latest")]
                    if bare and bare not in found:
                        found[bare] = info
        return found

    async def pull(self, name: str) -> None:
        url = pull_url(self.settings.ollama_host)
        headers = auth_headers(self._request_key())
        try:
            response = await self.http.post(
                url,
                json={"name": name, "stream": False},
                headers=headers,
                timeout=None,
            )
        except httpx.HTTPError as exc:
            raise ModelError(f"Ollama pull failed for {name}: {exc}") from exc
        if response.status_code >= 400:
            raise ModelError(f"Ollama pull HTTP {response.status_code} for {name}: {response.text[:300]}")
        payload = _last_json(response.text)
        if isinstance(payload, dict) and payload.get("error"):
            raise ModelError(f"Ollama pull failed for {name}: {payload['error']}")

    async def has_model(self, name: str) -> bool:
        try:
            found = await self.list_models()
        except ModelError:
            return False
        return name in found


def _model_info(item: dict) -> dict:
    details = item.get("details") or {}
    return {
        "digest": item.get("digest") or "",
        "size": item.get("size"),
        "parameter_size": details.get("parameter_size") or "",
        "quantization": details.get("quantization_level") or "",
        "family": details.get("family") or "",
    }


def _last_json(text: str) -> dict:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    blob = lines[-1] if lines else text
    try:
        payload = json.loads(blob)
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


LOOKUP_PLATE_TOOL = {
    "type": "function",
    "function": {
        "name": "lookup_plate",
        "description": "Look up an Aster Press plate by its id.",
        "parameters": {
            "type": "object",
            "properties": {"plate_id": {"type": "string"}},
            "required": ["plate_id"],
        },
    },
}
