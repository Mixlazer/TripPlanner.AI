from __future__ import annotations

import asyncio
from datetime import date
from urllib.parse import parse_qs, urlparse

from trip_planner.hotel_links import build_ostrovok_hotel_link
from trip_planner.providers import MockStayProvider
from tripplanner_shared.schemas import AvailabilityStatus, City, DateRange


def _city(city_id: str, name: str, lat: float, lon: float) -> City:
    return City(city_id=city_id, name=name, region="test", lat=lat, lon=lon)


def _dates() -> DateRange:
    return DateRange(start=date(2026, 6, 8), end=date(2026, 6, 10))


def test_direct_mapped_ostrovok_url_uses_hotel_page() -> None:
    city = _city("ru_moscow", "Москва", 55.7558, 37.6173)
    link = build_ostrovok_hotel_link(city, _dates(), "Radisson Blu Белорусская")

    parsed = urlparse(link.url)
    params = parse_qs(parsed.query)
    assert parsed.netloc == "ostrovok.ru"
    assert parsed.path == "/hotel/russia/moscow/mid7858838/redisson_belorusskaia_moskva/"
    assert params["q"] == ["Radisson Blu Белорусская"]
    assert link.status == "direct"
    assert link.is_direct is True
    assert "конкретную страницу" in link.reason


def test_unknown_hotel_falls_back_to_search_url_with_honest_status() -> None:
    city = _city("ru_kazan", "Казань", 55.7961, 49.1064)
    link = build_ostrovok_hotel_link(city, _dates(), "Hotel Art")

    parsed = urlparse(link.url)
    params = parse_qs(parsed.query)
    assert parsed.netloc == "ostrovok.ru"
    assert parsed.path == "/hotel/russia/kazan/"
    assert params["q"] == ["Hotel Art"]
    assert link.status == "search"
    assert link.is_direct is False
    assert "не на конкретную страницу" in link.reason


def test_ambiguous_korston_name_stays_search_but_specific_tower_maps_direct() -> None:
    city = _city("ru_kazan", "Казань", 55.7961, 49.1064)

    ambiguous = build_ostrovok_hotel_link(city, _dates(), "Корстон")
    tower = build_ostrovok_hotel_link(city, _dates(), "Отель Korston Tower")

    assert urlparse(ambiguous.url).path == "/hotel/russia/kazan/"
    assert ambiguous.status == "search"
    assert urlparse(tower.url).path == "/hotel/russia/kazan/mid9772409/hotel_korston_tower/"
    assert tower.status == "direct"


def test_ostrovok_url_keeps_dates_guests_room_and_query_params() -> None:
    city = _city("ru_kazan", "Казань", 55.7961, 49.1064)
    link = build_ostrovok_hotel_link(city, _dates(), "Шаляпин Палас Отель")

    params = parse_qs(urlparse(link.url).query)
    assert params["dates"] == ["08.06.2026-10.06.2026"]
    assert params["checkin"] == ["2026-06-08"]
    assert params["checkout"] == ["2026-06-10"]
    assert params["guests"] == ["1"]
    assert params["adults"] == ["1"]
    assert params["room"] == ["1"]
    assert params["q"] == ["Шаляпин Палас Отель"]


def test_mock_stay_provider_uses_direct_links_without_confirming_availability() -> None:
    city = _city("ru_kazan", "Казань", 55.7961, 49.1064)
    offers = asyncio.run(MockStayProvider().search(city, _dates()))

    first = offers[0]
    assert first.name == "Шаляпин Палас Отель"
    assert first.source_url.startswith("https://ostrovok.ru/hotel/russia/kazan/mid7467279/shalyapin_palace_hotel/")
    assert first.availability_status == AvailabilityStatus.estimated
    assert any("конкретную страницу" in reason for reason in first.reasons)
    assert any("не подтверждена" in reason for reason in first.reasons)
