from __future__ import annotations

from tripplanner_shared.schemas import AvailabilityStatus, Preferences, StayOffer, TransportOffer


def _status_bonus(status: AvailabilityStatus) -> float:
    return {
        AvailabilityStatus.confirmed: 30,
        AvailabilityStatus.cached: 18,
        AvailabilityStatus.estimated: 8,
        AvailabilityStatus.unavailable: 0,
    }[status]


def rank_transport(offers: list[TransportOffer], preferences: Preferences) -> list[TransportOffer]:
    offers = [offer for offer in offers if offer.availability_status != AvailabilityStatus.unavailable and offer.mode in preferences.transport_modes and offer.transfers <= preferences.max_transfers]
    if not offers:
        return []
    max_price = max(offer.price_amount for offer in offers) or 1
    max_duration = max(offer.duration_minutes for offer in offers) or 1

    ranked: list[TransportOffer] = []
    for offer in offers:
        cheap_score = (1 - offer.price_amount / max_price) * 35
        fast_score = (1 - offer.duration_minutes / max_duration) * 30
        transfer_score = max(0, 15 - offer.transfers * 5)
        confidence_score = offer.confidence * 20
        score = cheap_score + fast_score + transfer_score + confidence_score + _status_bonus(offer.availability_status)

        if preferences.ranking == "cheapest":
            score += cheap_score * 0.7
        elif preferences.ranking == "fastest":
            score += fast_score * 0.7
        elif preferences.ranking == "comfort":
            score += transfer_score * 0.9 + confidence_score * 0.4

        ranked.append(offer.model_copy(update={"rank_score": round(score, 2)}))

    if preferences.ranking == "cheapest":
        return sorted(ranked, key=lambda item: (item.price_amount, -item.rank_score))[:10]
    if preferences.ranking == "fastest":
        return sorted(ranked, key=lambda item: (item.duration_minutes, -item.rank_score))[:10]
    return sorted(ranked, key=lambda item: item.rank_score, reverse=True)[:10]


def rank_stays(offers: list[StayOffer], preferences: Preferences) -> list[StayOffer]:
    offers = [offer for offer in offers if offer.availability_status != AvailabilityStatus.unavailable]
    if not offers:
        return []
    max_price = max(offer.price_amount for offer in offers) or 1
    ranked: list[StayOffer] = []
    for offer in offers:
        cheap_score = (1 - offer.price_amount / max_price) * 35
        rating_score = (offer.rating or 0) * 4
        confidence_score = offer.confidence * 20
        score = cheap_score + rating_score + confidence_score + _status_bonus(offer.availability_status)
        if preferences.ranking == "cheapest":
            score += cheap_score * 0.8
        elif preferences.ranking == "comfort":
            score += rating_score * 0.8
        ranked.append(offer.model_copy(update={"rank_score": round(score, 2)}))
    if preferences.ranking == "cheapest":
        return sorted(ranked, key=lambda item: (item.price_amount, -item.rank_score))[:10]
    return sorted(ranked, key=lambda item: item.rank_score, reverse=True)[:10]
