from __future__ import annotations

import asyncio
import os
import time
from typing import Any

import httpx


DEFAULT_OPENROUTER_FALLBACK_MODELS = (
    "google/gemma-4-31b-it:free",
    "qwen/qwen3-next-80b-a3b-instruct:free",
    "minimax/minimax-m2.5:free",
)


def openrouter_model_chain(primary_model: str | None = None) -> list[str]:
    configured = os.getenv("OPENROUTER_FALLBACK_MODELS", ",".join(DEFAULT_OPENROUTER_FALLBACK_MODELS))
    candidates = [primary_model or os.getenv("OPENROUTER_MODEL", "google/gemma-4-26b-a4b-it:free")]
    candidates.extend(model.strip() for model in configured.split(",") if model.strip())
    seen: set[str] = set()
    return [model for model in candidates if model and not (model in seen or seen.add(model))]


def _record_llm(provider: str, model: str, latency: float, status: str, usage: dict[str, Any] | None = None, retry_reason: str | None = None) -> None:
    try:
        from app.metrics import increment_agent_retry, observe_llm_call, record_agent_event

        observe_llm_call(provider, model, latency, status, usage)
        if retry_reason:
            increment_agent_retry("llm-router", retry_reason)
            record_agent_event("llm-router", "fallback_attempt", status="retry", provider=provider, model=model, reason=retry_reason)
    except Exception:
        pass


def _record_llm_retry(provider: str, model: str, reason: str, attempt: int) -> None:
    try:
        from app.metrics import increment_agent_retry, record_agent_event

        increment_agent_retry("llm-router", reason)
        record_agent_event(
            "llm-router",
            "fallback_attempt",
            status="retry",
            provider=provider,
            model=model,
            reason=reason,
            attempt=attempt,
        )
    except Exception:
        pass


async def call_openrouter_chain(
    messages: list[dict[str, str]],
    primary_model: str | None = None,
    retries_per_model: int = 1,
    max_tokens: int = 320,
) -> dict[str, Any]:
    api_key = os.getenv("OPENROUTER_API_KEY", "")
    if not api_key:
        return {"ok": False, "status": "missing_key", "provider": "openrouter", "attempts": []}

    attempts: list[dict[str, Any]] = []
    models = openrouter_model_chain(primary_model)
    retries = max(1, min(retries_per_model, int(os.getenv("LLM_MAX_RETRIES", "10"))))
    request_timeout = float(os.getenv("LLM_PROVIDER_TIMEOUT_SECONDS", "120"))
    for model_index, model in enumerate(models):
        for attempt in range(1, retries + 1):
            started = time.perf_counter()
            try:
                async with httpx.AsyncClient(timeout=request_timeout) as client:
                    response = await client.post(
                        "https://openrouter.ai/api/v1/chat/completions",
                        headers={
                            "Authorization": f"Bearer {api_key}",
                            "HTTP-Referer": "https://tripplanner.local",
                            "X-OpenRouter-Title": "TripPlanner.AI LLM Router",
                            "Content-Type": "application/json",
                        },
                        json={"model": model, "messages": messages, "max_tokens": max_tokens},
                    )
                latency = time.perf_counter() - started
                latency_ms = round(latency * 1000)
                data = response.json()
                if response.status_code >= 400:
                    has_next = attempt < retries or model_index < len(models) - 1
                    _record_llm("openrouter", model, latency, "error", data.get("usage"), str(response.status_code) if has_next else None)
                    attempts.append(
                        {
                            "provider": "openrouter",
                            "model": model,
                            "attempt": attempt,
                            "ok": False,
                            "status_code": response.status_code,
                            "latency_ms": latency_ms,
                            "details": data,
                        }
                    )
                    continue
                resolved_model = data.get("model", model)
                message = data.get("choices", [{}])[0].get("message", {}).get("content", "")
                _record_llm("openrouter", resolved_model, latency, "ok", data.get("usage"))
                try:
                    from app.metrics import record_agent_event

                    record_agent_event("llm-router", "llm_fallback_success", status="ok", provider="openrouter", model=resolved_model, latency_ms=latency_ms)
                except Exception:
                    pass
                return {
                    "ok": True,
                    "status": "ok",
                    "provider": data.get("provider", "openrouter"),
                    "model": resolved_model,
                    "latency_ms": latency_ms,
                    "attempt": attempt,
                    "fallback_index": model_index,
                    "usage": data.get("usage"),
                    "message": message,
                    "attempts": attempts,
                }
            except Exception as exc:
                latency = time.perf_counter() - started
                has_next = attempt < retries or model_index < len(models) - 1
                _record_llm("openrouter", model, latency, "exception", None, "exception" if has_next else None)
                attempts.append(
                    {
                        "provider": "openrouter",
                        "model": model,
                        "attempt": attempt,
                        "ok": False,
                        "status": "request_failed",
                        "message": str(exc),
                    }
                )
    return {"ok": False, "status": "openrouter_exhausted", "provider": "openrouter", "attempts": attempts}


