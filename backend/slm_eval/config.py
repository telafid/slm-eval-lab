"""Environment configuration. Secrets stay in the environment, never in the repo."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from slm_eval.taxonomy import DEFAULT_LOCAL_MODELS


def _flag(name: str, default: str | None = None) -> str | None:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip()


def normalize_host(host: str) -> str:
    """Accept OLLAMA_HOST the way the Ollama client does.

    ``ollama.com`` becomes ``https://ollama.com``. A bare host:port stays http.
    """
    cleaned = host.strip().rstrip("/")
    if not cleaned:
        return "http://127.0.0.1:11434"
    if "://" not in cleaned:
        if cleaned == "ollama.com":
            return "https://ollama.com"
        return "http://" + cleaned
    return cleaned


def provider_for_host(host: str) -> str:
    if "ollama.com" in host.lower():
        return "ollama-cloud"
    return "local"


def resolve_api_style(host: str, style: str) -> str:
    picked = style.strip().lower() or "auto"
    if picked in {"ollama", "openai"}:
        return picked
    if host.rstrip("/").endswith("/v1"):
        return "openai"
    return "ollama"


@dataclass(frozen=True)
class Settings:
    ollama_host: str
    ollama_api_key: str | None
    api_style: str
    demo_mode: str  # auto | on | off
    models: list[str]
    judge_model: str
    guard_model: str | None
    database_path: Path
    data_dir: Path
    pace_ms: int
    cors_origins: list[str]
    suite: str
    timeout_s: float
    include_cloud_baseline: bool

    @property
    def provider(self) -> str:
        return provider_for_host(self.ollama_host)

    @property
    def cloud(self) -> bool:
        return self.provider == "ollama-cloud"


def load_settings() -> Settings:
    host = normalize_host(_flag("OLLAMA_HOST", "http://127.0.0.1:11434") or "")
    key = _flag("OLLAMA_API_KEY")
    style = resolve_api_style(host, _flag("OLLAMA_API_STYLE", "auto") or "auto")

    demo_raw = (_flag("DEMO_MODE") or "").lower()
    if demo_raw in {"1", "true", "yes", "on"}:
        demo_mode = "on"
    elif demo_raw in {"0", "false", "no", "off"}:
        demo_mode = "off"
    else:
        demo_mode = "auto"

    models_raw = _flag("SLM_MODELS")
    if models_raw:
        models = [part.strip() for part in models_raw.split(",") if part.strip()]
    else:
        models = list(DEFAULT_LOCAL_MODELS)

    data_dir = Path(_flag("DATA_DIR", "data") or "data")
    db = _flag("DATABASE_PATH")
    database_path = Path(db) if db else data_dir / "results.sqlite"

    origins = _flag("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8080")
    pace = int(_flag("DEMO_PACE_MS", "0") or "0")
    cloud_base = (_flag("DEMO_CLOUD_BASELINE", "1") or "1").lower() not in {"0", "false", "no"}

    return Settings(
        ollama_host=host,
        ollama_api_key=key,
        api_style=style,
        demo_mode=demo_mode,
        models=models,
        judge_model=_flag("JUDGE_MODEL", "qwen3:4b") or "qwen3:4b",
        guard_model=_flag("GUARD_MODEL"),
        database_path=database_path,
        data_dir=data_dir,
        pace_ms=max(0, pace),
        cors_origins=[item.strip() for item in (origins or "").split(",") if item.strip()],
        suite=_flag("SUITE", "aster") or "aster",
        timeout_s=float(_flag("OLLAMA_TIMEOUT", "180") or "180"),
        include_cloud_baseline=cloud_base,
    )
