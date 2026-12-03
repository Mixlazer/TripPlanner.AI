from __future__ import annotations

import asyncio
from datetime import date
from urllib.parse import parse_qs, urlparse

from trip_planner.providers import (
    MockAviasalesProvider,
    _source_ostrovok,
    _source_yandex_maps_place,
    _source_yandex_offer,
)
from tripplanner_shared.schemas import AvailabilityStatus, City, DateRange, TransportMode, TripSegment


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


def test_yandex_offer_uses_thread_url_when_thread_id_is_available() -> None:
    url, reason = _source_yandex_offer(_segment(), thread_uid="SU-123", from_id="s2000006", to_id="s2060615")

    parsed = urlparse(url)
    params = parse_qs(parsed.query)
    assert parsed.netloc == "rasp.yandex.ru"
    assert parsed.path == "/thread/SU-123"
    assert params["from"] == ["s2000006"]
    assert params["to"] == ["s2060615"]
    assert params["when"] == ["2026-06-08"]
    assert "конкретную нитку" in reason


def test_yandex_offer_falls_back_to_precise_search_with_honest_reason() -> None:
    url, reason = _source_yandex_offer(_segment(), from_id="c213", to_id="c43")

    parsed = urlparse(url)
    params = parse_qs(parsed.query)
    assert parsed.path == "/search/"
    assert "fromId" not in params
    assert "toId" not in params
    assert params["from"] == ["Москва"]
    assert params["to"] == ["Казань"]
    assert params["when"] == ["2026-06-08"]
    assert "provider не дал проверяемую ссылку на конкретный билет" in reason


def test_ostrovok_search_url_keeps_hotel_city_dates_and_guests() -> None:
    city = _city("ru_kazan", "Казань", 55.7961, 49.1064)
    url = _source_ostrovok(city, DateRange(start=date(2026, 6, 8), end=date(2026, 6, 10)), "Hotel Art")

    parsed = urlparse(url)
    params = parse_qs(parsed.query)
    assert parsed.netloc == "ostrovok.ru"
    assert parsed.path == "/hotel/russia/kazan/"
    assert params["q"] == ["Hotel Art"]
    assert params["checkin"] == ["2026-06-08"]
    assert params["checkout"] == ["2026-06-10"]
    assert params["guests"] == ["1"]


def test_yandex_maps_place_url_uses_name_city_and_coordinates() -> None:
    city = _city("ru_kazan", "Казань", 55.7961, 49.1064)
    url = _source_yandex_maps_place(city, "Зодчим Казанского кремля", 55.7991, 49.1054)

    parsed = urlparse(url)
    params = parse_qs(parsed.query)
    assert parsed.netloc == "yandex.ru"
    assert parsed.path == "/maps/"
    assert params["text"] == ["Казань Зодчим Казанского кремля"]
    assert params["ll"] == ["49.105400,55.799100"]
    assert params["z"] == ["17"]


def test_aviasales_sandbox_returns_search_link_not_confirmed_ticket() -> None:
    offers = asyncio.run(MockAviasalesProvider().search(_segment(), [TransportMode.avia], max_transfers=1))

    assert offers
    first = offers[0]
    assert first.availability_status == AvailabilityStatus.estimated
    assert first.source_url.startswith("https://www.aviasales.ru/search/")
    assert "поиск" in first.title.lower()
    assert any("не подтвержденный билет" in reason for reason in first.reasons)
    assert any("не на конкретный билет" in reason for reason in first.reasons)
