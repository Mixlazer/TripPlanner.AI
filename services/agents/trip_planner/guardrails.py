from __future__ import annotations

from datetime import date

from tripplanner_shared.schemas import TripCreate, TripResult


MAX_TRIP_DAYS = 60
MAX_CITIES = 5


def validate_trip_request(request: TripCreate) -> list[str]:
    warnings: list[str] = []
    if len(request.cities) > MAX_CITIES:
        raise ValueError("route can contain no more than 5 cities")
    if request.date_start < date.today():
        raise ValueError("date_start cannot be in the past")
    if (request.date_end - request.date_start).days > MAX_TRIP_DAYS:
        raise ValueError(f"trip range cannot exceed {MAX_TRIP_DAYS} days")
    if request.budget.amount < 10_000:
        warnings.append("Бюджет выглядит низким для поездки с транспортом и проживанием.")
    return warnings


def validate_grounded_result(result: TripResult) -> list[str]:
    warnings = list(result.warnings)
    for segment_id, offers in result.transport_offers.items():
        if not offers:
            warnings.append(f"Для сегмента {segment_id} не найдено транспортных вариантов.")
        for offer in offers:
            if not offer.provider or not offer.source_url:
                try:
                    from app.metrics import increment_hallucination_block

                    increment_hallucination_block("guardrails-final-check", "transport_offer_missing_source")
                except Exception:
                    pass
                raise ValueError(f"transport offer {offer.offer_id} is missing source/provider")
    for city_id, offers in result.stay_offers.items():
        if len(offers) < 5:
            warnings.append(f"Для города {city_id} найдено меньше 5 вариантов размещения.")
        for offer in offers:
            if not offer.provider or not offer.source_url:
                try:
                    from app.metrics import increment_hallucination_block

                    increment_hallucination_block("guardrails-final-check", "stay_offer_missing_source")
                except Exception:
                    pass
                raise ValueError(f"stay offer {offer.offer_id} is missing source/provider")
    return warnings
