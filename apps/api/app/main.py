from __future__ import annotations

import hmac
import json
import asyncio
import os
import sys
import time
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from urllib.parse import parse_qsl
from uuid import UUID, uuid4

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Response
from pydantic import BaseModel, Field
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

ROOT = Path(__file__).resolve().parents[3]
for path in [ROOT / "packages" / "shared" / "python", ROOT / "services" / "agents"]:
    sys.path.insert(0, str(path))

from trip_planner import plan_trip, plan_trip_cached_fallback
from trip_planner.city_catalog import suggest_cities
from trip_planner.llm_clients import call_llm_fallback_chain, openrouter_model_chain
from trip_planner.providers import ProviderGateway
from tripplanner_shared.schemas import PlanningStatus, ProviderHealth, TripCreate, TripStored

from .metrics import (
    active_planning_jobs,
    admin_metrics_summary,
    agent_retries_total,
    api_requests_total,
    guardrail_blocks_total,
    increment_agent_retry,
    llm_latency_seconds,
    llm_retries_total,
    observe_llm_call,
    planning_duration_seconds,
    planning_runs_total,
    recent_agent_logs,
    record_agent_event,
)
from .settings import settings

app = FastAPI(title="TripPlanner.AI API", version="0.1.0")

allow_all_cors = "*" in settings.cors_origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if allow_all_cors else list(settings.cors_origins),
    allow_credentials=not allow_all_cors,
    allow_methods=["*"],
    allow_headers=["*"],
)

TRIPS: dict[UUID, TripStored] = {}
IDEMPOTENCY: dict[tuple[str, str], UUID] = {}
ADMIN_SESSIONS: dict[str, tuple[str, float]] = {}

STAGE_LABELS = {
    "api:planning_started": "Запускаем планирование",
    "intent-validator:node_started": "Проверяем маршрут, даты и бюджет",
    "intent-validator:node_completed": "Маршрут, даты и бюджет проверены",
    "geo-resolver:node_started": "Разрешаем города и aliases",
    "geo-resolver:node_completed": "Города найдены",
    "segment-builder:node_started": "Строим сегменты маршрута",
    "segment-builder:node_completed": "Сегменты маршрута построены",
    "transport-search:node_started": "Ищем билеты и расписания по сегментам",
    "transport-search:node_completed": "Транспортные варианты собраны",
    "stay-search:node_started": "Ищем проживание",
    "stay-search:node_completed": "Варианты проживания собраны",
    "activity-search:node_started": "Ищем достопримечательности и места для питания",
    "activity-search:node_completed": "Достопримечательности и питание собраны",
    "budget-ranker:node_started": "Считаем бюджет и ранжируем варианты",
    "budget-ranker:node_completed": "Бюджет и рейтинг рассчитаны",
    "llm-router:node_started": "Готовим итоговое объяснение через LLM",
    "llm-router:node_completed": "Итоговое объяснение готово",
    "api:planning_timeout": "Переключаемся на degraded/cache fallback",
    "api:planning_finished": "План готов",
}


def _stage_label(item: dict) -> str:
    return STAGE_LABELS.get(f"{item.get('agent')}:{item.get('event')}", str(item.get("event") or "Обновляем план"))


class AdminLoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)


class AdminLoginResponse(BaseModel):
    token: str
    token_type: str = "bearer"
    username: str


class LLMOpsTestRequest(BaseModel):
    model: str | None = Field(default=None, max_length=120)
    prompt: str = Field(
        default="Проверь агентный контур TripPlanner.AI и верни короткий JSON: status, observation, next_step.",
        max_length=1200,
    )


class LLMOpsRetryTestRequest(LLMOpsTestRequest):
    retries: int = Field(default=1, ge=1, le=3)


@app.middleware("http")
async def metrics_middleware(request, call_next):
    response = await call_next(request)
    route = request.scope.get("route")
    api_requests_total.labels(path=getattr(route, "path", "unmatched"), method=request.method).inc()
    return response


def validate_telegram_init_data(init_data: str) -> bool:
    if not settings.enable_telegram_auth:
        return True
    if not init_data or not settings.telegram_bot_token:
        return False
    items = parse_qsl(init_data, keep_blank_values=True)
    pairs = dict(items)
    if len(pairs) != len(items):
        return False
    received_hash = pairs.pop("hash", None)
    if not received_hash:
        return False
    data_check_string = "\n".join(f"{key}={value}" for key, value in sorted(pairs.items()))
    secret_key = hmac.new(b"WebAppData", settings.telegram_bot_token.encode(), sha256).digest()
    calculated_hash = hmac.new(secret_key, data_check_string.encode(), sha256).hexdigest()
    if not hmac.compare_digest(calculated_hash.encode(), received_hash.encode()):
        return False
    try:
        age = time.time() - int(pairs.get("auth_date", ""))
        user_id = json.loads(pairs.get("user", "{}")).get("id")
        return -30 <= age <= settings.telegram_auth_max_age_seconds and type(user_id) is int and user_id > 0
    except (ValueError, TypeError, AttributeError):
        return False


