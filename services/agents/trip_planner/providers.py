from __future__ import annotations

import os
import asyncio
import json
import re
from datetime import datetime, time, timedelta, timezone
from html import unescape
from typing import Protocol
from urllib.parse import urlencode, quote_plus

import httpx

from .curated_places import CuratedActivityProvider, yandex_maps_search_url
from tripplanner_shared.schemas import (
    ActivityCategory,
    ActivityOffer,
    AvailabilityStatus,
    City,
    DateRange,
    ProviderStatus,
    StayOffer,
    TransportMode,
    TransportOffer,
    TripSegment,
)

from .hotel_links import build_ostrovok_hotel_link

YANDEX_SETTLEMENT_CODES = {
    "ru_moscow": "c213",
    "ru_saint_petersburg": "c2",
    "ru_kazan": "c43",
    "ru_sochi": "c239",
    "ru_ufa": "c172",
    "ru_yekaterinburg": "c54",
    "ru_ekaterinburg": "c54",
    "ru_nizhny_novgorod": "c47",
    "ru_novosibirsk": "c65",
    "ru_samara": "c51",
    "ru_rostov_na_donu": "c39",
}

IATA_CODES = {
    "ru_moscow": "MOW",
    "ru_saint_petersburg": "LED",
    "ru_kazan": "KZN",
    "ru_sochi": "AER",
    "ru_ufa": "UFA",
    "ru_yekaterinburg": "SVX",
    "ru_ekaterinburg": "SVX",
    "ru_nizhny_novgorod": "GOJ",
    "ru_novosibirsk": "OVB",
    "ru_samara": "KUF",
    "ru_rostov_na_donu": "ROV",
}

class TransportProvider(Protocol):
    name: str

    async def search(self, segment: TripSegment, modes: list[TransportMode], max_transfers: int) -> list[TransportOffer]:
        ...

    async def health(self) -> ProviderStatus:
        ...


class StayProvider(Protocol):
    name: str

    async def search(self, city: City, date_range: DateRange) -> list[StayOffer]:
        ...

    async def health(self) -> ProviderStatus:
        ...


class ActivityProvider(Protocol):
    name: str

    async def search(self, city: City) -> list[ActivityOffer]:
        ...

    async def health(self) -> ProviderStatus:
        ...


def _at(day_offset: int, hour: int, minute: int = 0) -> datetime:
    base = datetime.combine(datetime.now(timezone.utc).date(), time(hour, minute), tzinfo=timezone.utc)
    return base + timedelta(days=day_offset)