async def call_ollama_cloud(messages: list[dict[str, str]], max_tokens: int = 320, request_timeout: float = 6) -> dict[str, Any]:
    api_key = os.getenv("OLLAMA_API_KEY", "")
    model = os.getenv("OLLAMA_MODEL", "deepseek-v4-flash:cloud")
    if not api_key:
        return {"ok": False, "status": "missing_key", "provider": "ollama", "model": model}
    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=request_timeout) as client:
            response = await client.post(
                "https://ollama.com/api/chat",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={"model": model, "messages": messages, "stream": False, "options": {"num_predict": max_tokens}},
            )
        latency = time.perf_counter() - started
        latency_ms = round(latency * 1000)
        data = response.json()
        if response.status_code >= 400:
            _record_llm("ollama", model, latency, "error")
            return {"ok": False, "status": "ollama_error", "provider": "ollama", "model": model, "status_code": response.status_code, "latency_ms": latency_ms, "details": data}
        message = (data.get("message") or {}).get("content", "")
        _record_llm("ollama", model, latency, "ok", data.get("usage"))
        try:
            from app.metrics import record_agent_event

            record_agent_event("llm-router", "ollama_cloud_success", status="ok", provider="ollama", model=model, latency_ms=latency_ms)
        except Exception:
            pass
        return {"ok": True, "status": "ok", "provider": "ollama", "model": model, "latency_ms": latency_ms, "message": message, "raw": data}
    except Exception as exc:
        latency = time.perf_counter() - started
        _record_llm("ollama", model, latency, "exception")
        return {"ok": False, "status": "request_failed", "provider": "ollama", "model": model, "message": str(exc)}


