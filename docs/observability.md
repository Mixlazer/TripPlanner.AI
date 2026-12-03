# Observability

Grafana is the single operational pane.

## Prometheus

Collect:

- API RPS, latency, errors.
- Planning run count and duration.
- Provider latency and failures.
- LLM token/cost/fallback metrics.
- Agent node duration and failures.
- Guardrail blocks.

## Loki

Collect service logs with `trace_id`, `trip_id`, and hashed user reference.

## Tempo

Collect distributed traces from API to provider calls and agent calls.

## LangSmith

Use for LLM and agent debugging, prompt versioning, run trees, and evals. Export aggregate LangSmith metrics into Grafana rather than using LangSmith as the only monitoring surface.

