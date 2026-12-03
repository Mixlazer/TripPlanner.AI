from __future__ import annotations

import asyncio
from urllib.parse import parse_qs, urlparse

from trip_planner.curated_places import CuratedActivityProvider, yandex_maps_search_url
from trip_planner.providers import ProviderGateway
from tripplanner_shared.schemas import ActivityCategory, ActivityOffer, City


def _city(city_id: str = "ru_kazan", name: str = "Казань", lat: float = 55.7887, lon: float = 49.1221) -> City:
    return City(city_id=city_id, name=name, region="test", lat=lat, lon=lon)


def test_kazan_curated_places_include_landmarks_food_yandex_urls_and_sources() -> None:
    offers = asyncio.run(CuratedActivityProvider().search(_city()))

    assert offers
    names = {offer.name for offer in offers}
    assert {"Казанский Кремль", "Улица Баумана"} & names

    food = [offer for offer in offers if offer.category == ActivityCategory.food]
    assert food
    assert any(name in names for name in {"Туган Авылым", "Чирэм", "TATAR by Tubetey", "Артель"})

    for offer in offers:
        parsed = urlparse(offer.source_url)
        params = parse_qs(parsed.query)
        assert parsed.netloc == "yandex.ru"
        assert parsed.path == "/maps/"
        assert params["text"][0].startswith("Казань ")
        assert "Место в городе" not in offer.description
        reasons_text = " ".join(offer.reasons).lower()
        assert "curated" in reasons_text
        assert "source_title" in reasons_text
        assert "source_url" in reasons_text
        assert "reason text" in reasons_text


def test_yandex_maps_search_url_uses_coordinates_when_available() -> None:
    url = yandex_maps_search_url(_city(), "Казанский Кремль", 55.7995, 49.1052)

    parsed = urlparse(url)
    params = parse_qs(parsed.query)
    assert parsed.netloc == "yandex.ru"
    assert parsed.path == "/maps/"
    assert params["text"] == ["Казань Казанский Кремль"]
    assert params["ll"] == ["49.105200,55.799500"]
    assert params["z"] == ["17"]


def test_yandex_maps_search_url_falls_back_to_city_name_query_without_coordinates() -> None:
    url = yandex_maps_search_url(_city(), "Чирэм")

    parsed = urlparse(url)
    params = parse_qs(parsed.query)
    assert parsed.netloc == "yandex.ru"
    assert parsed.path == "/maps/"
    assert params["text"] == ["Казань Чирэм"]
    assert "ll" not in params
    assert "z" not in params


class _FakeActivityProvider:
    def __init__(self, name: str, offers: list[ActivityOffer]) -> None:
        self.name = name
        self._offers = offers

    async def search(self, city: City) -> list[ActivityOffer]:
        return self._offers


def _offer(provider: str, name: str, category: ActivityCategory = ActivityCategory.attraction) -> ActivityOffer:
    city = _city()
    return ActivityOffer(
        city_id=city.city_id,
        provider=provider,
        category=category,
        name=name,
        description="Короткое описание.",
        price_amount=0,
        rating=8.0,
        source_url=yandex_maps_search_url(city, name),
        reasons=[provider],
    )


def test_provider_gateway_keeps_curated_first_and_adds_fallback_when_curated_is_short() -> None:
    gateway = ProviderGateway()
    gateway.activity_providers = [
        _FakeActivityProvider("curated_places_seed", [_offer("curated_places_seed", "Казанский Кремль")]),
        _FakeActivityProvider("osm_overpass_places", [_offer("osm_overpass_places", "Улица Баумана")]),
    ]

    offers = asyncio.run(gateway.search_activities(_city()))

    assert [offer.name for offer in offers] == ["Казанский Кремль", "Улица Баумана"]
    assert [offer.provider for offer in offers] == ["curated_places_seed", "osm_overpass_places"]
