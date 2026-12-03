# Architecture

TripPlanner.AI is split into product, data, agent, provider, and LLMOps boundaries so implementation details do not leak across the system.

## Layers

1. Telegram Mini App UI: mobile React UI, Telegram WebApp integration, route builder, map, filters, results.
2. API Backend: auth, validation, trip lifecycle, planning job entrypoints, metrics.
3. Provider Gateway: normalized interface for transport, stays, geo, maps, and LLM providers.
4. Agent Runtime: A2A message contract, LangGraph-ready orchestration, deterministic degraded mode.
5. Ranking Engine: transport/stay scoring and diversity.
6. Data Layer: Postgres/PostGIS, Redis, object storage.
7. LLMOps/MLOps/Observability: Prometheus, Grafana, Loki, Tempo, LangSmith, evals, model routing.

## Current Runtime Shape

The first implementation uses an in-process A2A bus and deterministic sandbox providers. This keeps the complete trip planning path executable without external keys while preserving the public contracts required for production adapters.

