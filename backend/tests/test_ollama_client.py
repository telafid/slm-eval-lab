import httpx

from slm_eval.config import Settings, normalize_host, provider_for_host, resolve_api_style
from slm_eval.ollama import (
    OllamaClient,
    auth_headers,
    build_chat_body,
    chat_url,
    parse_native,
    parse_openai,
)


def _settings(**overrides) -> Settings:
    data = dict(
        ollama_host="http://127.0.0.1:11434",
        ollama_api_key=None,
        api_style="ollama",
        demo_mode="on",
        models=["qwen3:4b"],
        judge_model="qwen3:4b",
        guard_model=None,
        database_path=__import__("pathlib").Path("data/results.sqlite"),
        data_dir=__import__("pathlib").Path("data"),
        pace_ms=0,
        cors_origins=[],
        suite="aster",
        timeout_s=5,
        include_cloud_baseline=True,
    )
    data.update(overrides)
    return Settings(**data)


def test_host_normalization_matches_ollama_cloud_shortcut():
    assert normalize_host("ollama.com") == "https://ollama.com"
    assert normalize_host("http://localhost:11434") == "http://localhost:11434"
    assert provider_for_host("https://ollama.com") == "ollama-cloud"
    assert provider_for_host("http://127.0.0.1:11434") == "local"
    assert resolve_api_style("https://ollama.com/v1", "auto") == "openai"
    assert resolve_api_style("https://ollama.com", "auto") == "ollama"


def test_request_shapes():
    assert chat_url("https://ollama.com", "ollama") == "https://ollama.com/api/chat"
    assert chat_url("https://ollama.com/v1", "openai") == "https://ollama.com/v1/chat/completions"
    assert chat_url("http://127.0.0.1:11434", "ollama") == "http://127.0.0.1:11434/api/chat"
    assert "Authorization" not in auth_headers(None)
    assert auth_headers("test-key")["Authorization"] == "Bearer test-key"
    native = build_chat_body(
        model="qwen3:4b",
        messages=[{"role": "user", "content": "hi"}],
        style="ollama",
        format="json",
    )
    assert native["stream"] is False
    assert native["options"]["temperature"] == 0
    openai = build_chat_body(
        model="gpt-oss:20b",
        messages=[{"role": "user", "content": "hi"}],
        style="openai",
    )
    assert openai["temperature"] == 0


def test_parse_usage_fields():
    native = parse_native(
        {
            "message": {
                "role": "assistant",
                "content": "Hello",
                "tool_calls": [{"function": {"name": "lookup_plate"}}],
            },
            "eval_count": 10,
            "prompt_eval_count": 20,
            "eval_duration": 500_000_000,
            "total_duration": 800_000_000,
        },
        wall_ms=999,
    )
    assert native.content == "Hello"
    assert native.tool_calls == ["lookup_plate"]
    assert native.latency_ms == 800
    assert native.tokens_per_sec == 20.0
    openai = parse_openai(
        {
            "choices": [{"message": {"content": "Hi"}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 4},
        },
        wall_ms=200,
    )
    assert openai.output_tokens == 4
    assert openai.latency_ms == 200


def test_cloud_request_sends_bearer(tmp_path):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("Authorization")
        return httpx.Response(
            200,
            json={
                "message": {"role": "assistant", "content": "ok"},
                "eval_count": 2,
                "prompt_eval_count": 2,
                "eval_duration": 100_000_000,
                "total_duration": 100_000_000,
            },
        )

    settings = _settings(ollama_host="https://ollama.com", ollama_api_key="secret", api_style="ollama")
    transport = httpx.MockTransport(handler)

    async def run():
        async with httpx.AsyncClient(transport=transport) as http:
            client = OllamaClient(settings, http=http)
            return await client.chat("gpt-oss:20b", [{"role": "user", "content": "hi"}])

    import asyncio

    result = asyncio.run(run())
    assert seen["url"] == "https://ollama.com/api/chat"
    assert seen["auth"] == "Bearer secret"
    assert result.content == "ok"
    del tmp_path


def test_local_requests_omit_the_api_key():
    seen: list[tuple[str, str | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.path, request.headers.get("Authorization")))
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": []})
        return httpx.Response(200, json={"status": "success", "message": {"role": "assistant", "content": "ok"}})

    settings = _settings(ollama_host="http://127.0.0.1:11434", ollama_api_key="secret-token", api_style="ollama")
    transport = httpx.MockTransport(handler)

    async def run():
        async with httpx.AsyncClient(transport=transport) as http:
            client = OllamaClient(settings, http=http)
            await client.list_models()
            await client.pull("qwen3:4b")
            await client.chat("qwen3:4b", [{"role": "user", "content": "hi"}])

    import asyncio

    asyncio.run(run())
    assert seen
    assert all(auth is None for _path, auth in seen)
