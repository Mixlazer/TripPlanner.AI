from __future__ import annotations

import time
from collections import deque
from datetime import datetime, timezone
from threading import Lock
from typing import Any

from prometheus_client import Counter, Gauge, Histogram


api_requests_total = Counter("tripplanner_api_requests_total", "API requests", ["path", "method"])
planning_runs_total = Counter("tripplanner_planning_runs_total", "Planning runs", ["status"])
guardrail_blocks_total = Counter("tripplanner_guardrail_blocks_total", "Guardrail blocks", ["code"])
planning_duration_seconds = Histogram("tripplanner_planning_duration_seconds", "Planning duration", buckets=(0.1, 0.5, 1, 2.5, 5, 10, 30, 60))

agent_node_duration_seconds = Histogram(
    "tripplanner_agent_node_duration_seconds",
    "Agent node duration",
    ["agent", "status"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30),
)
agent_node_runs_total = Counter("tripplanner_agent_node_runs_total", "Agent node runs", ["agent", "status"])
agent_retries_total = Counter("tripplanner_agent_retries_total", "Agent retries", ["agent", "reason"])
agent_hallucination_blocks_total = Counter("tripplanner_agent_hallucination_blocks_total", "Grounding/hallucination guardrail blocks", ["agent", "reason"])
llm_calls_total = Counter("tripplanner_llm_calls_total", "LLM calls", ["provider", "model", "status"])
llm_retries_total = Counter("tripplanner_llm_retries_total", "LLM retries", ["provider", "model", "reason"])
llm_latency_seconds = Histogram(
    "tripplanner_llm_latency_seconds",
    "LLM latency",
    ["provider", "model", "status"],
    buckets=(0.1, 0.25, 0.5, 1, 2.5, 5, 10, 20, 40, 80),
)
llm_tokens_total = Counter("tripplanner_llm_tokens_total", "LLM tokens", ["provider", "model", "direction"])
active_planning_jobs = Gauge("tripplanner_active_planning_jobs", "Active planning jobs")

_LOCK = Lock()
_AGENT_LOGS: deque[dict[str, Any]] = deque(maxlen=300)
_AGENT_LATENCIES: deque[dict[str, Any]] = deque(maxlen=1000)
_LLM_LATENCIES: deque[dict[str, Any]] = deque(maxlen=1000)
_RETRY_EVENTS: deque[dict[str, Any]] = deque(maxlen=300)
_HALLUCINATION_EVENTS: deque[dict[str, Any]] = deque(maxlen=300)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def record_agent_event(agent: str, event: str, status: str = "ok", trace_id: str | None = None, trip_id: str | None = None, **fields: Any) -> None:
    with _LOCK:
        _AGENT_LOGS.append(
            {
                "ts": now_iso(),
                "agent": agent,
                "event": event,
                "status": status,
                "trace_id": trace_id,
                "trip_id": trip_id,
                **fields,
            }
        )


def observe_agent_node(agent: str, duration_seconds: float, status: str, trace_id: str | None = None, trip_id: str | None = None) -> None:
    agent_node_runs_total.labels(agent=agent, status=status).inc()
    agent_node_duration_seconds.labels(agent=agent, status=status).observe(duration_seconds)
    with _LOCK:
        _AGENT_LATENCIES.append({"ts": time.time(), "agent": agent, "status": status, "latency_ms": round(duration_seconds * 1000, 2)})
    record_agent_event(agent, "node_completed", status=status, trace_id=trace_id, trip_id=trip_id, latency_ms=round(duration_seconds * 1000, 2))


def observe_llm_call(provider: str, model: str, latency_seconds: float, status: str, usage: dict[str, Any] | None = None) -> None:
    llm_calls_total.labels(provider=provider, model=model, status=status).inc()
    llm_latency_seconds.labels(provider=provider, model=model, status=status).observe(latency_seconds)
    usage = usage or {}
    for direction, keys in {"input": ("prompt_tokens", "input_tokens"), "output": ("completion_tokens", "output_tokens")}.items():
        value = next((usage.get(key) for key in keys if usage.get(key) is not None), 0)
        if value:
            llm_tokens_total.labels(provider=provider, model=model, direction=direction).inc(float(value))
    with _LOCK:
        _LLM_LATENCIES.append({"ts": time.time(), "provider": provider, "model": model, "status": status, "latency_ms": round(latency_seconds * 1000, 2)})
    record_agent_event("llm-router", "llm_call", status=status, provider=provider, model=model, latency_ms=round(latency_seconds * 1000, 2))