async def require_telegram_user(x_telegram_init_data: str | None = Header(default=None)) -> str:
    if not validate_telegram_init_data(x_telegram_init_data or ""):
        guardrail_blocks_total.labels(code="invalid_telegram_init_data").inc()
        raise HTTPException(status_code=401, detail="invalid Telegram initData")
    if not settings.enable_telegram_auth:
        return "telegram-user-local"
    return str(json.loads(dict(parse_qsl(x_telegram_init_data or ""))["user"])["id"])


def owned_trip(trip_id: UUID, user: str) -> TripStored:
    trip = TRIPS.get(trip_id)
    if trip is None or trip.metadata.get("user_ref") != user:
        raise HTTPException(status_code=404, detail="trip not found")
    return trip


async def require_admin(authorization: str | None = Header(default=None), x_admin_token: str | None = Header(default=None)) -> str:
    bearer = ""
    if authorization and authorization.lower().startswith("bearer "):
        bearer = authorization.split(" ", 1)[1].strip()
    token = bearer or x_admin_token or ""
    if settings.admin_token and hmac.compare_digest(token.encode(), settings.admin_token.encode()):
        return "admin-env-token"
    if token and token in ADMIN_SESSIONS:
        username, expires = ADMIN_SESSIONS[token]
        if expires > time.time():
            return username
        del ADMIN_SESSIONS[token]
    raise HTTPException(status_code=403, detail="admin auth required")


async def probe_observability_service(name: str, base_url: str, health_path: str) -> dict:
    target_url = f"{base_url.rstrip('/')}{health_path}"
    try:
        async with httpx.AsyncClient(timeout=2) as client:
            response = await client.get(target_url)
        return {
            "name": name,
            "url": base_url,
            "health_url": target_url,
            "ok": response.is_success,
            "status": "ok" if response.is_success else "unavailable",
            "status_code": response.status_code,
        }
    except Exception as exc:
        return {
            "name": name,
            "url": base_url,
            "health_url": target_url,
            "ok": False,
            "status": "unavailable",
            "message": str(exc),
        }


@app.post("/api/admin/login", response_model=AdminLoginResponse)
async def admin_login(payload: AdminLoginRequest) -> AdminLoginResponse:
    if not hmac.compare_digest(payload.username.encode(), settings.admin_username.encode()) or not hmac.compare_digest(payload.password.encode(), settings.admin_password.encode()):
        raise HTTPException(status_code=401, detail="invalid admin credentials")
    token = str(uuid4())
    for old_token, (_, expires) in list(ADMIN_SESSIONS.items()):
        if expires <= time.time():
            del ADMIN_SESSIONS[old_token]
    ADMIN_SESSIONS[token] = (payload.username, time.time() + 8 * 3600)
    return AdminLoginResponse(token=token, username=payload.username)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "env": settings.app_env}


@app.get("/api/admin/health")
async def admin_health(admin: str = Depends(require_admin)) -> dict:
    provider_statuses = await ProviderGateway().health()
    grafana_status, prometheus_status = await asyncio.gather(
        probe_observability_service("grafana", settings.grafana_url, "/api/health"),
        probe_observability_service("prometheus", settings.prometheus_url, "/-/healthy"),
    )
    return {
        "status": "ok",
        "env": settings.app_env,
        "backend": {"ok": True, "service": "tripplanner-api"},
        "providers": {
            "ok": all(provider.ok for provider in provider_statuses),
            "items": [provider.model_dump(mode="json") for provider in provider_statuses],
        },
        "llmops": {
            "openrouter": {
                "ok": bool(settings.openrouter_api_key),
                "status": "configured" if settings.openrouter_api_key else "missing_key",
                "model": settings.openrouter_model,
                "fallback_models": list(settings.openrouter_fallback_models),
                "probe_endpoint": "/api/llmops/openrouter/test",
                "env_var": "OPENROUTER_API_KEY",
                "env_source": "backend process environment or project .env before backend start",
            },
            "ollama": {
                "ok": bool(settings.ollama_api_key),
                "status": "configured" if settings.ollama_api_key else "missing_key",
                "model": settings.ollama_model,
                "env_var": "OLLAMA_API_KEY",
            },
            "langsmith": {
                "ok": bool(settings.langsmith_api_key),
                "status": "configured" if settings.langsmith_api_key else "missing_key",
                "project": settings.langsmith_project,
                "env_var": "LANGSMITH_API_KEY",
            }
        },
        "observability": {
            "grafana": grafana_status,
            "prometheus": prometheus_status,
            "metrics": {"url": "/metrics", "ok": True, "status": "ok"},
        },
        "links": {
            "grafana": settings.grafana_url,
            "grafana_llmops_dashboard": f"{settings.grafana_url.rstrip('/')}/d/tripplanner-llmops/tripplanner-ai-llmops-agentic-health",
            "prometheus": settings.prometheus_url,
            "prometheus_metrics": "/metrics",
        },
        "admin": {"user": admin},
    }


