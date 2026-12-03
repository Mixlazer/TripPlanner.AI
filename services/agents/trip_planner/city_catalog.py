from __future__ import annotations

import json
import re
from pathlib import Path

from tripplanner_shared.schemas import City, CitySuggestion


CITY_SEEDS: list[tuple[str, str, str, float, float, list[str]]] = [
    ("ru_moscow", "Москва", "Москва", 55.7558, 37.6173, ["мск", "moscow"]),
    ("ru_saint_petersburg", "Санкт-Петербург", "Санкт-Петербург", 59.9386, 30.3141, ["питер", "спб", "saint petersburg"]),
    ("ru_novosibirsk", "Новосибирск", "Новосибирская область", 55.0084, 82.9357, ["нск"]),
    ("ru_ekaterinburg", "Екатеринбург", "Свердловская область", 56.8389, 60.6057, ["екб"]),
    ("ru_kazan", "Казань", "Татарстан", 55.7887, 49.1221, []),
    ("ru_nizhny_novgorod", "Нижний Новгород", "Нижегородская область", 56.2965, 43.9361, ["нижний"]),
    ("ru_chelyabinsk", "Челябинск", "Челябинская область", 55.1644, 61.4368, []),
    ("ru_samara", "Самара", "Самарская область", 53.1959, 50.1008, []),
    ("ru_omsk", "Омск", "Омская область", 54.9885, 73.3242, []),
    ("ru_rostov_on_don", "Ростов-на-Дону", "Ростовская область", 47.2357, 39.7015, ["ростов"]),
    ("ru_ufa", "Уфа", "Башкортостан", 54.7351, 55.9587, []),
    ("ru_krasnoyarsk", "Красноярск", "Красноярский край", 56.0153, 92.8932, []),
    ("ru_perm", "Пермь", "Пермский край", 58.0105, 56.2502, []),
    ("ru_voronezh", "Воронеж", "Воронежская область", 51.6608, 39.2003, []),
    ("ru_volgograd", "Волгоград", "Волгоградская область", 48.708, 44.5133, []),
    ("ru_krasnodar", "Краснодар", "Краснодарский край", 45.0355, 38.9753, []),
    ("ru_saratov", "Саратов", "Саратовская область", 51.5336, 46.0343, []),
    ("ru_tolyatti", "Тольятти", "Самарская область", 53.5078, 49.4204, []),
    ("ru_tyumen", "Тюмень", "Тюменская область", 57.1522, 65.5272, []),
    ("ru_izhevsk", "Ижевск", "Удмуртия", 56.8527, 53.2115, []),
    ("ru_barnaul", "Барнаул", "Алтайский край", 53.3474, 83.7788, []),
    ("ru_ulyanovsk", "Ульяновск", "Ульяновская область", 54.3142, 48.4031, []),
    ("ru_irkutsk", "Иркутск", "Иркутская область", 52.2864, 104.2807, []),
    ("ru_khabarovsk", "Хабаровск", "Хабаровский край", 48.4802, 135.0719, []),
    ("ru_yaroslavl", "Ярославль", "Ярославская область", 57.6261, 39.8845, []),
    ("ru_vladivostok", "Владивосток", "Приморский край", 43.1155, 131.8855, []),
    ("ru_makhachkala", "Махачкала", "Дагестан", 42.9849, 47.5047, []),
    ("ru_tomsk", "Томск", "Томская область", 56.4847, 84.9482, []),
    ("ru_orenburg", "Оренбург", "Оренбургская область", 51.7875, 55.1019, []),
    ("ru_kemerovo", "Кемерово", "Кемеровская область", 55.3547, 86.0873, []),
    ("ru_novokuznetsk", "Новокузнецк", "Кемеровская область", 53.7576, 87.1361, []),
    ("ru_ryazan", "Рязань", "Рязанская область", 54.6292, 39.7369, []),
    ("ru_astrakhan", "Астрахань", "Астраханская область", 46.3479, 48.0336, []),
    ("ru_penza", "Пенза", "Пензенская область", 53.195, 45.0183, []),
    ("ru_lipetsk", "Липецк", "Липецкая область", 52.6088, 39.5992, []),
    ("ru_kirov", "Киров", "Кировская область", 58.6035, 49.6679, []),
    ("ru_cheboksary", "Чебоксары", "Чувашия", 56.1439, 47.2489, []),
    ("ru_tula", "Тула", "Тульская область", 54.1931, 37.6173, []),
    ("ru_kaliningrad", "Калининград", "Калининградская область", 54.7104, 20.4522, []),
    ("ru_bryansk", "Брянск", "Брянская область", 53.2521, 34.3717, []),
    ("ru_kursk", "Курск", "Курская область", 51.7304, 36.1926, []),
    ("ru_ivanovo", "Иваново", "Ивановская область", 57.0051, 40.9766, []),
    ("ru_magnitogorsk", "Магнитогорск", "Челябинская область", 53.4072, 58.9791, []),
    ("ru_sochi", "Сочи", "Краснодарский край", 43.5855, 39.7231, []),
    ("ru_tver", "Тверь", "Тверская область", 56.8587, 35.9176, []),
    ("ru_stavropol", "Ставрополь", "Ставропольский край", 45.0448, 41.969, []),
    ("ru_belgorod", "Белгород", "Белгородская область", 50.5954, 36.5873, []),
    ("ru_surgut", "Сургут", "ХМАО", 61.254, 73.3962, []),
    ("ru_vladimir", "Владимир", "Владимирская область", 56.129, 40.4066, []),
    ("ru_nizhny_tagil", "Нижний Тагил", "Свердловская область", 57.9101, 59.9813, []),
    ("ru_chita", "Чита", "Забайкальский край", 52.034, 113.4994, []),
    ("ru_arkhangelsk", "Архангельск", "Архангельская область", 64.5393, 40.5187, []),
    ("ru_simferopol", "Симферополь", "Крым", 44.9482, 34.1003, []),
    ("ru_kaluga", "Калуга", "Калужская область", 54.506, 36.2516, []),
    ("ru_smolensk", "Смоленск", "Смоленская область", 54.7826, 32.0453, []),
    ("ru_yakutsk", "Якутск", "Якутия", 62.0355, 129.6755, []),
    ("ru_cherepovets", "Череповец", "Вологодская область", 59.1226, 37.9035, []),
    ("ru_vologda", "Вологда", "Вологодская область", 59.2205, 39.8915, []),
    ("ru_saransk", "Саранск", "Мордовия", 54.1874, 45.1839, []),
    ("ru_kurgan", "Курган", "Курганская область", 55.441, 65.3411, []),
    ("ru_orel", "Орел", "Орловская область", 52.9703, 36.0635, []),
    ("ru_vladikavkaz", "Владикавказ", "Северная Осетия", 43.0246, 44.6818, []),
    ("ru_grozny", "Грозный", "Чечня", 43.3178, 45.6987, []),
    ("ru_murmansk", "Мурманск", "Мурманская область", 68.9585, 33.0827, []),
    ("ru_tambov", "Тамбов", "Тамбовская область", 52.7212, 41.4523, []),
    ("ru_petrazavodsk", "Петрозаводск", "Карелия", 61.7849, 34.3469, []),
    ("ru_sterlitamak", "Стерлитамак", "Башкортостан", 53.6304, 55.9308, []),
    ("ru_naberezhnye_chelny", "Набережные Челны", "Татарстан", 55.7436, 52.3958, []),
    ("kz_almaty", "Алматы", "Казахстан", 43.2389, 76.8897, ["alma ata"]),
    ("kz_astana", "Астана", "Казахстан", 51.1694, 71.4491, []),
    ("kz_shymkent", "Шымкент", "Казахстан", 42.3417, 69.5901, []),
    ("by_minsk", "Минск", "Беларусь", 53.9023, 27.5619, []),
    ("by_gomel", "Гомель", "Беларусь", 52.4412, 30.9878, []),
    ("uz_tashkent", "Ташкент", "Узбекистан", 41.2995, 69.2401, []),
    ("kg_bishkek", "Бишкек", "Кыргызстан", 42.8746, 74.5698, []),
    ("am_yerevan", "Ереван", "Армения", 40.1792, 44.4991, []),
    ("ge_tbilisi", "Тбилиси", "Грузия", 41.7151, 44.8271, []),
    ("az_baku", "Баку", "Азербайджан", 40.4093, 49.8671, []),
]


