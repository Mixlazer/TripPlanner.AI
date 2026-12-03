from __future__ import annotations

import inspect
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field


class AgentCard(BaseModel):
    agent_id: str
    name: str
    version: str = "0.1.0"
    description: str
    capabilities: list[str]
    input_schema: str
    output_schema: str
    endpoint: str | None = None


class A2AMessage(BaseModel):
    message_id: str = Field(default_factory=lambda: str(uuid4()))
    trace_id: str
    sender: str
    recipient: str
    task: str
    intent: str
    payload: dict[str, Any]
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    reply_to: str | None = None


class A2AResult(BaseModel):
    message_id: str
    trace_id: str
    sender: str
    recipient: str
    status: Literal["ok", "degraded", "failed"]
    payload: dict[str, Any] = Field(default_factory=dict)
    error_code: str | None = None
    error_message: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


A2AHandler = Callable[[A2AMessage], A2AResult | Awaitable[A2AResult]]


class InProcessA2ABus:
    """A transport-neutral A2A contract with an in-process development runtime."""

    def __init__(self) -> None:
        self._cards: dict[str, AgentCard] = {}
        self._handlers: dict[str, A2AHandler] = {}

    def register(self, card: AgentCard, handler: A2AHandler) -> None:
        self._cards[card.agent_id] = card
        self._handlers[card.agent_id] = handler

    def cards(self) -> list[AgentCard]:
        return list(self._cards.values())

    async def send(self, message: A2AMessage) -> A2AResult:
        started = time.perf_counter()
        handler = self._handlers.get(message.recipient)
        if handler is None:
            try:
                from app.metrics import increment_agent_retry, observe_agent_node, record_agent_event

                observe_agent_node(message.recipient, time.perf_counter() - started, "failed", message.trace_id)
                increment_agent_retry(message.recipient, "agent_not_found", message.trace_id)
                record_agent_event(message.recipient, "agent_not_found", status="failed", trace_id=message.trace_id)
            except Exception:
                pass
            return A2AResult(
                message_id=message.message_id,
                trace_id=message.trace_id,
                sender=message.recipient,
                recipient=message.sender,
                status="failed",
                error_code="agent_not_found",
                error_message=f"Agent {message.recipient} is not registered",
            )

        try:
            try:
                from app.metrics import record_agent_event

                record_agent_event(
                    message.recipient,
                    "node_started",
                    status="running",
                    trace_id=message.trace_id,
                    message_id=message.message_id,
                    task=message.task,
                    intent=message.intent,
                )
            except Exception:
                pass
            result = handler(message)
            if inspect.isawaitable(result):
                result = await result
            try:
                from app.metrics import observe_agent_node, record_agent_event

                observe_agent_node(message.recipient, time.perf_counter() - started, result.status, message.trace_id)
                record_agent_event(
                    message.recipient,
                    "a2a_message",
                    status=result.status,
                    trace_id=message.trace_id,
                    message_id=message.message_id,
                    task=message.task,
                    intent=message.intent,
                )
            except Exception:
                pass
            return result
        except Exception as exc:
            try:
                from app.metrics import increment_agent_retry, observe_agent_node, record_agent_event

                observe_agent_node(message.recipient, time.perf_counter() - started, "failed", message.trace_id)
                increment_agent_retry(message.recipient, "exception", message.trace_id)
                record_agent_event(message.recipient, "exception", status="failed", trace_id=message.trace_id, error=str(exc))
            except Exception:
                pass
            raise