@app.get("/api/admin/metrics-summary")
async def admin_metrics(admin: str = Depends(require_admin)) -> dict:
    return admin_metrics_summary() | {
        "links": {
            "grafana": settings.grafana_url,
            "grafana_llmops_dashboard": f"{settings.grafana_url.rstrip('/')}/d/tripplanner-llmops/tripplanner-ai-llmops-agentic-health",
            "prometheus": settings.prometheus_url,
            "prometheus_metrics": "/metrics",
        }
    }


@app.get("/api/admin/agent-logs")
async def admin_agent_logs(admin: str = Depends(require_admin)) -> dict:
    return {"items": recent_agent_logs()}


@app.get("/metrics")
async def metrics() -> Response:
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/api/geo/suggest")
async def geo_suggest(
    q: str = Query(min_length=2, max_length=100),
    limit: int = Query(default=30, ge=1, le=50),
    user: str = Depends(require_telegram_user),
) -> dict:
    return {"items": [item.model_dump(mode="json") for item in suggest_cities(q, limit)]}


@app.post("/api/trips", response_model=TripStored)
async def create_trip(
    payload: TripCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
    user: str = Depends(require_telegram_user),
) -> TripStored:
    key = (user, idempotency_key or "")
    if idempotency_key and key in IDEMPOTENCY:
        existing = owned_trip(IDEMPOTENCY[key], user)
        if existing.request != payload:
            raise HTTPException(status_code=409, detail="idempotency key already used with different request")
        return existing
    trip = TripStored(request=payload, metadata={"user_ref": user})
    TRIPS[trip.trip_id] = trip
    if idempotency_key:
        IDEMPOTENCY[key] = trip.trip_id
    return trip


@app.get("/api/trips/{trip_id}", response_model=TripStored)
async def get_trip(trip_id: UUID, user: str = Depends(require_telegram_user)) -> TripStored:
    trip = owned_trip(trip_id, user)
    return trip


@app.post("/api/trips/{trip_id}/plan", response_model=TripStored)
async def run_planning(
    trip_id: UUID,
    user: str = Depends(require_telegram_user),
) -> TripStored:
    trip = owned_trip(trip_id, user)
    if trip.status in {PlanningStatus.running, PlanningStatus.completed, PlanningStatus.degraded}:
        return trip

    start = time.perf_counter()
    trip.status = PlanningStatus.running
    trip.updated_at = datetime.now(timezone.utc)
    trace_id = str(uuid4())
    trip.metadata["trace_id"] = trace_id
    trip.metadata.pop("error", None)
    active_planning_jobs.inc()
    record_agent_event("api", "planning_started", trace_id=trace_id, trip_id=str(trip.trip_id), status="running")
    try:
        planning_timeout = float(os.getenv("PLANNING_TIMEOUT_SECONDS", "300"))
        try:
            result = await asyncio.wait_for(
                plan_trip(trip_id=trip.trip_id, request=trip.request, trace_id=trace_id),
                timeout=planning_timeout,
            )
        except TimeoutError:
            increment_agent_retry("api", "planning_timeout", trace_id)
            record_agent_event("api", "planning_timeout", trace_id=trace_id, trip_id=str(trip.trip_id), status="degraded")
            result = await plan_trip_cached_fallback(
                trip_id=trip.trip_id, request=trip.request, trace_id=trace_id,
                reason=f"planning_timeout_{planning_timeout:g}s",
            )
        trip.result = result
        trip.status = result.status
        planning_runs_total.labels(status=trip.status.value).inc()
        record_agent_event("api", "planning_finished", trace_id=trace_id, trip_id=str(trip.trip_id), status=trip.status.value)
    except asyncio.CancelledError:
        trip.status = PlanningStatus.failed
        record_agent_event("api", "planning_failed", trace_id=trace_id, trip_id=str(trip.trip_id), status="failed")
        raise
    except ValueError as exc:
        guardrail_blocks_total.labels(code="planning_validation_failed").inc()
        planning_runs_total.labels(status="failed").inc()
        trip.status = PlanningStatus.failed
        trip.metadata["error"] = str(exc)
        record_agent_event("api", "planning_failed", trace_id=trace_id, trip_id=str(trip.trip_id), status="failed", error=str(exc))
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        planning_runs_total.labels(status="failed").inc()
        trip.status = PlanningStatus.failed
        trip.metadata["error"] = "planning failed"
        record_agent_event("api", "planning_failed", trace_id=trace_id, trip_id=str(trip.trip_id), status="failed", error=str(exc))
        raise HTTPException(status_code=500, detail="planning failed") from exc
    finally:
        planning_duration_seconds.observe(time.perf_counter() - start)
        active_planning_jobs.dec()
        trip.updated_at = datetime.now(timezone.utc)
    return trip


