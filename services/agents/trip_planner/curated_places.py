from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlencode

from tripplanner_shared.schemas import ActivityCategory, ActivityOffer, AvailabilityStatus, City, ProviderStatus


@dataclass(frozen=True)
class CuratedPlace:
    name: str
    category: ActivityCategory
    description: str
    price_amount: int
    rating: float
    source_title: str
    source_url: str
    reason: str
    lat: float | None = None
    lon: float | None = None


def yandex_maps_search_url(city: City, name: str, lat: float | None = None, lon: float | None = None) -> str:
    params: dict[str, str] = {"text": f"{city.name} {name}".strip()}
    if lat is not None and lon is not None:
        params["ll"] = f"{lon:.6f},{lat:.6f}"
        params["z"] = "17"
    return f"https://yandex.ru/maps/?{urlencode(params)}"


DISCOVER_MOSCOW = ("Discover Moscow", "https://discovermoscow.com/")
AFISHA_MOSCOW = ("Афиша Рестораны: Москва", "https://www.afisha.ru/msk/restaurants/")
VISIT_TATARSTAN = ("Visit Tatarstan", "https://visit-tatarstan.com/")
VISIT_TATARSTAN_FOOD = ("Visit Tatarstan: cafes and restaurants", "https://visit-tatarstan.com/places/cafes-and-restaurants/")
KZN_WTE = (
    "Официальный туристический портал Казани: WhereToEat Tatarstan 2025",
    "https://go.kzn.ru/articles/obieiavleny-itogi-restorannoi-premii-wheretoeat-tatarstan-2025",
)
OPEN_KITCHEN_KAZAN = (
    "Открытая кухня: татарская кухня в Казани",
    "https://openkitchen.eda.yandex/article/places/cities/gde-poprobovat-tatarskuyu-kukhnyu-v-kazani",
)
EKMAP = ("EkMap: путеводитель по Екатеринбургу", "https://www.ekmap.ru/places")
RED_LINE_EKB = ("Красная линия Екатеринбурга", "https://xn--80aaaaebh8ahl1afmndq0a.xn--p1ai/")
WTE_URAL = ("WHERETOEAT Ural 2025", "https://stolnick.ru/articles/wheretoeat-ural-2025-/")
VISIT_UFA = ("VisitUfa", "https://www.visitufa.info/")
RED_LINE_UFA = ("Красная линия Уфы", "https://redlineufa.ru/")
GOROD_GUIDE_UFA = ("Уфа.Путеводитель", "https://ufa.gorod.guide/")
RESTOSAPIENS_UFA = ("RestoSapiens Уфа", "https://restosapiens.ru/")
VISIT_SPB = ("Visit Petersburg", "https://visit-petersburg.ru/")
SPB_GUIDE = ("СПбГид", "https://www.spb-guide.ru/")
AFISHA_SPB = ("Афиша Рестораны: Санкт-Петербург", "https://www.afisha.ru/spb/restaurants/")


