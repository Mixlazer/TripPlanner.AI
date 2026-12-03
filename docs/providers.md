# Providers

## Implemented

- `yandex_rasp_sandbox`: mock normalized schedule data.
- `aviasales_sandbox`: mock cached aviation data.
- `ground_estimate`: mock auto/taxi estimates.
- `hotels_sandbox`: mock stay options.

## Production Adapter Rules

- Add a provider only behind `ProviderGateway`.
- Store raw payload references for debugging and audits.
- Normalize times to UTC plus city-local display on the frontend.
- Surface provider failure independently from backend failure.
- Respect provider attribution requirements.

## Yandex Schedule

Use for trains, suburban trains, buses, stations, and timetable data. Do not mark timetable-only data as confirmed ticket inventory.

## Travelpayouts / Aviasales

Use for aviation data and travel feeds. Cached prices should be marked `cached` unless a live availability endpoint confirms them.

## Hotels

Use official partner APIs or sandbox mocks. Browser automation is acceptable for QA/prototyping, not as the default production data source.