def increment_agent_retry(agent: str, reason: str, trace_id: str | None = None) -> None:
    agent_retries_total.labels(agent=agent, reason=reason).inc()
    with _LOCK:
        _RETRY_EVENTS.append({"ts": now_iso(), "agent": agent, "reason": reason, "trace_id": trace_id})
    record_agent_event(agent, "retry", status="retry", trace_id=trace_id, reason=reason)


def increment_hallucination_block(agent: str, reason: str, trace_id: str | None = None) -> None:
    agent_hallucination_blocks_total.labels(agent=agent, reason=reason).inc()
    with _LOCK:
        _HALLUCINATION_EVENTS.append({"ts": now_iso(), "agent": agent, "reason": reason, "trace_id": trace_id})
    record_agent_event(agent, "hallucination_block", status="blocked", trace_id=trace_id, reason=reason)


def _percentile(values: list[float], percentile: float) -> float:
    if not values:
        return 0
    values = sorted(values)
    index = min(len(values) - 1, max(0, round((percentile / 100) * (len(values) - 1))))
    return round(values[index], 2)


def _bucket_recent_events(items: list[dict[str, Any]], minutes: int = 15) -> list[dict[str, Any]]:
    now = datetime.now(timezone.utc)
    buckets: dict[str, int] = {}
    for item in items:
        raw_ts = item.get("ts")
        try:
            parsed = datetime.fromisoformat(str(raw_ts))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
        except Exception:
            continue
        age_minutes = int((now - parsed.astimezone(timezone.utc)).total_seconds() // 60)
        if 0 <= age_minutes < minutes:
            label = parsed.astimezone(timezone.utc).strftime("%H:%M")
            buckets[label] = buckets.get(label, 0) + 1
    return [{"label": key, "value": value} for key, value in sorted(buckets.items())]


def admin_metrics_summary() -> dict[str, Any]:
    with _LOCK:
        agent_latencies = list(_AGENT_LATENCIES)
        llm_latencies = list(_LLM_LATENCIES)
        logs = list(_AGENT_LOGS)[-80:]
        retries = list(_RETRY_EVENTS)
        hallucinations = list(_HALLUCINATION_EVENTS)
    agent_values = [item["latency_ms"] for item in agent_latencies]
    llm_values = [item["latency_ms"] for item in llm_latencies]
    return {
        "agent_latency_ms": {
            "p50": _percentile(agent_values, 50),
            "p95": _percentile(agent_values, 95),
            "p99": _percentile(agent_values, 99),
            "samples": len(agent_values),
        },
        "llm_latency_ms": {
            "p50": _percentile(llm_values, 50),
            "p95": _percentile(llm_values, 95),
            "p99": _percentile(llm_values, 99),
            "samples": len(llm_values),
        },
        "recent_agent_logs": logs,
        "retry_events": {
            "total": len(retries),
            "recent": retries[-20:],
        },
        "hallucination_blocks": {
            "total": len(hallucinations),
            "recent": hallucinations[-20:],
        },
        "charts": {
            "agent_latency_ms": [
                {"label": item["agent"], "value": item["latency_ms"], "status": item["status"]}
                for item in agent_latencies[-40:]
            ],
            "llm_latency_ms": [
                {"label": item["model"], "value": item["latency_ms"], "status": item["status"]}
                for item in llm_latencies[-40:]
            ],
            "retries": _bucket_recent_events(retries),
            "hallucinations": _bucket_recent_events(hallucinations),
        },
    }


def recent_agent_logs() -> list[dict[str, Any]]:
    with _LOCK:
        return list(_AGENT_LOGS)[-100:]