CURATED_PLACES: dict[str, list[CuratedPlace]] = {
    "ru_moscow": [
        CuratedPlace("Московский Кремль", ActivityCategory.attraction, "Главный исторический ансамбль для первого визита.", 0, 9.7, *DISCOVER_MOSCOW, "каноническая точка городского туристического маршрута", 55.7520, 37.6175),
        CuratedPlace("Красная площадь", ActivityCategory.attraction, "Парадная площадь рядом с Кремлем и ГУМом.", 0, 9.6, *DISCOVER_MOSCOW, "часто входит в базовые маршруты по центру Москвы", 55.7539, 37.6208),
        CuratedPlace("Третьяковская галерея", ActivityCategory.attraction, "Ключевой музей русского искусства.", 700, 9.4, *DISCOVER_MOSCOW, "сильная культурная точка для маршрута на полдня", 55.7415, 37.6208),
        CuratedPlace("Парк Зарядье", ActivityCategory.attraction, "Современный парк с видами на Кремль и Москву-реку.", 0, 9.1, *DISCOVER_MOSCOW, "удобно совмещается с прогулкой по историческому центру", 55.7513, 37.6287),
        CuratedPlace("ВДНХ", ActivityCategory.attraction, "Большой прогулочный маршрут с павильонами и музеями.", 0, 9.0, *DISCOVER_MOSCOW, "подходит для длинной городской прогулки", 55.8263, 37.6379),
        CuratedPlace("White Rabbit", ActivityCategory.food, "Видовой ресторан современной кухни.", 3500, 9.3, *AFISHA_MOSCOW, "известный ресторанный адрес для особого ужина"),
        CuratedPlace("Сахалин", ActivityCategory.food, "Морепродукты и панорамный формат.", 3800, 9.1, *AFISHA_MOSCOW, "заметная ресторанная точка в подборках Москвы"),
        CuratedPlace("Dr. Живаго", ActivityCategory.food, "Русская кухня в центре города.", 2200, 8.9, *AFISHA_MOSCOW, "понятный туристический вариант рядом с Красной площадью"),
        CuratedPlace("Северяне", ActivityCategory.food, "Печь, завтраки и современная городская кухня.", 2000, 8.8, *AFISHA_MOSCOW, "часто выбирают для завтрака или ужина в центре"),
        CuratedPlace("Кофемания", ActivityCategory.food, "Надежный формат кофе, завтрака и десерта.", 1400, 8.5, *AFISHA_MOSCOW, "удобная сеть кафе для паузы между точками"),
    ],
    "ru_kazan": [
        CuratedPlace("Казанский Кремль", ActivityCategory.attraction, "Кремль, музеи и виды на Казанку.", 0, 9.7, *VISIT_TATARSTAN, "обязательная историческая точка Казани", 55.7995, 49.1052),
        CuratedPlace("Мечеть Кул-Шариф", ActivityCategory.attraction, "Главная мечеть внутри кремлевского ансамбля.", 0, 9.6, *VISIT_TATARSTAN, "центральный символ города в туристических маршрутах", 55.7987, 49.1055),
        CuratedPlace("Улица Баумана", ActivityCategory.attraction, "Пешеходная улица для прогулки, сувениров и кофе.", 0, 9.0, *VISIT_TATARSTAN, "удобная ось прогулки по историческому центру", 55.7888, 49.1222),
        CuratedPlace("Дворец земледельцев", ActivityCategory.attraction, "Архитектурная доминанта для вечерней прогулки.", 0, 8.8, *VISIT_TATARSTAN, "частая видовая точка рядом с Кремлем", 55.8009, 49.1117),
        CuratedPlace("Центр семьи Казан", ActivityCategory.attraction, "Смотровая площадка и узнаваемый силуэт у воды.", 200, 8.6, *VISIT_TATARSTAN, "хорошо дополняет маршрут по набережной", 55.8129, 49.1082),
        CuratedPlace("Туган Авылым", ActivityCategory.food, "Татарская кухня в этнографическом комплексе.", 1700, 8.9, *OPEN_KITCHEN_KAZAN, "туристический формат с локальной кухней"),
        CuratedPlace("Дом татарской кулинарии", ActivityCategory.food, "Классические татарские блюда в центре.", 1800, 8.7, *OPEN_KITCHEN_KAZAN, "подходит для знакомства с региональной кухней"),
        CuratedPlace("Чирэм", ActivityCategory.food, "Современная татарская кухня у Кремля.", 2400, 9.0, *VISIT_TATARSTAN_FOOD, "заметная гастрономическая точка в туристическом центре"),
        CuratedPlace("TATAR by Tubetey", ActivityCategory.food, "Быстрый и понятный формат татарской кухни.", 900, 8.4, *VISIT_TATARSTAN_FOOD, "хорошо подходит для обеда без долгого ожидания"),
        CuratedPlace("Артель", ActivityCategory.food, "Гастробистро для современного ужина.", 2600, 9.1, *KZN_WTE, "отмечается ресторанными рейтингами региона"),
    ],
    "ru_ekaterinburg": [
        CuratedPlace("Плотинка", ActivityCategory.attraction, "Исторический сквер и главный городской променад.", 0, 9.2, *EKMAP, "одна из главных точек первого маршрута", 56.8372, 60.6046),
        CuratedPlace("Ельцин Центр", ActivityCategory.attraction, "Современный музейный и общественный центр.", 500, 9.0, *EKMAP, "сильная культурная точка на несколько часов", 56.8440, 60.5912),
        CuratedPlace("Храм на Крови", ActivityCategory.attraction, "Знаковый храм и историческое место.", 0, 8.9, *RED_LINE_EKB, "входит в популярные маршруты по центру", 56.8444, 60.6088),
        CuratedPlace("Дом Севастьянова", ActivityCategory.attraction, "Яркий архитектурный символ Екатеринбурга.", 0, 8.8, *RED_LINE_EKB, "хорошая точка для прогулки по Красной линии", 56.8390, 60.6051),
        CuratedPlace("Улица Вайнера", ActivityCategory.attraction, "Пешеходная улица с городскими скульптурами.", 0, 8.5, *EKMAP, "удобна для легкой прогулки и кафе", 56.8346, 60.5956),
        CuratedPlace("Гады, крабы и вино", ActivityCategory.food, "Морепродукты и винный формат.", 2600, 8.9, *WTE_URAL, "заметное место в уральской ресторанной повестке"),
        CuratedPlace("Сойка", ActivityCategory.food, "Современная городская кухня для ужина.", 2300, 8.8, *WTE_URAL, "часто фигурирует в ресторанных подборках Урала"),
        CuratedPlace("Engels", ActivityCategory.food, "Кафе для завтрака, кофе и вафель.", 1200, 8.6, *WTE_URAL, "удобный дневной формат в центре"),
        CuratedPlace("Большой грузинский", ActivityCategory.food, "Грузинская кухня для компании.", 1900, 8.5, *WTE_URAL, "понятный ресторанный вариант после прогулки"),
        CuratedPlace("Гастроли", ActivityCategory.food, "Бистро с авторским меню.", 2400, 8.8, *WTE_URAL, "подходит для вечернего гастрономического плана"),
    ],
    "ru_yekaterinburg": [],
    "ru_ufa": [
        CuratedPlace("Памятник Салавату Юлаеву", ActivityCategory.attraction, "Главная видовая точка над Белой.", 0, 9.3, *VISIT_UFA, "узнаваемый символ города и старт прогулки", 54.7198, 55.9427),
        CuratedPlace("Монумент Дружбы", ActivityCategory.attraction, "Исторический монумент на высоком берегу.", 0, 8.8, *RED_LINE_UFA, "часто входит в обзорные маршруты по Уфе", 54.7111, 55.9671),
        CuratedPlace("Конгресс-холл Торатау", ActivityCategory.attraction, "Современная точка рядом с набережной.", 0, 8.5, *GOROD_GUIDE_UFA, "удобно совместить с видом на реку", 54.7213, 55.9444),
        CuratedPlace("Гостиный двор", ActivityCategory.attraction, "Центральное пространство для прогулки и событий.", 0, 8.4, *VISIT_UFA, "находится в удобной части городского маршрута", 54.7259, 55.9478),
        CuratedPlace("Национальный музей Республики Башкортостан", ActivityCategory.attraction, "Региональная история, культура и природа.", 300, 8.6, *VISIT_UFA, "хорошая точка для знакомства с Башкортостаном", 54.7195, 55.9479),
        CuratedPlace("Azyk-Tulek", ActivityCategory.food, "Башкирская и татарская кухня в современном формате.", 1800, 8.7, *GOROD_GUIDE_UFA, "подходит для локальной кухни в поездке"),
        CuratedPlace("Щепка", ActivityCategory.food, "Ресторан для спокойного ужина в центре.", 1900, 8.5, *RESTOSAPIENS_UFA, "заметный городской ресторанный адрес"),
        CuratedPlace("Морошка", ActivityCategory.food, "Уютный ресторан для ужина или обеда.", 1700, 8.4, *RESTOSAPIENS_UFA, "часто выбирают для городской кухни"),
        CuratedPlace("Novikovski", ActivityCategory.food, "Ресторанный формат для вечернего плана.", 2200, 8.5, *RESTOSAPIENS_UFA, "заметное место в локальных подборках"),
        CuratedPlace("Дорогая, я за чаем", ActivityCategory.food, "Чай, десерты и легкая пауза днем.", 900, 8.3, *RESTOSAPIENS_UFA, "кафе удобно добавить между прогулками"),
    ],
    "ru_saint_petersburg": [
        CuratedPlace("Эрмитаж", ActivityCategory.attraction, "Главный музейный день в центре Петербурга.", 700, 9.8, *VISIT_SPB, "каноническая точка первого визита", 59.9398, 30.3146),
        CuratedPlace("Дворцовая площадь", ActivityCategory.attraction, "Парадное пространство рядом с Эрмитажем.", 0, 9.5, *VISIT_SPB, "сердце классического маршрута по центру", 59.9390, 30.3158),
        CuratedPlace("Исаакиевский собор", ActivityCategory.attraction, "Собор и колоннада с видом на город.", 600, 9.4, *VISIT_SPB, "сильная архитектурная и видовая точка", 59.9341, 30.3061),
        CuratedPlace("Петропавловская крепость", ActivityCategory.attraction, "Историческая крепость на Заячьем острове.", 0, 9.2, *VISIT_SPB, "важная точка для понимания истории города", 59.9500, 30.3167),
        CuratedPlace("Невский проспект", ActivityCategory.attraction, "Главная прогулочная ось с дворцами и кафе.", 0, 8.9, *SPB_GUIDE, "удобный маршрут между достопримечательностями", 59.9343, 30.3351),
        CuratedPlace("Birch", ActivityCategory.food, "Современная кухня для гастрономического ужина.", 3200, 9.2, *AFISHA_SPB, "заметный ресторанный адрес Петербурга"),
        CuratedPlace("Duo Gastrobar", ActivityCategory.food, "Небольшой гастробар с авторским меню.", 2600, 9.0, *AFISHA_SPB, "хороший выбор для ужина в центре"),
        CuratedPlace("Harvest", ActivityCategory.food, "Овощи, мясо и сезонное меню.", 2800, 8.9, *AFISHA_SPB, "часто встречается в гастрономических подборках"),
        CuratedPlace("Бекицер", ActivityCategory.food, "Живой стритфуд-формат для обеда.", 1200, 8.6, *AFISHA_SPB, "удобная пауза без длинного ужина"),
        CuratedPlace("Пышечная на Большой Конюшенной", ActivityCategory.food, "Классическая петербургская пышечная.", 300, 8.7, *SPB_GUIDE, "локальная традиция для короткой остановки"),
    ],
}

CURATED_PLACES["ru_yekaterinburg"] = CURATED_PLACES["ru_ekaterinburg"]


class CuratedActivityProvider:
    name = "curated_places_seed"

    async def search(self, city: City) -> list[ActivityOffer]:
        offers: list[ActivityOffer] = []
        for place in CURATED_PLACES.get(city.city_id, []):
            offers.append(
                ActivityOffer(
                    city_id=city.city_id,
                    provider=self.name,
                    category=place.category,
                    name=place.name,
                    description=place.description,
                    price_amount=place.price_amount,
                    rating=place.rating,
                    lat=place.lat,
                    lon=place.lon,
                    source_url=yandex_maps_search_url(city, place.name, place.lat, place.lon),
                    availability_status=AvailabilityStatus.estimated,
                    confidence=0.82,
                    reasons=[
                        f"curated seed: source_title «{place.source_title}»; source_url {place.source_url}",
                        f"reason text / причина включения: {place.reason}",
                        "ссылка ведет на поиск Яндекс Карт по городу, названию и координатам, если они есть",
                    ],
                )
            )
        return offers

    async def health(self) -> ProviderStatus:
        return ProviderStatus(provider=self.name, ok=True, status="ok", latency_ms=5)