def _segment_at(segment: TripSegment, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(segment.date_window_start, time(hour, minute), tzinfo=timezone.utc)


def _is_yandex_station_id(value: str | None) -> bool:
    return bool(re.fullmatch(r"s\d+", str(value or "").strip()))


def _source_yandex(segment: TripSegment, from_id: str | None = None, to_id: str | None = None) -> str:
    date_text = segment.date_window_start.strftime("%Y-%m-%d")
    if _is_yandex_station_id(from_id) and _is_yandex_station_id(to_id):
        return (
            "https://rasp.yandex.ru/search/?"
            + urlencode({"fromId": str(from_id).strip(), "toId": str(to_id).strip(), "when": date_text})
        )
    return "https://rasp.yandex.ru/search/?" + urlencode(
        {"from": segment.from_city.name, "to": segment.to_city.name, "when": date_text}
    )


def _source_yandex_thread(
    segment: TripSegment,
    thread_uid: str | None,
    from_id: str | None = None,
    to_id: str | None = None,
) -> str | None:
    if not thread_uid:
        return None
    if not (_is_yandex_station_id(from_id) and _is_yandex_station_id(to_id)):
        return None
    params = {"when": segment.date_window_start.strftime("%Y-%m-%d")}
    params["from"] = str(from_id).strip()
    params["to"] = str(to_id).strip()
    return f"https://rasp.yandex.ru/thread/{quote_plus(thread_uid)}?{urlencode(params)}"


def _source_yandex_offer(
    segment: TripSegment,
    thread_uid: str | None = None,
    from_id: str | None = None,
    to_id: str | None = None,
) -> tuple[str, str]:
    thread_url = _source_yandex_thread(segment, thread_uid, from_id=from_id, to_id=to_id)
    if thread_url:
        return (
            thread_url,
            "ссылка ведет на конкретную нитку Яндекс Расписаний; цена и наличие билета не являются confirmed offer",
        )
    return (
        _source_yandex(segment, from_id=from_id, to_id=to_id),
        "ссылка ведет на точный поиск Яндекс Расписаний по маршруту и дате: provider не дал проверяемую ссылку на конкретный билет",
    )


def _source_aviasales(segment: TripSegment) -> str:
    origin = IATA_CODES.get(segment.from_city.city_id)
    destination = IATA_CODES.get(segment.to_city.city_id)
    if not origin or not destination:
        return (
            "https://www.aviasales.ru/search/"
            f"{quote_plus(segment.from_city.name)}-{quote_plus(segment.to_city.name)}?"
            f"depart_date={segment.date_window_start.isoformat()}"
        )
    date_part = segment.date_window_start.strftime("%d%m")
    return f"https://www.aviasales.ru/search/{origin}{date_part}{destination}1"


def _source_yandex_maps_route(segment: TripSegment, mode: TransportMode) -> str:
    rtt = "taxi" if mode == TransportMode.taxi else "auto"
    return (
        "https://yandex.ru/maps/?"
        + urlencode(
            {
                "rtext": f"{segment.from_city.lat:.6f},{segment.from_city.lon:.6f}~{segment.to_city.lat:.6f},{segment.to_city.lon:.6f}",
                "rtt": rtt,
            }
        )
    )


def _source_hotels(city: City, date_range: DateRange) -> str:
    return _source_ostrovok(city, date_range)


def _source_ostrovok(city: City, date_range: DateRange, hotel_name: str | None = None) -> str:
    return build_ostrovok_hotel_link(city, date_range, hotel_name).url


def _source_yandex_maps_place(city: City, name: str, lat: float | None = None, lon: float | None = None) -> str:
    return yandex_maps_search_url(city, name, lat, lon)


def _overpass_lat_lon(item: dict, city: City) -> tuple[float, float]:
    center = item.get("center") or {}
    return (
        _safe_float(item.get("lat") or center.get("lat"), city.lat),
        _safe_float(item.get("lon") or center.get("lon"), city.lon),
    )


def _overpass_name(item: dict, fallback_city: str) -> str:
    tags = item.get("tags") or {}
    candidate = tags.get("name:ru") or tags.get("name") or tags.get("brand") or tags.get("operator")
    candidate = str(candidate or "").strip()
    return candidate if candidate else f"Место в городе {fallback_city}"


def _place_name(item: dict, fallback_city: str) -> str:
    namedetails = item.get("namedetails") or {}
    address = item.get("address") or {}
    candidate = (
        namedetails.get("name:ru")
        or namedetails.get("name")
        or address.get("tourism")
        or address.get("amenity")
        or str(item.get("display_name") or "").split(",")[0]
    )
    candidate = str(candidate or "").strip()
    return candidate if candidate else f"Место в городе {fallback_city}"


def _safe_float(value: object, fallback: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return fallback


def _osm_rating(index: int) -> float:
    return round(max(7.1, 8.9 - index * 0.13), 1)


async def _nominatim_search(query: str, limit: int = 10) -> list[dict]:
    async with httpx.AsyncClient(timeout=12, headers={"User-Agent": "TripPlannerAI/0.1 contact=local"}) as client:
        response = await client.get(
            "https://nominatim.openstreetmap.org/search",
            params={
                "q": query,
                "format": "jsonv2",
                "limit": limit,
                "accept-language": "ru",
                "addressdetails": 1,
                "namedetails": 1,
            },
        )
    response.raise_for_status()
    return response.json()


async def _overpass_search(query: str) -> list[dict]:
    async with httpx.AsyncClient(timeout=25, headers={"User-Agent": "TripPlannerAI/0.1 contact=local"}) as client:
        response = await client.post("https://overpass-api.de/api/interpreter", data={"data": query})
    response.raise_for_status()
    data = response.json()
    return data.get("elements", [])


def _estimate_price(mode: TransportMode, duration_minutes: int) -> int:
    hourly = {
        TransportMode.train: 520,
        TransportMode.suburban: 260,
        TransportMode.bus: 330,
        TransportMode.avia: 1900,
    }.get(mode, 400)
    return max(350, int((duration_minutes / 60) * hourly))


def _parse_iso_datetime(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _transport_mode(value: str | None) -> TransportMode | None:
    return {
        "train": TransportMode.train,
        "suburban": TransportMode.suburban,
        "bus": TransportMode.bus,
        "plane": TransportMode.avia,
    }.get(value or "")


def _price_from_yandex_tariffs(item: dict, mode: TransportMode) -> int | None:
    tariffs = item.get("tariffs") or {}
    classes = tariffs.get("classes") or {}
    mode_keys = [mode.value]
    if mode == TransportMode.train:
        mode_keys.extend(["platzkarte", "compartment", "sitting", "common", "train"])
    for key in [*mode_keys, *classes.keys()]:
        payload = classes.get(key) or {}
        price = (payload.get("price") or payload.get("nationalPrice") or {}).get("value")
        if price:
            return int(float(price))
    return None


def _extract_yandex_page_segments(html: str, segment: TripSegment, mode: TransportMode) -> list[TransportOffer]:
    text = unescape(html)
    decoder = json.JSONDecoder()
    pattern = r'\{"id":"(?:bus|train|suburban|plane)--'
    offers: list[TransportOffer] = []
    seen: set[str] = set()
    for match in re.finditer(pattern, text):
        try:
            item, _ = decoder.raw_decode(text[match.start():])
        except json.JSONDecodeError:
            continue
        parsed_mode = _transport_mode(((item.get("thread") or {}).get("transport_type")) or ((item.get("transport") or {}).get("code"))) or mode
        if parsed_mode != mode:
            continue
        price = _price_from_yandex_tariffs(item, parsed_mode)
        if price is None:
            continue
        departure = _parse_iso_datetime(item.get("departureLocalDt") or item.get("departure"))
        arrival = _parse_iso_datetime(item.get("arrivalLocalDt") or item.get("arrival"))
        duration = int((item.get("duration") or max((arrival - departure).total_seconds(), 60)) // 60)
        if duration <= 0:
            duration = 1
        station_from = item.get("stationFrom") or {}
        station_to = item.get("stationTo") or {}
        transport = item.get("transport") or {}
        model_title = ((transport.get("model") or {}).get("title") or "").strip()
        thread = item.get("thread") or {}
        title = (thread.get("title") or item.get("title") or f"{segment.from_city.name} -> {segment.to_city.name}").replace("\xa0", " ")
        if model_title:
            title = f"{title} · {model_title}"
        dedupe = f"{parsed_mode.value}:{departure.isoformat()}:{arrival.isoformat()}:{price}:{title}"
        if dedupe in seen:
            continue
        seen.add(dedupe)
        source_url, source_reason = _source_yandex_offer(
            segment,
            thread_uid=str(thread.get("uid") or thread.get("id") or item.get("thread_uid") or "") or None,
            from_id=str(station_from.get("id") or station_from.get("code") or "") or None,
            to_id=str(station_to.get("id") or station_to.get("code") or "") or None,
        )
        offers.append(
            TransportOffer(
                segment_id=segment.segment_id,
                provider="yandex_rasp_page",
                mode=parsed_mode,
                title=title,
                price_amount=price,
                departure_at=departure,
                arrival_at=arrival,
                duration_minutes=duration,
                transfers=1 if item.get("has_transfers") else 0,
                source_url=source_url,
                availability_status=AvailabilityStatus.cached,
                confidence=0.9,
                reasons=[
                    "цена, время и длительность распарсены со страницы поиска Яндекс Расписаний; это не confirmed offer",
                    source_reason,
                ],
            )
        )
    return offers[:12]


class YandexScheduleProvider:
    name = "yandex_rasp_live"

    def __init__(self) -> None:
        self.api_key = os.getenv("YANDEX_RASP_API_KEY", "")
        self.base_url = "https://api.rasp.yandex-net.ru/v3.0"

    async def search(self, segment: TripSegment, modes: list[TransportMode], max_transfers: int) -> list[TransportOffer]:
        if not self.api_key:
            return []
        from_code = YANDEX_SETTLEMENT_CODES.get(segment.from_city.city_id)
        to_code = YANDEX_SETTLEMENT_CODES.get(segment.to_city.city_id)
        if not from_code or not to_code:
            return []
        allowed = [mode for mode in [TransportMode.avia, TransportMode.train, TransportMode.suburban, TransportMode.bus] if mode in modes]
        if not allowed:
            return []

        offers: list[TransportOffer] = []
        async with httpx.AsyncClient(timeout=12) as client:
            for mode in allowed:
                if os.getenv("YANDEX_RASP_ENABLE_PAGE_PARSE", "0") == "1":
                    page_url = _source_yandex(segment, from_id=from_code, to_id=to_code)
                    try:
                        page_response = await client.get(page_url, headers={"User-Agent": "Mozilla/5.0"})
                        if page_response.status_code == 200:
                            page_offers = _extract_yandex_page_segments(page_response.text, segment, mode)
                            if page_offers:
                                offers.extend(page_offers)
                                continue
                    except Exception as exc:
                        try:
                            from app.metrics import increment_agent_retry, record_agent_event

                            increment_agent_retry(f"provider:{self.name}", "page_parse_failed")
                            record_agent_event(f"provider:{self.name}", "page_parse_failed", status="degraded", error=str(exc), mode=mode.value)
                        except Exception:
                            pass
                response = await client.get(
                    f"{self.base_url}/search/",
                    params={
                        "apikey": self.api_key,
                        "format": "json",
                        "lang": "ru_RU",
                        "from": from_code,
                        "to": to_code,
                        "date": segment.date_window_start.isoformat(),
                        "transport_types": "plane" if mode == TransportMode.avia else mode.value,
                        "system": "yandex",
                        "show_systems": "yandex",
                        "transfers": "true" if max_transfers > 0 else "false",
                        "limit": 8,
                    },
                )
                response.raise_for_status()
                data = response.json()
                try:
                    from app.metrics import record_agent_event

                    record_agent_event(
                        f"provider:{self.name}",
                        "search_response",
                        status="ok",
                        mode=mode.value,
                        from_city=segment.from_city.city_id,
                        to_city=segment.to_city.city_id,
                        segment_count=len(data.get("segments", [])),
                    )
                except Exception:
                    pass
                for item in data.get("segments", []):
                    thread = item.get("thread") or {}
                    parsed_mode = _transport_mode(thread.get("transport_type")) or mode
                    if parsed_mode not in modes:
                        continue
                    departure_point = item.get("from") or item.get("departure_from") or {}
                    arrival_point = item.get("to") or item.get("arrival_to") or {}
                    departure = _parse_iso_datetime(item.get("departure"))
                    arrival = _parse_iso_datetime(item.get("arrival"))
                    duration = int((item.get("duration") or max((arrival - departure).total_seconds(), 60)) // 60)
                    if duration <= 0:
                        duration = 1
                    has_transfers = bool(item.get("has_transfers"))
                    source_url, source_reason = _source_yandex_offer(
                        segment,
                        thread_uid=str(thread.get("uid") or thread.get("id") or "") or None,
                        from_id=departure_point.get("code") or departure_point.get("station_code"),
                        to_id=arrival_point.get("code") or arrival_point.get("station_code"),
                    )
                    offers.append(
                        TransportOffer(
                            segment_id=segment.segment_id,
                            provider=self.name,
                            mode=parsed_mode,
                            title=thread.get("title") or f"{segment.from_city.name} -> {segment.to_city.name}",
                            price_amount=_estimate_price(parsed_mode, duration),
                            departure_at=departure,
                            arrival_at=arrival,
                            duration_minutes=duration,
                            transfers=1 if has_transfers else 0,
                            source_url=source_url,
                            availability_status=AvailabilityStatus.cached,
                            confidence=0.84,
                            reasons=[
                                "live расписание Яндекс Расписаний",
                                "API подтверждает расписание, но не наличие билета",
                                "цена оценочная: Яндекс Расписания API не вернул стоимость",
                                source_reason,
                            ],
                        )
                    )
        return offers[:12]

    async def health(self) -> ProviderStatus:
        if not self.api_key:
            return ProviderStatus(provider=self.name, ok=False, status="unavailable", message="YANDEX_RASP_API_KEY is not configured")
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                response = await client.get(f"{self.base_url}/copyright/", params={"apikey": self.api_key, "format": "json"})
            return ProviderStatus(provider=self.name, ok=response.status_code < 500, status="ok" if response.status_code < 500 else "degraded", latency_ms=120)
        except Exception as exc:
            return ProviderStatus(provider=self.name, ok=False, status="unavailable", message=str(exc), latency_ms=0)


class MockYandexScheduleProvider:
    name = "yandex_rasp_sandbox"

    async def search(self, segment: TripSegment, modes: list[TransportMode], max_transfers: int) -> list[TransportOffer]:
        allowed = {TransportMode.train, TransportMode.suburban, TransportMode.bus}
        offers: list[TransportOffer] = []
        schedule_templates = [
            (TransportMode.train, 245, 1800, 7, 15, 0, 0.76),
            (TransportMode.train, 310, 2350, 12, 35, 0, 0.74),
            (TransportMode.bus, 360, 1750, 8, 20, 1, 0.7),
            (TransportMode.bus, 420, 2150, 16, 10, 0, 0.69),
            (TransportMode.suburban, 470, 1450, 6, 45, 2, 0.62),
        ]
        for index, (mode, duration_base, price_base, hour, minute, transfers_base, confidence) in enumerate(schedule_templates):
            if mode not in modes or mode not in allowed or transfers_base > max_transfers:
                continue
            duration = duration_base + segment.position * 20
            price = price_base + segment.position * 420
            departure = _segment_at(segment, hour, minute)
            offers.append(
                TransportOffer(
                    segment_id=segment.segment_id,
                    provider=self.name,
                    mode=mode,
                    title=f"{segment.from_city.name} -> {segment.to_city.name}: {mode.value} #{index + 1}",
                    price_amount=price,
                    departure_at=departure,
                    arrival_at=departure + timedelta(minutes=duration),
                    duration_minutes=duration,
                    transfers=transfers_base,
                    source_url=_source_yandex(segment),
                    availability_status=AvailabilityStatus.estimated,
                    confidence=confidence,
                    reasons=[
                        "sandbox расписание: цена и время оценочные, это не confirmed offer",
                        "ссылка ведет на точный поиск Яндекс Расписаний по маршруту и дате, не на конкретный билет",
                    ],
                )
            )
        return offers

    async def health(self) -> ProviderStatus:
        return ProviderStatus(provider=self.name, ok=True, status="ok", latency_ms=30)


class MockAviasalesProvider:
    name = "aviasales_sandbox"

    async def search(self, segment: TripSegment, modes: list[TransportMode], max_transfers: int) -> list[TransportOffer]:
        if TransportMode.avia not in modes:
            return []
        offers: list[TransportOffer] = []
        for index, (duration, price_delta, hour, transfers) in enumerate(
            [
                (110, 0, 9, 0),
                (135, 900, 13, 0),
                (175, 1800, 17, 1),
                (155, 1400, 21, 0),
                (230, 2600, 6, 1),
            ]
        ):
            if transfers > max_transfers:
                continue
            price = 5200 + price_delta + segment.position * 600
            departure = _segment_at(segment, hour, 40)
            offers.append(
                TransportOffer(
                    segment_id=segment.segment_id,
                    provider=self.name,
                    mode=TransportMode.avia,
                    title=f"Авиа поиск {segment.from_city.name} -> {segment.to_city.name} #{index + 1}",
                    price_amount=price,
                    departure_at=departure,
                    arrival_at=departure + timedelta(minutes=duration),
                    duration_minutes=duration,
                    transfers=transfers,
                    source_url=_source_aviasales(segment),
                    availability_status=AvailabilityStatus.estimated,
                    confidence=0.68,
                    reasons=[
                        "sandbox оценка тарифа: это не подтвержденный билет Aviasales",
                        "ссылка ведет на поиск Aviasales по маршруту и дате, не на конкретный билет",
                    ],
                )
            )
        return offers

    async def health(self) -> ProviderStatus:
        return ProviderStatus(provider=self.name, ok=True, status="ok", latency_ms=42)


class MockGroundEstimateProvider:
    name = "ground_estimate"

    async def search(self, segment: TripSegment, modes: list[TransportMode], max_transfers: int) -> list[TransportOffer]:
        offers: list[TransportOffer] = []
        for mode, price, duration in [
            (TransportMode.car, 4300, 420),
            (TransportMode.taxi, 18500, 380),
        ]:
            if mode not in modes:
                continue
            departure = _segment_at(segment, 8 if mode == TransportMode.car else 10, 0)
            offers.append(
                TransportOffer(
                    segment_id=segment.segment_id,
                    provider=self.name,
                    mode=mode,
                    title=f"{'Авто' if mode == TransportMode.car else 'Такси'}: ориентировочная оценка",
                    price_amount=price + segment.position * 900,
                    departure_at=departure,
                    arrival_at=departure + timedelta(minutes=duration + segment.position * 25),
                    duration_minutes=duration + segment.position * 25,
                    transfers=0,
                    source_url=_source_yandex_maps_route(segment, mode),
                    availability_status=AvailabilityStatus.estimated,
                    confidence=0.48,
                    reasons=[
                        "ориентировочная стоимость и время по координатам городов",
                        "ссылка ведет на маршрут в Яндекс Картах, не на подтвержденную бронь",
                    ],
                )
            )
        return offers

    async def health(self) -> ProviderStatus:
        return ProviderStatus(provider=self.name, ok=True, status="ok", latency_ms=12)


class OpenStreetMapStayProvider:
    name = "ostrovok_search_osm_seed"

    async def search(self, city: City, date_range: DateRange) -> list[StayOffer]:
        nights = max((date_range.end - date_range.start).days, 1)
        overpass_query = f"""[out:json][timeout:15];
(
  node(around:9000,{city.lat},{city.lon})["tourism"~"hotel|hostel|guest_house|apartment",i];
  way(around:9000,{city.lat},{city.lon})["tourism"~"hotel|hostel|guest_house|apartment",i];
  relation(around:9000,{city.lat},{city.lon})["tourism"~"hotel|hostel|guest_house|apartment",i];
);
out center tags 20;"""
        queries = [
            f"отель {city.name} {city.country}",
            f"гостиница {city.name} {city.country}",
            f"hostel {city.name} {city.country}",
            f"hotel {city.name} {city.country}",
        ]
        offers: list[StayOffer] = []
        seen_names: set[str] = set()
        try:
            for item in await _overpass_search(overpass_query):
                place_name = _overpass_name(item, city.name)
                if place_name.lower() in seen_names:
                    continue
                seen_names.add(place_name.lower())
                index = len(offers) + 1
                price_per_night = 2600 + min(index, 10) * 480
                lat, lon = _overpass_lat_lon(item, city)
                ostrovok_link = build_ostrovok_hotel_link(city, date_range, place_name)
                offers.append(
                    StayOffer(
                        city_id=city.city_id,
                        provider=self.name,
                        name=place_name,
                        price_amount=price_per_night * nights,
                        rating=_osm_rating(index),
                        lat=lat,
                        lon=lon,
                        source_url=ostrovok_link.url,
                        availability_status=AvailabilityStatus.estimated,
                        confidence=0.72,
                        reasons=[
                            "название найдено через OpenStreetMap/Overpass по гостиничным тегам",
                            ostrovok_link.reason,
                            "цена оценочная: это не confirmed hotel offer и нужна проверка на Ostrovok",
                        ],
                    )
                )
                if len(offers) >= 10:
                    return offers
        except Exception:
            pass
        responses = await asyncio.gather(*[_nominatim_search(query, limit=6) for query in queries], return_exceptions=True)
        for response in responses:
            if isinstance(response, Exception):
                continue
            items = response
            for item in items:
                place_name = _place_name(item, city.name)
                if place_name.lower() in seen_names:
                    continue
                seen_names.add(place_name.lower())
                index = len(offers) + 1
                price_per_night = 2600 + min(index, 10) * 480
                ostrovok_link = build_ostrovok_hotel_link(city, date_range, place_name)
                offers.append(
                    StayOffer(
                        city_id=city.city_id,
                        provider=self.name,
                        name=place_name,
                        price_amount=price_per_night * nights,
                        rating=_osm_rating(index),
                        lat=_safe_float(item.get("lat"), city.lat),
                        lon=_safe_float(item.get("lon"), city.lon),
                        source_url=ostrovok_link.url,
                        availability_status=AvailabilityStatus.estimated,
                        confidence=0.66,
                        reasons=[
                            "название найдено через OpenStreetMap/Nominatim",
                            ostrovok_link.reason,
                            "цена оценочная: это не confirmed hotel offer и нужна проверка на Ostrovok",
                        ],
                    )
                )
                if len(offers) >= 10:
                    return offers
        return offers[:10]

    async def health(self) -> ProviderStatus:
        try:
            async with httpx.AsyncClient(timeout=5, headers={"User-Agent": "TripPlannerAI/0.1 contact=local"}) as client:
                response = await client.get("https://nominatim.openstreetmap.org/status.php", params={"format": "json"})
            return ProviderStatus(provider=self.name, ok=response.status_code < 500, status="ok" if response.status_code < 500 else "degraded", latency_ms=120)
        except Exception as exc:
            return ProviderStatus(provider=self.name, ok=False, status="unavailable", message=str(exc), latency_ms=0)


MOCK_STAY_NAMES_BY_CITY = {
    "ru_moscow": (
        "Гостиница Radisson Blu Белорусская, Москва",
        "Москва: вариант проживания #2",
        "Москва: вариант проживания #3",
    ),
    "ru_kazan": (
        "Шаляпин Палас Отель",
        "Гостиница Мираж",
        "Отель Korston Royal",
        "Отель Korston Tower",
        "Hotel Art",
    ),
    "ru_yekaterinburg": (
        "Жилое помещение Art на Красноармейской улице",
        "Екатеринбург: вариант проживания #2",
        "Екатеринбург: вариант проживания #3",
    ),
    "ru_ekaterinburg": (
        "Жилое помещение Art на Красноармейской улице",
        "Екатеринбург: вариант проживания #2",
        "Екатеринбург: вариант проживания #3",
    ),
}


def _mock_stay_name(city: City, index: int) -> str:
    names = MOCK_STAY_NAMES_BY_CITY.get(city.city_id, ())
    if index <= len(names):
        return names[index - 1]
    return f"{city.name}: вариант проживания #{index}"


class MockStayProvider:
    name = "hotels_sandbox"

    async def search(self, city: City, date_range: DateRange) -> list[StayOffer]:
        nights = max((date_range.end - date_range.start).days, 1)
        offers: list[StayOffer] = []
        for index in range(1, 12):
            price_per_night = 2800 + index * 650
            name = _mock_stay_name(city, index)
            ostrovok_link = build_ostrovok_hotel_link(city, date_range, name)
            offers.append(
                StayOffer(
                    city_id=city.city_id,
                    provider=self.name,
                    name=name,
                    price_amount=price_per_night * nights,
                    rating=round(7.0 + min(index, 3) * 0.4, 1),
                    lat=city.lat + index * 0.006,
                    lon=city.lon - index * 0.006,
                    source_url=ostrovok_link.url,
                    availability_status=AvailabilityStatus.estimated,
                    confidence=0.55 if index > 5 else 0.7,
                    reasons=[
                        "sandbox provider: цена не подтверждена партнерским API",
                        ostrovok_link.reason,
                    ],
                )
            )
        return offers

    async def health(self) -> ProviderStatus:
        return ProviderStatus(provider=self.name, ok=True, status="ok", latency_ms=25)


class MockActivityProvider:
    name = "places_sandbox"

    async def search(self, city: City) -> list[ActivityOffer]:
        attractions = [
            ("Исторический центр", "Прогулка по ключевым улицам и площадям", 0, 8.8),
            ("Главный музей города", "Культурная точка для первого знакомства", 700, 8.5),
            ("Смотровая площадка", "Видовой маршрут и фотографии", 450, 8.2),
            ("Городской парк", "Спокойная прогулка между переездами", 0, 8.0),
            ("Локальная экскурсия", "Короткий маршрут с гидом", 1800, 8.6),
        ]
        food = [
            ("Кафе с завтраками", "Средний чек на человека", 650, 8.1),
            ("Ресторан локальной кухни", "Ужин с региональными блюдами", 1600, 8.7),
            ("Кофейня в центре", "Кофе и десерт по пути", 450, 8.0),
            ("Семейное кафе", "Удобно для группы путешественников", 950, 8.3),
            ("Гастробар", "Вечерний формат", 1900, 8.4),
        ]
        offers: list[ActivityOffer] = []
        for index, (name, description, price, rating) in enumerate(attractions, start=1):
            offers.append(
                ActivityOffer(
                    city_id=city.city_id,
                    provider=self.name,
                    category=ActivityCategory.attraction,
                    name=f"{city.name}: {name}",
                    description=description,
                    price_amount=price,
                    rating=rating,
                    lat=city.lat + index * 0.004,
                    lon=city.lon + index * 0.004,
                    source_url=_source_yandex_maps_place(city, name, city.lat + index * 0.004, city.lon + index * 0.004),
                    reasons=[
                        "подборка для прототипа: цена и расписание оценочные",
                        "ссылка ведет на поиск Яндекс Карт по названию и координатам",
                    ],
                )
            )
        for index, (name, description, price, rating) in enumerate(food, start=1):
            offers.append(
                ActivityOffer(
                    city_id=city.city_id,
                    provider=self.name,
                    category=ActivityCategory.food,
                    name=f"{city.name}: {name}",
                    description=description,
                    price_amount=price,
                    rating=rating,
                    lat=city.lat - index * 0.004,
                    lon=city.lon - index * 0.004,
                    source_url=_source_yandex_maps_place(city, name, city.lat - index * 0.004, city.lon - index * 0.004),
                    reasons=[
                        "средний чек оценочный и не является бронью",
                        "ссылка ведет на поиск Яндекс Карт по названию и координатам",
                    ],
                )
            )
        return offers

    async def health(self) -> ProviderStatus:
        return ProviderStatus(provider=self.name, ok=True, status="ok", latency_ms=18)


class OpenStreetMapActivityProvider:
    name = "osm_overpass_places"

    async def search(self, city: City) -> list[ActivityOffer]:
        overpass_query = f"""[out:json][timeout:15];
(
  node(around:9000,{city.lat},{city.lon})["tourism"~"museum|attraction|gallery|viewpoint",i];
  way(around:9000,{city.lat},{city.lon})["tourism"~"museum|attraction|gallery|viewpoint",i];
  relation(around:9000,{city.lat},{city.lon})["tourism"~"museum|attraction|gallery|viewpoint",i];
  node(around:9000,{city.lat},{city.lon})["amenity"~"restaurant|cafe",i];
  way(around:9000,{city.lat},{city.lon})["amenity"~"restaurant|cafe",i];
  relation(around:9000,{city.lat},{city.lon})["amenity"~"restaurant|cafe",i];
);
out center tags 35;"""
        category_queries = [
            (
                ActivityCategory.attraction,
                [
                    f"музей {city.name} {city.country}",
                    f"театр {city.name} {city.country}",
                    f"парк {city.name} {city.country}",
                    f"attraction {city.name} {city.country}",
                ],
                700,
                "достопримечательность найдена через OpenStreetMap/Nominatim",
            ),
            (
                ActivityCategory.food,
                [
                    f"ресторан {city.name} {city.country}",
                    f"кафе {city.name} {city.country}",
                    f"restaurant cafe {city.name} {city.country}",
                ],
                1200,
                "место питания найдено через OpenStreetMap/Nominatim",
            ),
        ]
        offers: list[ActivityOffer] = []
        seen_names: set[str] = set()
        try:
            category_counts = {ActivityCategory.attraction: 0, ActivityCategory.food: 0}
            for item in await _overpass_search(overpass_query):
                tags = item.get("tags") or {}
                category = ActivityCategory.food if tags.get("amenity") in {"restaurant", "cafe"} else ActivityCategory.attraction
                if category_counts[category] >= 10:
                    continue
                place_name = _overpass_name(item, city.name)
                dedupe_key = f"{category.value}:{place_name.lower()}"
                if dedupe_key in seen_names:
                    continue
                seen_names.add(dedupe_key)
                category_counts[category] += 1
                index = category_counts[category]
                price = 0 if category == ActivityCategory.attraction and index <= 3 else (700 if category == ActivityCategory.attraction else 1200) + index * 120
                description = (
                    "Можно добавить в финальный план; расписание и билеты нужно проверить по ссылке."
                    if category == ActivityCategory.attraction
                    else "Можно добавить в финальный бюджет; средний чек оценочный."
                )
                lat, lon = _overpass_lat_lon(item, city)
                offers.append(
                    ActivityOffer(
                        city_id=city.city_id,
                        provider=self.name,
                        category=category,
                        name=place_name,
                        description=description,
                        price_amount=price,
                        rating=_osm_rating(index),
                        lat=lat,
                        lon=lon,
                        source_url=_source_yandex_maps_place(city, place_name, lat, lon),
                        availability_status=AvailabilityStatus.estimated,
                        confidence=0.74,
                        reasons=[
                            "место найдено через OpenStreetMap/Overpass по POI-тегам",
                            "ссылка ведет на поиск Яндекс Карт по названию и координатам места",
                            "данные estimated: проверьте часы работы, бронь и актуальность цены",
                        ],
                    )
                )
            if offers:
                return offers[:20]
        except Exception:
            pass
        for category, queries, base_price, reason in category_queries:
            category_count = 0
            responses = await asyncio.gather(*[_nominatim_search(query, limit=6) for query in queries], return_exceptions=True)
            for response in responses:
                if isinstance(response, Exception):
                    continue
                items = response
                for item in items:
                    place_name = _place_name(item, city.name)
                    dedupe_key = f"{category.value}:{place_name.lower()}"
                    if dedupe_key in seen_names:
                        continue
                    seen_names.add(dedupe_key)
                    category_count += 1
                    price = 0 if category == ActivityCategory.attraction and category_count <= 3 else base_price + category_count * 120
                    description = (
                        "Можно добавить в финальный план; расписание и билеты нужно проверить по ссылке."
                        if category == ActivityCategory.attraction
                        else "Можно добавить в финальный бюджет; средний чек оценочный."
                    )
                    offers.append(
                        ActivityOffer(
                            city_id=city.city_id,
                            provider=self.name,
                            category=category,
                            name=place_name,
                            description=description,
                            price_amount=price,
                            rating=_osm_rating(category_count),
                            lat=_safe_float(item.get("lat"), city.lat),
                            lon=_safe_float(item.get("lon"), city.lon),
                            source_url=_source_yandex_maps_place(
                                city,
                                place_name,
                                _safe_float(item.get("lat"), city.lat),
                                _safe_float(item.get("lon"), city.lon),
                            ),
                            availability_status=AvailabilityStatus.estimated,
                            confidence=0.68,
                            reasons=[
                                reason,
                                "ссылка ведет на поиск Яндекс Карт по названию и координатам места",
                                "данные estimated: проверьте часы работы, бронь и актуальность цены",
                            ],
                        )
                    )
                    if category_count >= 10:
                        break
                if category_count >= 10:
                    break
        return offers[:20]

    async def health(self) -> ProviderStatus:
        try:
            async with httpx.AsyncClient(timeout=5, headers={"User-Agent": "TripPlannerAI/0.1 contact=local"}) as client:
                response = await client.get("https://nominatim.openstreetmap.org/status.php", params={"format": "json"})
            return ProviderStatus(provider=self.name, ok=response.status_code < 500, status="ok" if response.status_code < 500 else "degraded", latency_ms=120)
        except Exception as exc:
            return ProviderStatus(provider=self.name, ok=False, status="unavailable", message=str(exc), latency_ms=0)


class ProviderGateway:
    def __init__(self) -> None:
        yandex_live = YandexScheduleProvider()
        self.transport_providers: list[TransportProvider] = [
            yandex_live,
            MockYandexScheduleProvider(),
            MockAviasalesProvider(),
            MockGroundEstimateProvider(),
        ]
        self.stay_providers: list[StayProvider] = [OpenStreetMapStayProvider(), MockStayProvider()]
        self.activity_providers: list[ActivityProvider] = [
            CuratedActivityProvider(),
            OpenStreetMapActivityProvider(),
            MockActivityProvider(),
        ]
        if os.getenv("PROVIDER_MODE", "live") == "demo":
            self.transport_providers = [MockYandexScheduleProvider(), MockAviasalesProvider(), MockGroundEstimateProvider()]
            self.stay_providers = [MockStayProvider()]
            self.activity_providers = [CuratedActivityProvider(), MockActivityProvider()]

    async def search_transport(self, segment: TripSegment, modes: list[TransportMode], max_transfers: int) -> list[TransportOffer]:
        offers: list[TransportOffer] = []
        for provider in self.transport_providers:
            try:
                found = await provider.search(segment, modes, max_transfers)
                offers.extend(found)
                if provider.name == "yandex_rasp_live" and found:
                    modes_found = {offer.mode for offer in found}
                    modes = [mode for mode in modes if mode not in modes_found]
            except Exception as exc:
                try:
                    from app.metrics import increment_agent_retry, record_agent_event

                    increment_agent_retry(f"provider:{provider.name}", "provider_error")
                    record_agent_event(f"provider:{provider.name}", "provider_error", status="failed", error=str(exc))
                except Exception:
                    pass
                continue
        return offers

    async def search_stays(self, city: City, date_range: DateRange) -> list[StayOffer]:
        offers: list[StayOffer] = []
        for provider in self.stay_providers:
            try:
                found = await provider.search(city, date_range)
                offers.extend(found)
                if found:
                    break
            except Exception as exc:
                try:
                    from app.metrics import increment_agent_retry, record_agent_event

                    increment_agent_retry(f"provider:{provider.name}", "provider_error")
                    record_agent_event(f"provider:{provider.name}", "provider_error", status="failed", error=str(exc))
                except Exception:
                    pass
                continue
        return offers[:10]

    async def search_activities(self, city: City) -> list[ActivityOffer]:
        offers: list[ActivityOffer] = []
        seen: set[str] = set()
        for provider in self.activity_providers:
            try:
                found = await provider.search(city)
                for offer in found:
                    dedupe_key = f"{offer.category.value}:{offer.name.strip().lower()}"
                    if dedupe_key in seen:
                        continue
                    seen.add(dedupe_key)
                    offers.append(offer)
                if len(offers) >= 20:
                    break
            except Exception as exc:
                try:
                    from app.metrics import increment_agent_retry, record_agent_event

                    increment_agent_retry(f"provider:{provider.name}", "provider_error")
                    record_agent_event(f"provider:{provider.name}", "provider_error", status="failed", error=str(exc))
                except Exception:
                    pass
                continue
        return offers[:20]

    async def health(self) -> list[ProviderStatus]:
        statuses: list[ProviderStatus] = []
        for provider in [*self.transport_providers, *self.stay_providers, *self.activity_providers]:
            try:
                statuses.append(await provider.health())
            except Exception as exc:
                statuses.append(ProviderStatus(provider=provider.name, ok=False, status="unavailable", message=str(exc)))
        return statuses