@app.get("/api/trips/{trip_id}/results")
async def get_results(trip_id: UUID, user: str = Depends(require_telegram_user)) -> dict:
    trip = owned_trip(trip_id, user)
    if trip.result is None:
        raise HTTPException(status_code=409, detail="planning result is not ready")
    return trip.result.model_dump(mode="json")


@app.get("/api/trips/{trip_id}/events")
async def get_events(trip_id: UUID, user: str = Depends(require_telegram_user)) -> dict:
    trip = owned_trip(trip_id, user)
    trace_id = trip.metadata.get("trace_id")
    logs = [
        item
        for item in recent_agent_logs()
        if trace_id and item.get("trace_id") == trace_id
    ]
    stage_events = [
        {
            "ts": item.get("ts"),
            "agent": item.get("agent"),
            "event": item.get("event"),
            "status": item.get("status"),
            "label": _stage_label(item),
        }
        for item in logs
        if f"{item.get('agent')}:{item.get('event')}" in STAGE_LABELS
    ]
    current_step = stage_events[-1] if stage_events else {
        "agent": "api",
        "event": "draft" if trip.status == PlanningStatus.draft else "planning_started",
        "status": trip.status,
        "label": "Ожидаем запуск планирования" if trip.status == PlanningStatus.draft else "Запускаем планирование",
    }
    return {
        "trip_id": str(trip_id),
        "status": trip.status,
        "trace_id": trace_id,
        "current_step": current_step,
        "agent_events": stage_events[-30:],
        "events": [
            {"step": "validate", "status": "done" if trip.status != PlanningStatus.draft else "pending"},
            {"step": "transport", "status": "done" if trip.result else "pending"},
            {"step": "stays", "status": "done" if trip.result else "pending"},
            {"step": "rank", "status": "done" if trip.result else "pending"},
        ],
    }


@app.get("/api/providers/health", response_model=ProviderHealth)
async def providers_health(user: str = Depends(require_telegram_user)) -> ProviderHealth:
    return ProviderHealth(providers=await ProviderGateway().health())


@app.post("/api/llmops/openrouter/test")
async def llmops_openrouter_test(payload: LLMOpsRetryTestRequest, admin: str = Depends(require_admin)) -> dict:
    if not settings.openrouter_api_key and not settings.ollama_api_key:
        return {
            "ok": False,
            "status": "missing_key",
            "message": "OPENROUTER_API_KEY и OLLAMA_API_KEY не заданы в окружении backend. Ключи не вводятся в UI, чтобы не утекать в браузер.",
        }
    started = time.perf_counter()
    model = payload.model or settings.openrouter_model
    result = await call_llm_fallback_chain(
        [
            {
                "role": "system",
                "content": "Ты LLMOps probe для многоагентного планировщика путешествий. Отвечай кратко и только по фактам запуска.",
            },
            {"role": "user", "content": payload.prompt},
        ],
        primary_model=model,
        retries_per_model=payload.retries,
    )
    result["latency_total_ms"] = round((time.perf_counter() - started) * 1000)
    result["openrouter_model_chain"] = openrouter_model_chain(model)
    if result.get("ok"):
        record_agent_event("llm-router", "llmops_probe", status="ok", provider=result.get("provider"), model=result.get("model"))
        return result
    record_agent_event("llm-router", "llmops_probe", status="degraded", provider=result.get("provider"), model=result.get("model"))
    return {
        "ok": True,
        "llm_ok": False,
        "status": "degraded_deterministic",
        "message": "Все cloud/local LLM fallback попытки не дали ответ. Детерминированный агентный контур активен: geo, transport, stays, activities, budget работают без генеративной модели.",
        "latency_total_ms": result["latency_total_ms"],
        "openrouter_model_chain": result["openrouter_model_chain"],
        "failure_report": result,
    }