def _country_for(region: str) -> str:
    if region in {"Казахстан", "Беларусь", "Узбекистан", "Кыргызстан", "Армения", "Грузия", "Азербайджан"}:
        return region
    return "Россия"


def _seed_cities() -> list[City]:
    return [
        City(
            city_id=city_id,
            name=name,
            country=_country_for(region),
            region=region,
            lat=lat,
            lon=lon,
            aliases=aliases,
            popularity_score=max(0.45, 1 - index * 0.006),
        )
        for index, (city_id, name, region, lat, lon, aliases) in enumerate(CITY_SEEDS)
    ]


def _load_generated_cities() -> list[City]:
    base_path = Path(__file__).resolve().parents[3] / "packages" / "shared" / "cities"
    catalog_path = base_path / "cities_cis_near_abroad.json"
    if not catalog_path.exists():
        catalog_path = base_path / "cities_50k_cis.json"
    if not catalog_path.exists():
        return []
    raw_items = json.loads(catalog_path.read_text(encoding="utf-8"))
    cities: list[City] = []
    for item in raw_items:
        cities.append(
            City(
                city_id=item["city_id"],
                name=item["name"],
                country=item["country"],
                region=item["region"],
                lat=item["lat"],
                lon=item["lon"],
                timezone=item.get("timezone", "Europe/Moscow"),
                aliases=item.get("aliases", []),
                popularity_score=item.get("popularity_score", 0.5),
            )
        )
    return cities


