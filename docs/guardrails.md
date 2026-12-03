# Guardrails

Current baseline:

- Route must contain 2-5 unique cities.
- Date end must be after date start.
- Trip cannot exceed the configured max range.
- Stay nights plus travel days must fit date range.
- Budget must be positive.
- Every offer must include source and provider.
- Telegram initData validation can be enabled with `ENABLE_TELEGRAM_AUTH=true`.
- Planning endpoint uses idempotency keys and avoids rerunning completed trips.

Production additions:

- Redis-backed rate limits.
- Distributed locks for active planning jobs.
- Provider quotas and circuit breakers.
- Queue timeouts and cancellation.
- Prompt injection filters over provider text.
- Output size limits.