async def call_ollama_with_retry_budget(
    messages: list[dict[str, str]],
    max_tokens: int = 320,
    max_attempts: int | None = None,
    total_timeout: float | None = None,
) -> dict[str, Any]:
    model = os.getenv("OLLAMA_MODEL", "deepseek-v4-flash:cloud")
    attempts_limit = max(1, min(max_attempts or int(os.getenv("OLLAMA_MAX_RETRIES", "10")), 10))
    timeout_limit = max(1.0, float(total_timeout or os.getenv("OLLAMA_TOTAL_TIMEOUT_SECONDS", "120")))
    deadline = time.perf_counter() + timeout_limit
    attempts: list[dict[str, Any]] = []

    if not os.getenv("OLLAMA_API_KEY", ""):
        return {"ok": False, "status": "missing_key", "provider": "ollama", "model": model, "attempts": attempts}

    for attempt in range(1, attempts_limit + 1):
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            break
        per_attempt_timeout = max(0.5, min(float(os.getenv("OLLAMA_REQUEST_TIMEOUT_SECONDS", "12")), remaining))
        try:
            result = await asyncio.wait_for(
                call_ollama_cloud(messages, max_tokens=max_tokens, request_timeout=per_attempt_timeout),
                timeout=per_attempt_timeout + 0.25,
            )
        except TimeoutError:
            result = {
                "ok": False,
                "status": "timeout",
                "provider": "ollama",
                "model": model,
                "attempt": attempt,
                "latency_ms": round(per_attempt_timeout * 1000),
            }
            _record_llm("ollama", model, per_attempt_timeout, "timeout")
        result["attempt"] = attempt
        attempts.append(result)
        if result.get("ok"):
            return result | {"attempts": attempts, "ollama_attempts": attempt, "ollama_timeout_seconds": timeout_limit}
        if result.get("status_code") in {401, 403} or result.get("status") == "missing_key":
            _record_llm_retry("ollama", model, str(result.get("status_code") or result.get("status")), attempt)
            return {
                "ok": False,
                "status": "ollama_non_retryable",
                "provider": "ollama",
                "model": model,
                "attempts": attempts,
                "ollama_attempts": attempt,
                "ollama_timeout_seconds": timeout_limit,
            }
        if attempt < attempts_limit and time.perf_counter() < deadline:
            _record_llm_retry("ollama", model, str(result.get("status") or result.get("status_code") or "retry"), attempt)

    return {
        "ok": False,
        "status": "ollama_exhausted",
        "provider": "ollama",
        "model": model,
        "attempts": attempts,
        "ollama_attempts": len(attempts),
        "ollama_timeout_seconds": timeout_limit,
    }


async def call_local_ollama(messages: list[dict[str, str]], max_tokens: int = 320) -> dict[str, Any]:
    model = os.getenv("OLLAMA_MODEL", "deepseek-v4-flash:cloud")
    base_url = os.getenv("LOCAL_OLLAMA_BASE_URL", "http://localhost:11434/v1").rstrip("/")
    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=45) as client:
            response = await client.post(
                f"{base_url}/chat/completions",
                json={"model": model, "messages": messages, "stream": False, "max_tokens": max_tokens},
            )
        latency = time.perf_counter() - started
        latency_ms = round(latency * 1000)
        data = response.json()
        if response.status_code >= 400:
            _record_llm("ollama-local", model, latency, "error")
            return {"ok": False, "status": "local_ollama_error", "provider": "ollama-local", "model": model, "status_code": response.status_code, "latency_ms": latency_ms, "details": data}
        message = data.get("choices", [{}])[0].get("message", {}).get("content", "")
        _record_llm("ollama-local", model, latency, "ok", data.get("usage"))
        return {"ok": True, "status": "ok", "provider": "ollama-local", "model": model, "latency_ms": latency_ms, "message": message, "raw": data}
    except Exception as exc:
        latency = time.perf_counter() - started
        _record_llm("ollama-local", model, latency, "exception")
        return {"ok": False, "status": "request_failed", "provider": "ollama-local", "model": model, "message": str(exc)}


async def call_llm_fallback_chain(
    messages: list[dict[str, str]],
    primary_model: str | None = None,
    retries_per_model: int = 1,
    max_tokens: int = 320,
) -> dict[str, Any]:
    if os.getenv("TRIPPLANNER_DISABLE_LLM") == "1":
        return {"ok": False, "status": "disabled", "provider": "deterministic", "message": "", "fallback_chain": "disabled"}
    ollama = await call_ollama_with_retry_budget(messages, max_tokens=max_tokens)
    if ollama.get("ok"):
        return ollama | {"fallback_chain": "ollama_to_openrouter_chain"}
    openrouter = await call_openrouter_chain(messages, primary_model=primary_model, retries_per_model=retries_per_model, max_tokens=max_tokens)
    if openrouter.get("ok"):
        return openrouter | {
            "fallback_chain": "ollama_to_openrouter_chain",
            "ollama_cloud_result": ollama,
        }
    return openrouter | {
        "fallback_chain": "ollama_to_openrouter_chain_to_cache",
        "ollama_cloud_result": ollama,
    }