CITIES: list[City] = _load_generated_cities() or _seed_cities()


def normalize_query(value: str) -> str:
    normalized = value.strip().lower().replace("ё", "е")
    return re.sub(r"[\s\-]+", " ", normalized)


_CYRILLIC_TO_LATIN = str.maketrans(
    {
        "а": "a",
        "б": "b",
        "в": "v",
        "г": "g",
        "д": "d",
        "е": "e",
        "ж": "zh",
        "з": "z",
        "и": "i",
        "й": "y",
        "к": "k",
        "л": "l",
        "м": "m",
        "н": "n",
        "о": "o",
        "п": "p",
        "р": "r",
        "с": "s",
        "т": "t",
        "у": "u",
        "ф": "f",
        "х": "h",
        "ц": "ts",
        "ч": "ch",
        "ш": "sh",
        "щ": "sch",
        "ы": "y",
        "э": "e",
        "ю": "yu",
        "я": "ya",
        "ь": "",
        "ъ": "",
    }
)


def transliterate_query(value: str) -> str:
    return normalize_query(value).translate(_CYRILLIC_TO_LATIN)


def _query_variants(value: str) -> set[str]:
    normalized = normalize_query(value)
    variants = {normalized, normalized.translate(_CYRILLIC_TO_LATIN)}
    return {variant for variant in variants if variant}


CITY_BY_ID = {city.city_id: city for city in CITIES}
SEARCH_NAMES = [(city, [_query_variants(name) for name in (city.name, *city.aliases)]) for city in CITIES]


def get_city(city_id: str) -> City | None:
    return CITY_BY_ID.get(city_id)


def suggest_cities(query: str, limit: int = 10) -> list[CitySuggestion]:
    normalized = normalize_query(query)
    if len(normalized) < 2:
        return []
    query_variants = _query_variants(normalized)

    scored: list[CitySuggestion] = []
    for city, names in SEARCH_NAMES:
        match_score = 0.0
        for index, candidate_variants in enumerate(names):
            is_alias = index > 0
            if any(candidate.startswith(query_variant) for candidate in candidate_variants for query_variant in query_variants):
                match_score = max(match_score, 0.96 if is_alias else 0.9)
                if is_alias:
                    break
            elif any(query_variant in candidate for candidate in candidate_variants for query_variant in query_variants):
                match_score = max(match_score, 0.78 if is_alias else 0.7)
        if match_score > 0:
            final_score = round((match_score * 0.75) + (city.popularity_score * 0.25), 3)
            scored.append(CitySuggestion(**city.model_dump(), score=final_score))

    return sorted(scored, key=lambda item: item.score, reverse=True)[:limit]
