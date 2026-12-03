from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _load_root_env_file() -> None:
    if os.getenv("LOAD_ENV_FILE", "true").lower() == "false":
        return
    env_path = Path(__file__).resolve().parents[3] / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        env_key = key.strip()
        env_value = value.strip().strip('"').strip("'")
        if env_key not in os.environ:
            os.environ[env_key] = env_value


_load_root_env_file()


@dataclass(frozen=True)
class Settings:
    app_env: str = os.getenv("APP_ENV", "local")
    cors_origins: tuple[str, ...] = tuple(
        origin.strip()
        for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
        if origin.strip()
    )
    enable_telegram_auth: bool = os.getenv("ENABLE_TELEGRAM_AUTH", "false").lower() == "true"
    telegram_bot_token: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    telegram_auth_max_age_seconds: int = int(os.getenv("TELEGRAM_AUTH_MAX_AGE_SECONDS", "86400"))
    admin_username: str = os.getenv("ADMIN_USERNAME", "admin")
    admin_password: str = os.getenv("ADMIN_PASSWORD", "admin")
    admin_token: str = os.getenv("ADMIN_TOKEN", "")
    openrouter_api_key: str = os.getenv("OPENROUTER_API_KEY", "")
    openrouter_model: str = os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini")
    openrouter_fallback_models: tuple[str, ...] = tuple(
        model.strip()
        for model in os.getenv(
            "OPENROUTER_FALLBACK_MODELS",
            "google/gemma-4-31b-it:free,qwen/qwen3-next-80b-a3b-instruct:free,minimax/minimax-m2.5:free",
        ).split(",")
        if model.strip()
    )
    ollama_api_key: str = os.getenv("OLLAMA_API_KEY", "")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "deepseek-v4-flash:cloud")
    yandex_rasp_api_key: str = os.getenv("YANDEX_RASP_API_KEY", "")
    langsmith_api_key: str = os.getenv("LANGSMITH_API_KEY", "")
    langsmith_project: str = os.getenv("LANGSMITH_PROJECT", "tripplanner-ai")
    grafana_url: str = os.getenv("GRAFANA_URL", "http://localhost:3000")
    prometheus_url: str = os.getenv("PROMETHEUS_URL", "http://localhost:9090")


settings = Settings()

if settings.app_env != "local":
    if not settings.enable_telegram_auth or not settings.telegram_bot_token:
        raise RuntimeError("Telegram authentication is required outside local mode")
    if settings.admin_password in {"", "admin"}:
        raise RuntimeError("Set a non-default ADMIN_PASSWORD outside local mode")
