from __future__ import annotations

from datetime import date, datetime, timezone
from enum import Enum
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, field_validator, model_validator


class TransportMode(str, Enum):
    avia = "avia"
    train = "train"
    suburban = "suburban"
    bus = "bus"
    car = "car"
    taxi = "taxi"
    mixed = "mixed"


class AvailabilityStatus(str, Enum):
    confirmed = "confirmed"
    cached = "cached"
    estimated = "estimated"
    unavailable = "unavailable"


class ActivityCategory(str, Enum):
    attraction = "attraction"
    food = "food"


class PlanningStatus(str, Enum):
    draft = "draft"
    queued = "queued"
    running = "running"
    completed = "completed"
    degraded = "degraded"
    failed = "failed"


class Budget(BaseModel):
    amount: int = Field(ge=1)
    currency: Literal["RUB"] = "RUB"


class CityInput(BaseModel):
    city_id: str = Field(min_length=2)


class StayInput(BaseModel):
    city_id: str = Field(min_length=2)
    nights: int = Field(ge=0, le=60)


class Preferences(BaseModel):
    transport_modes: list[TransportMode] = Field(
        min_length=1,
        default_factory=lambda: [
            TransportMode.avia,
            TransportMode.train,
            TransportMode.bus,
            TransportMode.car,
            TransportMode.taxi,
        ]
    )
    ranking: Literal["balanced", "cheapest", "fastest", "comfort"] = "balanced"
    max_transfers: int = Field(default=2, ge=0, le=5)


class TripCreate(BaseModel):
    cities: list[CityInput] = Field(min_length=2, max_length=5)
    date_start: date
    date_end: date
    stays: list[StayInput] = Field(default_factory=list)
    travelers_count: int = Field(default=1, ge=1, le=12)
    budget: Budget
    preferences: Preferences = Field(default_factory=Preferences)

    @model_validator(mode="after")
    def validate_dates_and_stays(self) -> "TripCreate":
        if self.date_start < date.today():
            raise ValueError("date_start cannot be in the past")
        if self.date_end <= self.date_start:
            raise ValueError("date_end must be after date_start")
        total_days = (self.date_end - self.date_start).days
        if total_days > 60:
            raise ValueError("trip range cannot exceed 60 days")
        if any(a.city_id == b.city_id for a, b in zip(self.cities, self.cities[1:])):
            raise ValueError("consecutive cities must be different")
        # ponytail: match repeated visits in occurrence order; no separate stop IDs needed.
        remaining = list(self.stays)
        aligned = []
        for city in self.cities[1:]:
            match = next((i for i, stay in enumerate(remaining) if stay.city_id == city.city_id), None)
            aligned.append(remaining.pop(match) if match is not None else StayInput(city_id=city.city_id, nights=0))
        if remaining:
            raise ValueError("stay must match a destination visit in route")
        self.stays = aligned
        stay_nights = sum(stay.nights for stay in self.stays)
        travel_days = max(1, len(self.cities) - 1)
        if stay_nights + travel_days > total_days:
            raise ValueError("stay nights plus travel days must fit the selected date range")
        return self


class City(BaseModel):
    city_id: str
    name: str
    country: str = "Россия"
    region: str
    lat: float
    lon: float
    timezone: str = "Europe/Moscow"
    aliases: list[str] = Field(default_factory=list)
    popularity_score: float = Field(default=0.5, ge=0, le=1)


class CitySuggestion(City):
    score: float = Field(ge=0, le=1)


class DateRange(BaseModel):
    start: date
    end: date


class TripSegment(BaseModel):
    segment_id: str
    from_city: City
    to_city: City
    position: int
    date_window_start: date
    date_window_end: date


class ProviderStatus(BaseModel):
    provider: str
    ok: bool
    status: Literal["ok", "degraded", "unavailable"]
    latency_ms: int = 0
    message: str | None = None
    checked_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ProviderHealth(BaseModel):
    providers: list[ProviderStatus]


class TransportOffer(BaseModel):
    offer_id: str = Field(default_factory=lambda: str(uuid4()))
    segment_id: str
    provider: str
    mode: TransportMode
    title: str
    price_amount: int = Field(ge=0)
    currency: str = "RUB"
    departure_at: datetime
    arrival_at: datetime
    duration_minutes: int = Field(ge=1)
    transfers: int = Field(ge=0)
    source_url: str
    availability_status: AvailabilityStatus
    confidence: float = Field(ge=0, le=1)
    rank_score: float = Field(default=0, ge=0)
    reasons: list[str] = Field(default_factory=list)
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @field_validator("source_url")
    @classmethod
    def validate_source_url(cls, value: str) -> str:
        if not value.startswith(("https://", "http://")):
            raise ValueError("source_url must use http or https")
        return value


class StayOffer(BaseModel):
    offer_id: str = Field(default_factory=lambda: str(uuid4()))
    city_id: str
    provider: str
    name: str
    price_amount: int = Field(ge=0)
    currency: str = "RUB"
    rating: float | None = Field(default=None, ge=0, le=10)
    lat: float | None = None
    lon: float | None = None
    source_url: str
    availability_status: AvailabilityStatus
    confidence: float = Field(ge=0, le=1)
    rank_score: float = Field(default=0, ge=0)
    reasons: list[str] = Field(default_factory=list)
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @field_validator("source_url")
    @classmethod
    def validate_source_url(cls, value: str) -> str:
        if not value.startswith(("https://", "http://")):
            raise ValueError("source_url must use http or https")
        return value


class ActivityOffer(BaseModel):
    offer_id: str = Field(default_factory=lambda: str(uuid4()))
    city_id: str
    provider: str
    category: ActivityCategory
    name: str
    description: str
    price_amount: int = Field(ge=0)
    currency: str = "RUB"
    rating: float | None = Field(default=None, ge=0, le=10)
    lat: float | None = None
    lon: float | None = None
    source_url: str
    availability_status: AvailabilityStatus = AvailabilityStatus.estimated
    confidence: float = Field(default=0.6, ge=0, le=1)
    reasons: list[str] = Field(default_factory=list)
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @field_validator("source_url")
    @classmethod
    def validate_source_url(cls, value: str) -> str:
        if not value.startswith(("https://", "http://")):
            raise ValueError("source_url must use http or https")
        return value


class BudgetSummary(BaseModel):
    transport_total: int = 0
    stay_total: int = 0
    reserve_amount: int = 0
    estimated_local_transfer_total: int = 0
    total_planned: int = 0
    unallocated: int = 0
    currency: str = "RUB"
    warnings: list[str] = Field(default_factory=list)


class TripResult(BaseModel):
    trip_id: UUID
    status: PlanningStatus
    cities: list[City]
    segments: list[TripSegment]
    transport_offers: dict[str, list[TransportOffer]]
    stay_offers: dict[str, list[StayOffer]]
    activity_offers: dict[str, list[ActivityOffer]] = Field(default_factory=dict)
    budget_summary: BudgetSummary
    provider_statuses: list[ProviderStatus]
    warnings: list[str]
    explanation: str
    map_points: list[City]
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class TripStored(BaseModel):
    trip_id: UUID = Field(default_factory=uuid4)
    status: PlanningStatus = PlanningStatus.draft
    request: TripCreate
    result: TripResult | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: dict[str, Any] = Field(default_factory=dict)
