from __future__ import annotations

import asyncio
from datetime import timedelta
from math import ceil
from uuid import UUID

from tripplanner_shared.schemas import (
    ActivityOffer,
    BudgetSummary,
    City,
    DateRange,
    PlanningStatus,
    StayOffer,
    TransportOffer,
    TripCreate,
    TripResult,
    TripSegment,
)

from .a2a import A2AMessage, A2AResult, AgentCard, InProcessA2ABus
from .city_catalog import get_city
from .guardrails import validate_grounded_result, validate_trip_request
from .llm_router import LLMRouter
from .providers import MockActivityProvider, MockAviasalesProvider, MockGroundEstimateProvider, MockStayProvider, MockYandexScheduleProvider, ProviderGateway
from .ranking import rank_stays, rank_transport


def _ok(message: A2AMessage, payload: dict) -> A2AResult:
    return A2AResult(
        message_id=message.message_id,
        trace_id=message.trace_id,
        sender=message.recipient,
        recipient=message.sender,
        status="ok",
        payload=payload,
    )


def _stop_key(city_id: str, seen: set[str], position: int) -> str:
    if city_id not in seen:
        seen.add(city_id)
        return city_id
    return f"{city_id}_stop_{position}"


class TripPlanningRuntime:
    def __init__(self) -> None:
        self.bus = InProcessA2ABus()
        self.providers = ProviderGateway()
        self.llm_router = LLMRouter()
        self._register_agents()

    def _register_agents(self) -> None:
        self.bus.register(
            AgentCard(
                agent_id="intent-validator",
                name="IntentValidatorAgent",
                description="Validates required trip planning inputs and cheap guardrails.",
                capabilities=["validate_trip_request", "rate_limit_ready"],
                input_schema="TripCreate",
                output_schema="warnings[]",
            ),
            self._intent_validator,
        )
        self.bus.register(
            AgentCard(
                agent_id="geo-resolver",
                name="GeoResolverAgent",
                description="Resolves city IDs to canonical city records.",
                capabilities=["city_resolution", "alias_safe"],
                input_schema="city_ids[]",
                output_schema="City[]",
            ),
            self._geo_resolver,
        )
        self.bus.register(
            AgentCard(
                agent_id="segment-builder",
                name="SegmentBuilderAgent",
                description="Builds route segments and segment date windows.",
                capabilities=["segment_building"],
                input_schema="TripCreate+City[]",
                output_schema="TripSegment[]",
            ),
            self._segment_builder,
        )
        self.bus.register(
            AgentCard(
                agent_id="budget-ranker",
                name="BudgetAndRankingAgent",
                description="Ranks offers and computes a budget breakdown.",
                capabilities=["ranking", "budget_validation"],
                input_schema="offers",
                output_schema="ranked_offers+BudgetSummary",
            ),
            self._budget_ranker,
        )
        self.bus.register(
            AgentCard(
                agent_id="transport-search",
                name="TransportSearchAgent",
                description="Searches transport offers through the Provider Gateway.",
                capabilities=["transport_search", "provider_fallback"],
                input_schema="TripSegment+Preferences",
                output_schema="TransportOffer[]",
            ),
            self._transport_search,
        )
        self.bus.register(
            AgentCard(
                agent_id="stay-search",
                name="StaySearchAgent",
                description="Searches stay options through the Provider Gateway.",
                capabilities=["stay_search", "provider_fallback"],
                input_schema="City+DateRange",
                output_schema="StayOffer[]",
            ),
            self._stay_search,
        )
        self.bus.register(
            AgentCard(
                agent_id="activity-search",
                name="ActivitySearchAgent",
                description="Searches attractions and food places through the Provider Gateway.",
                capabilities=["places_search", "provider_fallback"],
                input_schema="City",
                output_schema="ActivityOffer[]",
            ),
            self._activity_search,
        )

    async def _intent_validator(self, message: A2AMessage) -> A2AResult:
        request = TripCreate.model_validate(message.payload["request"])
        warnings = validate_trip_request(request)
        return _ok(message, {"warnings": warnings})

    async def _geo_resolver(self, message: A2AMessage) -> A2AResult:
        request = TripCreate.model_validate(message.payload["request"])
        cities = []
        missing = []
        for city_input in request.cities:
            city = get_city(city_input.city_id)
            if city is None:
                missing.append(city_input.city_id)
            else:
                cities.append(city)
        if missing:
            return A2AResult(
                message_id=message.message_id,
                trace_id=message.trace_id,
                sender=message.recipient,
                recipient=message.sender,
                status="failed",
                error_code="city_not_found",
                error_message=f"Unknown city_id: {missing[0]}",
            )
        return _ok(message, {"cities": [city.model_dump(mode="json") for city in cities]})

    async def _segment_builder(self, message: A2AMessage) -> A2AResult:
        request = TripCreate.model_validate(message.payload["request"])
        cities = [get_city(city.city_id) for city in request.cities]
        if any(city is None for city in cities):
            return A2AResult(
                message_id=message.message_id,
                trace_id=message.trace_id,
                sender=message.recipient,
                recipient=message.sender,
                status="failed",
                error_code="city_not_found",
            )
        segments = []
        cursor = request.date_start
        resolved_cities = [city for city in cities if city is not None]
        for index in range(len(resolved_cities) - 1):
            from_city = resolved_cities[index]
            to_city = resolved_cities[index + 1]
            segment = TripSegment(
                segment_id=f"seg_{index + 1}",
                from_city=from_city,
                to_city=to_city,
                position=index + 1,
                date_window_start=cursor,
                date_window_end=min(cursor + timedelta(days=1), request.date_end),
            )
            segments.append(segment)
            stay_nights = request.stays[index].nights if index < len(request.stays) else 0
            cursor = segment.date_window_end + timedelta(days=stay_nights)
        return _ok(message, {"segments": [segment.model_dump(mode="json") for segment in segments]})

    async def _budget_ranker(self, message: A2AMessage) -> A2AResult:
        request = TripCreate.model_validate(message.payload["request"])
        transport_offers = {
            segment_id: rank_transport(
                [TransportOffer.model_validate(item) for item in offers],
                request.preferences,
            )
            for segment_id, offers in message.payload["transport_offers"].items()
        }
        stay_offers = {
            city_id: rank_stays([StayOffer.model_validate(item) for item in offers], request.preferences)
            for city_id, offers in message.payload["stay_offers"].items()
        }
        rooms_count = max(1, ceil(request.travelers_count / 2))
        transport_total = sum((offers[0].price_amount if offers else 0) for offers in transport_offers.values()) * request.travelers_count
        stay_total = sum((offers[0].price_amount if offers else 0) for offers in stay_offers.values()) * rooms_count
        reserve = int(request.budget.amount * 0.12)
        local_transfers = 2500 * max(len(request.cities) - 1, 1) * request.travelers_count
        total = transport_total + stay_total + reserve + local_transfers
        warnings: list[str] = []
        if total > request.budget.amount:
            warnings.append("Плановая сумма превышает бюджет. Используйте фильтр 'дешевле' или сократите ночи.")
        budget = BudgetSummary(
            transport_total=transport_total,
            stay_total=stay_total,
            reserve_amount=reserve,
            estimated_local_transfer_total=local_transfers,
            total_planned=total,
            unallocated=request.budget.amount - total,
            currency=request.budget.currency,
            warnings=warnings,
        )
        return _ok(
            message,
            {
                "transport_offers": {
                    key: [offer.model_dump(mode="json") for offer in offers]
                    for key, offers in transport_offers.items()
                },
                "stay_offers": {
                    key: [offer.model_dump(mode="json") for offer in offers]
                    for key, offers in stay_offers.items()
                },
                "budget_summary": budget.model_dump(mode="json"),
            },
        )

    async def _transport_search(self, message: A2AMessage) -> A2AResult:
        request = TripCreate.model_validate(message.payload["request"])
        segment = TripSegment.model_validate(message.payload["segment"])
        offers = await self.providers.search_transport(
            segment,
            request.preferences.transport_modes,
            request.preferences.max_transfers,
        )
        return _ok(message, {"offers": [offer.model_dump(mode="json") for offer in offers]})

    async def _stay_search(self, message: A2AMessage) -> A2AResult:
        city = City.model_validate(message.payload["city"])
        date_range = DateRange.model_validate(message.payload["date_range"])
        offers = await self.providers.search_stays(city, date_range)
        return _ok(message, {"offers": [offer.model_dump(mode="json") for offer in offers]})

    async def _activity_search(self, message: A2AMessage) -> A2AResult:
        city = City.model_validate(message.payload["city"])
        offers = await self.providers.search_activities(city)
        return _ok(message, {"offers": [offer.model_dump(mode="json") for offer in offers]})

    async def plan(self, trip_id: UUID, request: TripCreate, trace_id: str) -> TripResult:
        intent = await self.bus.send(
            A2AMessage(trace_id=trace_id, sender="api", recipient="intent-validator", task="plan_trip", intent="validate", payload={"request": request.model_dump(mode="json")})
        )
        if intent.status == "failed":
            raise ValueError(intent.error_message or intent.error_code or "intent validation failed")
        warnings = list(intent.payload.get("warnings", []))

        geo = await self.bus.send(
            A2AMessage(trace_id=trace_id, sender="api", recipient="geo-resolver", task="plan_trip", intent="resolve_geo", payload={"request": request.model_dump(mode="json")})
        )
        if geo.status == "failed":
            raise ValueError(geo.error_message or geo.error_code or "geo resolution failed")
        cities = [get_city(city["city_id"]) for city in geo.payload["cities"]]
        resolved_cities = [city for city in cities if city is not None]

        built = await self.bus.send(
            A2AMessage(trace_id=trace_id, sender="api", recipient="segment-builder", task="plan_trip", intent="build_segments", payload={"request": request.model_dump(mode="json")})
        )
        if built.status == "failed":
            raise ValueError(built.error_message or built.error_code or "segment build failed")
        segments = [TripSegment.model_validate(segment) for segment in built.payload["segments"]]

        async def search_transport():
            transport_by_segment = {}
            for segment in segments:
                searched = await self.bus.send(
                    A2AMessage(
                        trace_id=trace_id,
                        sender="segment-builder",
                        recipient="transport-search",
                        task="plan_trip",
                        intent="search_transport",
                        payload={
                            "request": request.model_dump(mode="json"),
                            "segment": segment.model_dump(mode="json"),
                        },
                    )
                )
                if searched.status == "failed":
                    warnings.append(searched.error_message or searched.error_code or "Не удалось найти транспорт по сегменту")
                    transport_by_segment[segment.segment_id] = []
                else:
                    transport_by_segment[segment.segment_id] = [
                        TransportOffer.model_validate(item) for item in searched.payload["offers"]
                    ]
            return transport_by_segment

        async def search_stops():
            stay_by_city = {}
            activity_by_city = {}
            seen_stay_city_ids: set[str] = set()
            for position, city in enumerate(resolved_cities[1:], start=2):
                key = _stop_key(city.city_id, seen_stay_city_ids, position)
                nights = request.stays[position - 2].nights
                check_in = segments[position - 2].date_window_end
                stay_dates = DateRange(start=check_in, end=check_in + timedelta(days=nights))
                searched_stays = await self.bus.send(
                    A2AMessage(
                        trace_id=trace_id,
                        sender="segment-builder",
                        recipient="stay-search",
                        task="plan_trip",
                        intent="search_stays",
                        payload={
                            "city": city.model_dump(mode="json"),
                            "date_range": stay_dates.model_dump(mode="json"),
                        },
                    )
                ) if nights else None
                if searched_stays is None:
                    pass
                elif searched_stays.status == "failed":
                    warnings.append(searched_stays.error_message or searched_stays.error_code or "Не удалось найти проживание")
                    stay_by_city[key] = []
                else:
                    stay_by_city[key] = [StayOffer.model_validate(item) for item in searched_stays.payload["offers"]]
                searched_activities = await self.bus.send(
                    A2AMessage(
                        trace_id=trace_id,
                        sender="segment-builder",
                        recipient="activity-search",
                        task="plan_trip",
                        intent="search_activities",
                        payload={"city": city.model_dump(mode="json")},
                    )
                )
                if searched_activities.status == "failed":
                    warnings.append(searched_activities.error_message or searched_activities.error_code or "Не удалось найти активности")
                    activity_by_city[key] = []
                else:
                    activity_by_city[key] = [
                        ActivityOffer.model_validate(item) for item in searched_activities.payload["offers"]
                    ]
            return stay_by_city, activity_by_city

        # Keep place searches sequential because stays and activities use the same OSM hosts.
        transport, stops = await asyncio.gather(search_transport(), search_stops(), return_exceptions=True)
        for outcome in (transport, stops):
            if isinstance(outcome, BaseException):
                raise outcome
        transport_by_segment = transport
        stay_by_city, activity_by_city = stops

        ranked = await self.bus.send(
            A2AMessage(
                trace_id=trace_id,
                sender="api",
                recipient="budget-ranker",
                task="plan_trip",
                intent="rank_and_budget",
                payload={
                    "request": request.model_dump(mode="json"),
                    "transport_offers": {
                        key: [offer.model_dump(mode="json") for offer in offers]
                        for key, offers in transport_by_segment.items()
                    },
                    "stay_offers": {
                        key: [offer.model_dump(mode="json") for offer in offers]
                        for key, offers in stay_by_city.items()
                    },
                },
            )
        )
        if ranked.status == "failed":
            raise ValueError(ranked.error_message or ranked.error_code or "ranking failed")

        try:
            from app.metrics import record_agent_event

            record_agent_event("llm-router", "node_started", status="running", trace_id=trace_id, task="plan_trip", intent="final_summary")
        except Exception:
            pass
        summary = self.llm_router.summarize_or_template(
            "final_summary",
            {
                "city_names": [city.name for city in resolved_cities],
                "total_planned": ranked.payload["budget_summary"]["total_planned"],
                "currency": request.budget.currency,
                "travelers_count": request.travelers_count,
            },
        )
        provider_statuses, (explanation, _) = await asyncio.gather(self.providers.health(), summary)
        try:
            from app.metrics import record_agent_event

            record_agent_event("llm-router", "node_completed", status="ok", trace_id=trace_id, task="plan_trip", intent="final_summary")
        except Exception:
            pass

        result = TripResult(
            trip_id=trip_id,
            status=PlanningStatus.degraded if any(not offers for offers in [*ranked.payload["transport_offers"].values(), *ranked.payload["stay_offers"].values()]) else PlanningStatus.completed,
            cities=resolved_cities,
            segments=segments,
            transport_offers=ranked.payload["transport_offers"],
            stay_offers=ranked.payload["stay_offers"],
            activity_offers={
                key: [offer.model_dump(mode="json") for offer in offers]
                for key, offers in activity_by_city.items()
            },
            budget_summary=ranked.payload["budget_summary"],
            provider_statuses=provider_statuses,
            warnings=[*warnings, *ranked.payload["budget_summary"].get("warnings", [])],
            explanation=explanation,
            map_points=resolved_cities,
        )
        result = result.model_copy(update={"warnings": validate_grounded_result(result)})
        return result


