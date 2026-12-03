from __future__ import annotations

import asyncio
from datetime import date
from urllib.parse import parse_qs, urlparse

from trip_planner.providers import (
    MockAviasalesProvider,
    MockYandexScheduleProvider,
    _source_yandex,
    _source_yandex_offer,
    _source_yandex_thread,
)
from tripplanner_shared.schemas import AvailabilityStatus, City, TransportMode, TripSegment


def _city(city_id: str, name: str, lat: float, lon: float) -> City:
    return City(city_id=city_id, name=name, region="test", lat=lat, lon=lon)


def _segment() -> TripSegment:
    return TripSegment(
        segment_id="s1",
        from_city=_city("ru_moscow", "Москва", 55.7558, 37.6173),
        to_city=_city("ru_kazan", "Казань", 55.7961, 49.1064),
        position=0,
        date_window_start=date(2026, 6, 8),
        date_window_end=date(2026, 6, 8),
    )


def test_yandex_search_fallback_does_not_use_settlement_codes_as_station_ids() -> None:
    url = _source_yandex(_segment(), from_id="c213", to_id="c43")

    parsed = urlparse(url)
    params = parse_qs(parsed.query)
    assert parsed.netloc == "rasp.yandex.ru"
    assert parsed.path == "/search/"
    assert "fromId" not in params
    assert "toId" not in params
    assert params["from"] == ["Москва"]
    assert params["to"] == ["Казань"]
    assert params["when"] == ["2026-06-08"]


def test_yandex_thread_url_requires_thread_id_and_station_ids() -> None:
    segment = _segment()

    assert _source_yandex_thread(segment, None, from_id="s2000006", to_id="s2060615") is None
    assert _source_yandex_thread(segment, "SU-123", from_id="c213", to_id="c43") is None

    url = _source_yandex_thread(segment, "SU-123", from_id="s2000006", to_id="s2060615")
    assert url is not None
    parsed = urlparse(url)
    params = parse_qs(parsed.query)
    assert parsed.path == "/thread/SU-123"
    assert params["from"] == ["s2000006"]
    assert params["to"] == ["s2060615"]


def test_yandex_offer_with_settlement_codes_falls_back_to_honest_search() -> None:
    url, reason = _source_yandex_offer(_segment(), thread_uid="SU-123", from_id="c213", to_id="c43")

    parsed = urlparse(url)
    params = parse_qs(parsed.query)
    assert parsed.path == "/search/"
    assert "fromId" not in params
    assert "toId" not in params
    assert "проверяемую ссылку на конкретный билет" in reason


def test_mock_yandex_schedule_returns_estimated_search_cards() -> None:
    offers = asyncio.run(MockYandexScheduleProvider().search(_segment(), [TransportMode.train, TransportMode.bus], max_transfers=1))

    assert offers
    assert all(offer.availability_status == AvailabilityStatus.estimated for offer in offers)
    assert all("fromId" not in parse_qs(urlparse(offer.source_url).query) for offer in offers)
    assert all(any("оценочные" in reason for reason in offer.reasons) for offer in offers)
    assert all(any("не на конкретный билет" in reason for reason in offer.reasons) for offer in offers)


def test_mock_aviasales_returns_estimated_search_cards() -> None:
    offers = asyncio.run(MockAviasalesProvider().search(_segment(), [TransportMode.avia], max_transfers=1))

    assert offers
    assert all(offer.availability_status == AvailabilityStatus.estimated for offer in offers)
    assert all(offer.source_url.startswith("https://www.aviasales.ru/search/") for offer in offers)
    assert all("поиск" in offer.title.lower() for offer in offers)
    assert all(any("не на конкретный билет" in reason for reason in offer.reasons) for offer in offers)
