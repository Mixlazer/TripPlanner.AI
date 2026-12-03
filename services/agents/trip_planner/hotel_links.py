from __future__ import annotations

from dataclasses import dataclass
import re
from urllib.parse import urlencode

from tripplanner_shared.schemas import City, DateRange


OSTROVOK_CITY_SLUGS = {
    "ru_moscow": "moscow",
    "ru_saint_petersburg": "st_petersburg",
    "ru_kazan": "kazan",
    "ru_sochi": "sochi",
    "ru_ufa": "ufa",
    "ru_yekaterinburg": "yekaterinburg",
    "ru_ekaterinburg": "yekaterinburg",
    "ru_nizhny_novgorod": "nizhny_novgorod",
    "ru_novosibirsk": "novosibirsk",
    "ru_samara": "samara",
    "ru_rostov_na_donu": "rostov_na_donu",
}


@dataclass(frozen=True)
class OstrovokHotelMapping:
    city_id: str
    canonical_name: str
    path: str
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class OstrovokHotelLink:
    url: str
    status: str
    reason: str
    is_direct: bool


CURATED_OSTROVOK_HOTELS: tuple[OstrovokHotelMapping, ...] = (
    OstrovokHotelMapping(
        city_id="ru_moscow",
        canonical_name="Radisson Blu Belorusskaya Hotel, Moscow",
        path="/hotel/russia/moscow/mid7858838/redisson_belorusskaia_moskva/",
        aliases=(
            "Гостиница Radisson Blu Белорусская, Москва",
            "Отель Radisson Blu Белорусская Москва",
            "Radisson Blu Белорусская",
            "Radisson Blu Белорусская Москва",
            "Radisson Blu Belorusskaya Moscow",
            "Redisson Blu Belorusskaya Moscow",
            "Redisson Belorusskaia Moskva",
            "Redisson Belorusskaya Moscow",
            "Radisson Белорусская",
            "Redisson Белорусская",
        ),
    ),
    OstrovokHotelMapping(
        city_id="ru_kazan",
        canonical_name="Шаляпин Палас Отель",
        path="/hotel/russia/kazan/mid7467279/shalyapin_palace_hotel/",
        aliases=(
            "Shalyapin Palace Hotel",
            "Шаляпин",
            "Шаляпин Палас",
            "Chaliapin Palace Hotel",
        ),
    ),
    OstrovokHotelMapping(
        city_id="ru_kazan",
        canonical_name="Гостиница Мираж",
        path="/hotel/russia/kazan/mid7467368/mirage_hotel_23/",
        aliases=(
            "Mirage Hotel",
            "Отель Мираж",
            "Мираж",
        ),
    ),
    OstrovokHotelMapping(
        city_id="ru_kazan",
        canonical_name="Отель Korston Royal",
        path="/hotel/russia/kazan/mid9890179/korston_royal_hotel/",
        aliases=(
            "Korston Royal Hotel",
            "Корстон Роял",
        ),
    ),
    OstrovokHotelMapping(
        city_id="ru_kazan",
        canonical_name="Отель Korston Tower",
        path="/hotel/russia/kazan/mid9772409/hotel_korston_tower/",
        aliases=(
            "Korston Tower",
            "Корстон Тауэр",
            "Hotel Korston Tower",
        ),
    ),
    OstrovokHotelMapping(
        city_id="ru_yekaterinburg",
        canonical_name="Жилое помещение Art на Красноармейской улице",
        path="/hotel/russia/yekaterinburg/mid8124238/art_hostel_2/",
        aliases=(
            "Art на Красноармейской",
            "Art Hostel",
            "Арт на Красноармейской",
            "Hotel Art",
        ),
    ),
    OstrovokHotelMapping(
        city_id="ru_ekaterinburg",
        canonical_name="Жилое помещение Art на Красноармейской улице",
        path="/hotel/russia/yekaterinburg/mid8124238/art_hostel_2/",
        aliases=(
            "Art на Красноармейской",
            "Art Hostel",
            "Арт на Красноармейской",
            "Hotel Art",
        ),
    ),
)


def build_ostrovok_hotel_link(city: City, date_range: DateRange, hotel_name: str | None = None) -> OstrovokHotelLink:
    query = (hotel_name or city.name).strip()
    mapping = _find_curated_hotel(city.city_id, query) if hotel_name else None
    params = _ostrovok_query_params(date_range, query)

    if mapping:
        return OstrovokHotelLink(
            url=f"https://ostrovok.ru{mapping.path}?{params}",
            status="direct",
            reason=(
                "ссылка ведет на известную конкретную страницу отеля Ostrovok; "
                "цены и наличие не подтверждены этим provider"
            ),
            is_direct=True,
        )

    slug = OSTROVOK_CITY_SLUGS.get(city.city_id)
    if slug:
        url = f"https://ostrovok.ru/hotel/russia/{slug}/?{params}"
    else:
        url = f"https://ostrovok.ru/hotel/?{params}"
    return OstrovokHotelLink(
        url=url,
        status="search",
        reason=(
            "ссылка ведет на поиск Ostrovok по названию, городу и датам, "
            "не на конкретную страницу отеля"
        ),
        is_direct=False,
    )


def _find_curated_hotel(city_id: str, hotel_name: str) -> OstrovokHotelMapping | None:
    normalized = _normalize_hotel_name(hotel_name)
    for mapping in CURATED_OSTROVOK_HOTELS:
        if mapping.city_id != city_id:
            continue
        names = (mapping.canonical_name, *mapping.aliases)
        if any(_matches_name(normalized, _normalize_hotel_name(name)) for name in names):
            return mapping
    return None


def _matches_name(candidate: str, mapped_name: str) -> bool:
    if not candidate or not mapped_name:
        return False
    return candidate == mapped_name or mapped_name in candidate


def _normalize_hotel_name(value: str) -> str:
    normalized = value.lower().replace("ё", "е")
    normalized = normalized.replace("radisson", "redisson")
    normalized = re.sub(r"[^a-zа-я0-9]+", " ", normalized)
    return re.sub(r"\s+", " ", normalized).strip()


def _ostrovok_query_params(date_range: DateRange, query: str, guests: int = 1, rooms: int = 1) -> str:
    return urlencode(
        {
            "dates": f"{date_range.start.strftime('%d.%m.%Y')}-{date_range.end.strftime('%d.%m.%Y')}",
            "checkin": date_range.start.isoformat(),
            "checkout": date_range.end.isoformat(),
            "guests": str(guests),
            "adults": str(guests),
            "room": str(rooms),
            "q": query,
        }
    )