async def plan_trip(trip_id: UUID, request: TripCreate, trace_id: str) -> TripResult:
    return await TripPlanningRuntime().plan(trip_id, request, trace_id)


async def plan_trip_cached_fallback(trip_id: UUID, request: TripCreate, trace_id: str, reason: str) -> TripResult:
    warnings = [
        *validate_trip_request(request),
        f"Планирование превысило лимит времени. Показан degraded-план из кешированных/оценочных источников: {reason}",
    ]
    resolved_cities = []
    for city_input in request.cities:
        city = get_city(city_input.city_id)
        if city is None:
            raise ValueError(f"Unknown city_id: {city_input.city_id}")
        resolved_cities.append(city)

    segments: list[TripSegment] = []
    cursor = request.date_start
    for index in range(len(resolved_cities) - 1):
        segment = TripSegment(
            segment_id=f"seg_{index + 1}",
            from_city=resolved_cities[index],
            to_city=resolved_cities[index + 1],
            position=index + 1,
            date_window_start=cursor,
            date_window_end=min(cursor + timedelta(days=1), request.date_end),
        )
        segments.append(segment)
        stay_nights = request.stays[index].nights if index < len(request.stays) else 0
        cursor = segment.date_window_end + timedelta(days=stay_nights)

    transport_providers = [MockYandexScheduleProvider(), MockAviasalesProvider(), MockGroundEstimateProvider()]
    transport_offers: dict[str, list[TransportOffer]] = {}
    provider_statuses = []
    for provider in transport_providers:
        provider_statuses.append(await provider.health())
    for segment in segments:
        segment_offers: list[TransportOffer] = []
        for provider in transport_providers:
            segment_offers.extend(await provider.search(segment, request.preferences.transport_modes, request.preferences.max_transfers))
        transport_offers[segment.segment_id] = rank_transport(segment_offers, request.preferences)

    stay_provider = MockStayProvider()
    activity_provider = MockActivityProvider()
    provider_statuses.extend([await stay_provider.health(), await activity_provider.health()])
    stay_offers: dict[str, list[StayOffer]] = {}
    activity_offers: dict[str, list[ActivityOffer]] = {}
    seen_stay_city_ids: set[str] = set()
    for position, city in enumerate(resolved_cities[1:], start=2):
        key = _stop_key(city.city_id, seen_stay_city_ids, position)
        nights = request.stays[position - 2].nights
        check_in = segments[position - 2].date_window_end
        stay_dates = DateRange(start=check_in, end=check_in + timedelta(days=nights))
        if nights:
            stay_offers[key] = rank_stays(await stay_provider.search(city, stay_dates), request.preferences)
        activity_offers[key] = await activity_provider.search(city)

    rooms_count = max(1, ceil(request.travelers_count / 2))
    transport_total = sum((offers[0].price_amount if offers else 0) for offers in transport_offers.values()) * request.travelers_count
    stay_total = sum((offers[0].price_amount if offers else 0) for offers in stay_offers.values()) * rooms_count
    reserve = int(request.budget.amount * 0.12)
    local_transfers = 2500 * max(len(request.cities) - 1, 1) * request.travelers_count
    total = transport_total + stay_total + reserve + local_transfers
    budget = BudgetSummary(
        transport_total=transport_total,
        stay_total=stay_total,
        reserve_amount=reserve,
        estimated_local_transfer_total=local_transfers,
        total_planned=total,
        unallocated=request.budget.amount - total,
        currency=request.budget.currency,
        warnings=["Degraded-план собран без живых долгих provider/LLM calls."] + (["Плановая сумма превышает бюджет."] if total > request.budget.amount else []),
    )
    result = TripResult(
        trip_id=trip_id,
        status=PlanningStatus.degraded,
        cities=resolved_cities,
        segments=segments,
        transport_offers={key: [offer.model_dump(mode="json") for offer in offers] for key, offers in transport_offers.items()},
        stay_offers={key: [offer.model_dump(mode="json") for offer in offers] for key, offers in stay_offers.items()},
        activity_offers={key: [offer.model_dump(mode="json") for offer in offers] for key, offers in activity_offers.items()},
        budget_summary=budget,
        provider_statuses=provider_statuses,
        warnings=[*warnings, *budget.warnings],
        explanation=(
            f"Маршрут собран в degraded-режиме для городов: {', '.join(city.name for city in resolved_cities)}. "
            f"Плановая сумма: {total} {request.budget.currency}. Данные являются cached/estimated и требуют проверки у провайдера."
        ),
        map_points=resolved_cities,
    )
    return result.model_copy(update={"warnings": validate_grounded_result(result)})
