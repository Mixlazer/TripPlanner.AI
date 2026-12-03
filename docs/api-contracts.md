# API Contracts

Primary endpoints:

- `GET /health`
- `GET /metrics`
- `GET /api/geo/suggest?q=&limit=`
- `POST /api/trips`
- `GET /api/trips/{trip_id}`
- `POST /api/trips/{trip_id}/plan`
- `GET /api/trips/{trip_id}/events`
- `GET /api/trips/{trip_id}/results`
- `GET /api/providers/health`

Shared DTOs live in:

- Python: `packages/shared/python/tripplanner_shared/schemas.py`
- TypeScript: `packages/shared/typescript/src/types.ts`

Rules:

- API must return normalized DTOs only.
- All offers must include `provider`, `source_url`, `fetched_at`, `availability_status`, and `confidence`.
- Cached and estimated data must never be presented as confirmed booking availability.

