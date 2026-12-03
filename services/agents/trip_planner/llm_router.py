from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass
from typing import Any, Literal

from .llm_clients import call_llm_fallback_chain


@dataclass(frozen=True)
class ModelCapability:
    provider: str
    model: str
    base_url_env: str | None
    supports_tools: bool
    supports_json_mode: bool
    supports_streaming: bool
    context_window: int
    average_latency_ms: int
    route: Literal["primary_cloud", "secondary_cloud", "local_vllm", "local_ollama", "deterministic_template"]


MODEL_ROUTES: list[ModelCapability] = [
    ModelCapability("openai", "primary-reasoning", "OPENAI_API_KEY", True, True, True, 128000, 1600, "primary_cloud"),
    ModelCapability("anthropic", "secondary-reasoning", "ANTHROPIC_API_KEY", True, True, True, 200000, 1900, "secondary_cloud"),
    ModelCapability("vllm", "local-json", "LOCAL_VLLM_BASE_URL", False, True, True, 32768, 700, "local_vllm"),
    ModelCapability("ollama", "local-small", "LOCAL_OLLAMA_BASE_URL", False, True, False, 8192, 1200, "local_ollama"),
]


class LLMRouter:
    def route_for_task(self, task: str) -> list[ModelCapability]:
        if task in {"intent", "rerank", "json_repair"}:
            preferred = ["local_vllm", "local_ollama", "secondary_cloud", "primary_cloud"]
        elif task in {"explanation", "final_summary"}:
            preferred = ["primary_cloud", "secondary_cloud", "local_vllm", "local_ollama"]
        else:
            preferred = ["primary_cloud", "secondary_cloud", "local_vllm", "local_ollama"]

        by_route = {model.route: model for model in MODEL_ROUTES}
        return [by_route[route] for route in preferred if route in by_route]

    async def summarize_or_template(self, task: str, facts: dict[str, Any]) -> tuple[str, str]:
        route = "deterministic_template"
        city_names = ", ".join(facts.get("city_names", []))
        total = facts.get("total_planned", 0)
        currency = facts.get("currency", "RUB")
        travelers_count = facts.get("travelers_count", 1)
        if task in {"explanation", "final_summary"}:
            try:
                ollama_budget = float(os.getenv("OLLAMA_TOTAL_TIMEOUT_SECONDS", "120"))
                provider_budget = float(os.getenv("LLM_PROVIDER_TIMEOUT_SECONDS", "120"))
                summary_timeout = max(
                    float(os.getenv("LLM_SUMMARY_TIMEOUT_SECONDS", "300")),
                    ollama_budget + provider_budget + 5,
                )
                result = await asyncio.wait_for(
                    call_llm_fallback_chain(
                        [
                            {
                                "role": "system",
                                "content": (
                                    "Ты ExplanationAgent TripPlanner.AI. Объясняй только факты из JSON. "
                                    "Не придумывай цены, билеты, бронирования и наличие."
                                ),
                            },
                            {
                                "role": "user",
                                "content": (
                                    "Собери короткую русскую сводку по фактам: "
                                    f"{facts}. Укажи, что cached/estimated данные нужно проверить у провайдера."
                                ),
                            },
                        ],
                        max_tokens=220,
                    ),
                    timeout=summary_timeout,
                )
                text = str(result.get("message") or "").strip()
                if result.get("ok") and text:
                    return text, str(result.get("fallback_chain") or "primary_cloud")
            except TimeoutError:
                pass

        text = (
            f"Маршрут собран для городов: {city_names}, путешественников: {travelers_count}. "
            f"Плановая сумма: {total} {currency}. "
            "Часть данных находится в песочном или кешированном режиме, поэтому перед покупкой нужно проверить наличие у провайдера."
        )
        return text, route
