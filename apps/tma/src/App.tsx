import { useMutation, useQuery } from "@tanstack/react-query";
import { CalendarDays, ExternalLink, Filter, Globe2, MapPin, Plus, Route, Sparkles, Users, WalletCards, X } from "lucide-react";
import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { createTrip, getTripEvents, planTrip, suggestCities } from "./api";
import { labels, modeLabels, rankingLabels, statusLabels, type Lang } from "./i18n";
import type { ActivityOffer, CitySuggestion, RankingMode, TripCreate, TripStored, TransportMode } from "./types";

const defaultModes: TransportMode[] = ["avia", "train", "bus", "car", "taxi"];
const rankingModes: RankingMode[] = ["balanced", "cheapest", "fastest", "comfort"];
const RouteMap = lazy(() => import("./RouteMap"));
const tripDraftStorageKey = "tripplanner_tma_state_v2";
const resultCacheVersion = 4;

type StoredTripState = {
  lang?: Lang;
  route?: CitySuggestion[];
  dateStart?: string;
  dateEnd?: string;
  budget?: number;
  travelersCount?: number;
  ranking?: RankingMode;
  modes?: TransportMode[];
  stays?: Record<string, number>;
  trip?: TripStored | null;
  activityQuantities?: Record<string, number>;
  resultCacheVersion?: number;
};

function todayPlus(days: number): string {
  const date = new Date();
  date.setDate(date.getDate() + days);
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

function haptic(type: "error" | "success" | "warning" | "light") {
  const telegram = window.Telegram?.WebApp;
  if (!telegram?.initData) return;
  if (type === "light") {
    telegram.HapticFeedback?.impactOccurred("light");
    return;
  }
  telegram.HapticFeedback?.notificationOccurred(type);
}

function openExternalLink(url: string) {
  if (!url) return;
  let parsed: URL;
  try {
    parsed = new URL(url);
  } catch {
    return;
  }
  if (!["https:", "http:"].includes(parsed.protocol)) return;
  const telegram = window.Telegram?.WebApp;
  if (telegram?.initData && telegram.openLink) {
    telegram.openLink(parsed.toString(), { try_instant_view: false });
    return;
  }
  window.open(parsed.toString(), "_blank", "noopener,noreferrer");
}

function SourceLink({ href, label }: { href: string; label: string }) {
  return (
    <button className="external-link" type="button" onClick={() => openExternalLink(href)}>
      {label}
      <ExternalLink size={12} />
    </button>
  );
}

function formatDateTime(value: string, lang: Lang, timeZone: string) {
  return new Intl.DateTimeFormat(lang === "ru" ? "ru-RU" : "en-GB", {
    timeZone,
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

function readStoredTripState(): StoredTripState {
  try {
    const stored = JSON.parse(localStorage.getItem(tripDraftStorageKey) ?? "{}") as StoredTripState;
    if (!stored || typeof stored !== "object") return {};
    if (stored.lang !== "en") stored.lang = "ru";
    if (!Array.isArray(stored.route) || stored.route.some(city => !city || !Number.isFinite(city.lat) || !Number.isFinite(city.lon))) stored.route = [];
    if (!Array.isArray(stored.modes) || !stored.modes.every(mode => defaultModes.includes(mode))) stored.modes = defaultModes;
    if (stored.trip?.result && stored.resultCacheVersion !== resultCacheVersion) {
      return { ...stored, trip: null, activityQuantities: {} };
    }
    return stored;
  } catch {
    return {};
  }
}

function tripKey(trip: TripCreate) {
  return JSON.stringify([
    trip.cities.map(city => city.city_id), trip.date_start, trip.date_end,
    trip.stays.map(stay => [stay.city_id, stay.nights]), trip.travelers_count,
    trip.budget.amount, trip.preferences.ranking, trip.preferences.transport_modes,
  ]);
}

function TripPlannerApp() {
  const storedState = useMemo(readStoredTripState, []);
  const [lang, setLang] = useState<Lang>(storedState.lang ?? "ru");
  const t = labels[lang];
  const [route, setRoute] = useState<CitySuggestion[]>(storedState.route ?? []);
  const [activeQuery, setActiveQuery] = useState("");
  const [dateStart, setDateStart] = useState(storedState.dateStart ?? todayPlus(30));
  const [dateEnd, setDateEnd] = useState(storedState.dateEnd ?? todayPlus(39));
  const [budget, setBudget] = useState(storedState.budget ?? 120000);
  const [travelersCount, setTravelersCount] = useState(storedState.travelersCount ?? 1);
  const [ranking, setRanking] = useState<RankingMode>(storedState.ranking ?? "balanced");
  const [modes, setModes] = useState(storedState.modes ?? defaultModes);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [stays, setStays] = useState<Record<string, number>>(storedState.stays ?? {});
  const [trip, setTrip] = useState<TripStored | null>(storedState.trip ?? null);
  const [activeTripId, setActiveTripId] = useState<string>();
  const [expandedSegments, setExpandedSegments] = useState<Set<string>>(new Set());
  const [expandedStayCities, setExpandedStayCities] = useState<Set<string>>(new Set());
  const [activityQuantities, setActivityQuantities] = useState<Record<string, number>>(storedState.activityQuantities ?? {});
  useEffect(() => {
    document.documentElement.lang = lang;
    try {
      localStorage.setItem(
        tripDraftStorageKey,
        JSON.stringify({ lang, route, dateStart, dateEnd, budget, travelersCount, ranking, modes, stays, trip, activityQuantities, resultCacheVersion }),
      );
    } catch {
      // Storage may be disabled in an embedded browser.
    }
  }, [activityQuantities, budget, dateEnd, dateStart, lang, ranking, modes, route, stays, travelersCount, trip]);

  const [cityQuery, setCityQuery] = useState("");
  useEffect(() => {
    const timer = window.setTimeout(() => setCityQuery(activeQuery.trim()), 250);
    return () => window.clearTimeout(timer);
  }, [activeQuery]);

  const suggestions = useQuery({
    queryKey: ["suggest", cityQuery],
    queryFn: ({ signal }) => suggestCities(cityQuery, signal),
    enabled: cityQuery.length >= 2 && cityQuery === activeQuery.trim(),
    staleTime: 60_000,
    retry: false,
  });

  const payload = useMemo<TripCreate | null>(() => {
    if (route.length < 2) return null;
    return {
      cities: route.map((city) => ({ city_id: city.city_id })),
      date_start: dateStart,
      date_end: dateEnd,
      stays: route.slice(1).map((city, index) => ({ city_id: city.city_id, nights: stays[String(index + 1)] ?? 2 })),
      travelers_count: travelersCount,
      budget: { amount: budget, currency: "RUB" },
      preferences: { transport_modes: modes, ranking, max_transfers: 2 },
    };
  }, [budget, dateEnd, dateStart, modes, ranking, route, stays, travelersCount]);

  const tripDays = (Date.parse(dateEnd) - Date.parse(dateStart)) / 86_400_000;
  const validation = !payload ? t.needCities
    : route.some((city, i) => i > 0 && city.city_id === route[i - 1].city_id) ? t.repeatedCity
    : !Number.isFinite(tripDays) || dateStart < todayPlus(0) || tripDays < 1 || tripDays > 60 ? t.invalidDates
    : !Number.isSafeInteger(budget) || budget <= 0 ? t.invalidBudget
    : payload.stays.some(({ nights }) => !Number.isInteger(nights) || nights < 0 || nights > 60) ? t.invalidNights
    : payload.stays.reduce((sum, { nights }) => sum + nights, route.length - 1) > tripDays ? t.shortTrip
    : !modes.length ? t.needMode
    : "";

  const planning = useMutation({
    mutationFn: async () => {
      if (!payload || validation) throw new Error(validation || t.needCities);
      const created = await createTrip(payload);
      setActiveTripId(created.trip_id);
      const planned = await planTrip(created.trip_id);
      if (!planned.result) throw new Error(t.noResult);
      setActivityQuantities({});
      setExpandedSegments(new Set());
      setExpandedStayCities(new Set());
      setTrip(planned);
      haptic("success");
      return planned;
    },
    onError: () => haptic("error"),
    onSettled: () => setActiveTripId(undefined),
  });

  const planningEvents = useQuery({
    queryKey: ["trip-events", activeTripId],
    queryFn: () => getTripEvents(activeTripId!),
    enabled: Boolean(activeTripId),
    refetchInterval: 1500,
    retry: false,
    staleTime: 300,
  });

  const addCity = (city: CitySuggestion) => {
    if (route.length >= 5 || route.at(-1)?.city_id === city.city_id) return;
    setRoute((items) => [...items, city]);
    setStays((items) => ({ ...items, [String(route.length)]: items[String(route.length)] ?? 2 }));
    setActiveQuery("");
    haptic("light");
  };

  const removeCity = (position: number) => {
    setRoute((items) => items.filter((_, index) => index !== position));
    setStays((items) => {
      const next: Record<string, number> = {};
      Object.entries(items).forEach(([key, value]) => {
        const index = Number(key);
        if (Number.isNaN(index) || index === position) return;
        next[String(index > position ? index - 1 : index)] = value;
      });
      return next;
    });
  };

  const result = !planning.isPending && !validation && trip?.result && trip.request && payload
    && tripKey(payload) === tripKey(trip.request) ? trip.result : null;
  const allActivities = Object.values(result?.activity_offers ?? {}).flat();
  const selectedActivities = allActivities.filter((activity) => (activityQuantities[activity.offer_id] ?? 0) > 0);
  const selectedActivityCount = selectedActivities.reduce((sum, activity) => sum + (activityQuantities[activity.offer_id] ?? 0), 0);
  const selectedActivitiesTotal = selectedActivities.reduce(
    (sum, activity) => sum + activity.price_amount * travelersCount * (activityQuantities[activity.offer_id] ?? 0),
    0,
  );
  const finalTotal = (result?.budget_summary.total_planned ?? 0) + selectedActivitiesTotal;

  const toggleSetItem = (value: string, setter: (next: Set<string>) => void, source: Set<string>) => {
    const next = new Set(source);
    if (next.has(value)) next.delete(value);
    else next.add(value);
    setter(next);
  };

  const changeActivityQuantity = (activity: ActivityOffer, delta: number) => {
    setActivityQuantities((items) => {
      const nextValue = Math.max(0, (items[activity.offer_id] ?? 0) + delta);
      const next = { ...items, [activity.offer_id]: nextValue };
      if (nextValue === 0) delete next[activity.offer_id];
      return next;
    });
  };

  const activeRankingIndex = Math.max(0, rankingModes.indexOf(ranking));
  const hasCustomFilters = modes.length < defaultModes.length;

  return (
    <main
      className="app-shell"
      onPointerMove={(event) => {
        const x = Math.round((event.clientX / Math.max(window.innerWidth, 1)) * 100);
        const y = Math.round((event.clientY / Math.max(window.innerHeight, 1)) * 100);
        document.documentElement.style.setProperty("--pointer-x", `${x}%`);
        document.documentElement.style.setProperty("--pointer-y", `${y}%`);
      }}
    >
      <header className="topbar">
        <div>
          <p className="eyebrow">{t.appMode}</p>
          <div className="brand"><span className="brand-mark"><Route size={20} /></span>TripPlanner<span className="brand-accent">.AI</span></div>
        </div>
        <div className="topbar-actions">
          <button className="language-button" aria-label={lang === "ru" ? "Switch to English" : "Переключить на русский"} onClick={() => setLang((current) => (current === "ru" ? "en" : "ru"))}>
            <Globe2 size={15} />
            {lang === "ru" ? "EN" : "RU"}
          </button>
          <button
            className={`icon-button ${filtersOpen ? "is-open" : ""} ${hasCustomFilters ? "has-active-filters" : ""}`}
            aria-label={t.filters}
            aria-expanded={filtersOpen}
            aria-controls="transport-filters"
            onClick={() => setFiltersOpen(open => !open)}
          >
            <Filter size={17} />
          </button>
        </div>
      </header>

      <section className="trip-hero">
        <h1>{t.heroTitle}</h1>
        <p>{t.heroDescription}</p>
      </section>

      <fieldset className="planner-fields" disabled={planning.isPending} aria-label={t.heroTitle}>
      <section className="panel filter-panel" id="transport-filters" hidden={!filtersOpen}>
        <div className="section-title"><Filter size={18} /><h2>{t.filters}</h2><span>{modes.length}/{defaultModes.length}</span></div>
        <div className="transport-options">
          {defaultModes.map(mode => (
            <label key={mode} className={modes.includes(mode) ? "is-checked" : ""}>
              <input type="checkbox" checked={modes.includes(mode)} onChange={() => setModes(current =>
                defaultModes.filter(item => item === mode ? !current.includes(item) : current.includes(item)),
              )} />
              {modeLabels[lang][mode]}
            </label>
          ))}
        </div>
      </section>
      <div className="planner-layout">
      <section className="panel route-panel">
        <div className="section-title">
          <Route size={18} />
          <h2>{t.route}</h2>
          <span>{route.length}/5</span>
        </div>

        {route.length ? (
          <Suspense fallback={<div className="route-map map-placeholder" role="status">{t.loadingMap}</div>}>
            <RouteMap cities={route} emptyText={t.mapEmpty} />
          </Suspense>
        ) : (
          <div className="route-map map-placeholder" data-testid="route-map">
            <MapPin size={24} aria-hidden="true" />
            <p>{t.mapEmpty}</p>
          </div>
        )}

        <div className="route-list">
          {route.map((city, index) => (
            <div className="route-chip" key={`${city.city_id}-${index}`}>
              <MapPin size={15} />
              <span>{index + 1}. {city.name}</span>
              <button aria-label={`${t.remove} ${city.name}`} onClick={() => removeCity(index)}>
                <X size={14} />
              </button>
            </div>
          ))}
        </div>

        <label className="field">
          <span>{t.addCity}</span>
          <div className="input-row">
            <Plus size={17} />
            <input value={activeQuery} disabled={route.length >= 5} autoComplete="off" maxLength={100} onChange={(event) => setActiveQuery(event.target.value)} placeholder={t.cityPlaceholder} data-testid="city-input" />
          </div>
        </label>

        {activeQuery.trim().length >= 2 && (
          <div className="suggestions" data-testid="city-suggestions">
            {(cityQuery === activeQuery.trim() ? suggestions.data ?? [] : []).map((city) => (
              <button key={city.city_id} disabled={route.at(-1)?.city_id === city.city_id} onClick={() => addCity(city)}>
                <strong>{city.name}</strong>
                <span>{city.region === city.country || city.region.startsWith(`${city.country} · `) ? city.country : `${city.region}, ${city.country}`}</span>
              </button>
            ))}
            {(suggestions.isFetching || cityQuery !== activeQuery.trim()) && <div className="suggestion-state" role="status">{t.searchingCities}</div>}
            {cityQuery === activeQuery.trim() && suggestions.isSuccess && suggestions.data.length === 0 && <div className="suggestion-state">{t.noCities}</div>}
            {cityQuery === activeQuery.trim() && suggestions.isError && <div className="suggestion-state" role="alert">{suggestions.error.message}</div>}
          </div>
        )}
      </section>

      <section className="panel">
        <div className="section-title">
          <CalendarDays size={18} />
          <h2>{t.datesBudget}</h2>
        </div>
        <div className="grid-two">
          <label className="field">
            <span>{t.start}</span>
            <input type="date" min={todayPlus(0)} value={dateStart} onChange={(event) => setDateStart(event.target.value)} />
          </label>
          <label className="field">
            <span>{t.finish}</span>
            <input type="date" min={dateStart} value={dateEnd} onChange={(event) => setDateEnd(event.target.value)} />
          </label>
        </div>
        <label className="field">
          <span>{t.budget}</span>
          <div className="input-row">
            <WalletCards size={17} />
            <input type="number" min={1} value={budget} onChange={(event) => setBudget(Number(event.target.value))} />
          </div>
        </label>
        <div className="field">
          <span>{t.travelers}</span>
          <div className="stepper-row">
            <button type="button" aria-label={`${t.decrease}: ${t.travelers}`} disabled={travelersCount <= 1} onClick={() => setTravelersCount((value) => Math.max(1, value - 1))}>−</button>
            <div>
              <Users size={17} />
              <strong>{travelersCount}</strong>
            </div>
            <button type="button" aria-label={`${t.increase}: ${t.travelers}`} disabled={travelersCount >= 12} onClick={() => setTravelersCount((value) => Math.min(12, value + 1))}>+</button>
          </div>
        </div>
        <div className="stay-grid">
          {route.slice(1).map((city, index) => (
            <label className="field compact" key={`${city.city_id}-${index + 1}`}>
              <span>{t.nights}: {city.name}</span>
              <input type="number" min={0} max={60} value={stays[String(index + 1)] ?? 2} onChange={(event) => setStays((items) => ({ ...items, [String(index + 1)]: Number(event.target.value) }))} />
            </label>
          ))}
        </div>
        <div className="segmented" style={{ "--active-index": activeRankingIndex } as React.CSSProperties}>
          <span className="segmented-glider" aria-hidden="true" />
          {rankingModes.map((mode) => (
            <button type="button" className={ranking === mode ? "active" : ""} aria-pressed={ranking === mode} key={mode} onClick={() => setRanking(mode)}>
              {rankingLabels[lang][mode]}
            </button>
          ))}
        </div>
      </section>
      </div>
      </fieldset>

      {validation && <p className="form-note" id="trip-validation" role="status">{validation}</p>}
      <button className="primary-action" aria-describedby={validation ? "trip-validation" : undefined} disabled={Boolean(validation) || planning.isPending} onClick={() => planning.mutate()}>
        <Sparkles size={18} />
        {planning.isPending ? t.planning : t.plan}
      </button>

      {planning.isPending && (
        <section className="planning-progress" role="status" aria-live="polite">
          <div className="planning-spinner" aria-hidden="true" />
          <div>
            <strong>{lang === "ru" ? "Идет планирование" : "Planning in progress"}</strong>
            <span>{(lang === "ru" ? planningEvents.data?.current_step?.label : null) ?? t.planningHint}</span>
          </div>
        </section>
      )}

      {planning.error && <p className="error-text" role="alert">{planning.error.message}</p>}

      {result && (
        <section className="results">
          <div className="result-summary">
            <h2>{result.status === "degraded" ? t.partialPlan : t.ready}</h2>
            <p>{result.explanation}</p>
            <div className="budget-card">
              <span>{t.plannedTotal}</span>
              <strong>{result.budget_summary.total_planned.toLocaleString("ru-RU")} {result.budget_summary.currency}</strong>
            </div>
            {result.warnings.length > 0 && <ul className="result-notes">{result.warnings.map((warning, index) => <li key={index}>{warning}</li>)}</ul>}
          </div>

          {result.segments.map((segment) => (
            <article className="panel" key={segment.segment_id}>
              <div className="section-title">
                <h3>{segment.from_city.name} → {segment.to_city.name}</h3>
                <span>{t.top} {Math.min(7, result.transport_offers[segment.segment_id]?.length ?? 0)}</span>
              </div>
              {!result.transport_offers[segment.segment_id]?.length && <p className="form-note">{t.noTickets}</p>}
              <div className="cards-row">
                {((result.transport_offers[segment.segment_id] ?? []).slice(0, expandedSegments.has(segment.segment_id) ? undefined : 7)).map((offer) => (
                  <div className="offer-card" key={offer.offer_id}>
                    <strong>{offer.title}</strong>
                    <span>{modeLabels[lang][offer.mode]} · {Math.floor(offer.duration_minutes / 60)} {t.hours} {offer.duration_minutes % 60} {t.minutes} · {offer.transfers} {t.transfers}</span>
                    <span>{formatDateTime(offer.departure_at, lang, segment.from_city.timezone)} → {formatDateTime(offer.arrival_at, lang, segment.to_city.timezone)}</span>
                    <b>{offer.price_amount.toLocaleString("ru-RU")} {offer.currency}</b>
                    <em>{statusLabels[lang][offer.availability_status]} · {offer.provider}</em>
                    <SourceLink href={offer.source_url} label={t.link} />
                  </div>
                ))}
              </div>
              {(result.transport_offers[segment.segment_id]?.length ?? 0) > 7 && (
                <button className="secondary-action" onClick={() => toggleSetItem(segment.segment_id, setExpandedSegments, expandedSegments)}>
                  {expandedSegments.has(segment.segment_id) ? t.collapse : `${t.showAllTickets}: ${result.transport_offers[segment.segment_id]?.length ?? 0}`}
                </button>
              )}
            </article>
          ))}

          {Object.entries(result.stay_offers).map(([cityId, offers]) => (
            <article className="panel" key={cityId}>
              <div className="section-title">
                <h3>{t.stays}{offers.length ? ` · ${result.cities.find(city => city.city_id === offers[0].city_id)?.name ?? ""}` : ""}</h3>
                <span>{Math.min(7, offers.length)} {t.places}</span>
              </div>
              <div className="cards-row">
                {offers.slice(0, expandedStayCities.has(cityId) ? undefined : 7).map((offer) => (
                  <div className="offer-card stay" key={offer.offer_id}>
                    <strong>{offer.name}</strong>
                    <span>{t.rating} {offer.rating ?? (lang === "ru" ? "нет" : "n/a")} · {offer.provider}</span>
                    <b>{offer.price_amount.toLocaleString("ru-RU")} {offer.currency}</b>
                    <em>{statusLabels[lang][offer.availability_status]}</em>
                    <SourceLink href={offer.source_url} label={t.link} />
                  </div>
                ))}
              </div>
              {offers.length > 7 && (
                <button className="secondary-action" onClick={() => toggleSetItem(cityId, setExpandedStayCities, expandedStayCities)}>
                  {expandedStayCities.has(cityId) ? t.collapse : `${t.showAllStays}: ${offers.length}`}
                </button>
              )}
            </article>
          ))}

          {(["attraction", "food"] as const).map((category) => {
            const categoryOffers = allActivities.filter((activity) => activity.category === category);
            if (categoryOffers.length === 0) return null;
            return (
              <article className="panel" key={category}>
                <div className="section-title">
                  <h3>{category === "attraction" ? t.attractions : t.food}</h3>
                  <span>{categoryOffers.length}</span>
                </div>
                <div className="cards-row">
                  {categoryOffers.map((activity) => {
                    const quantity = activityQuantities[activity.offer_id] ?? 0;
                    const isSelected = quantity > 0;
                    return (
                      <div className={`offer-card activity ${isSelected ? "selected" : ""}`} key={activity.offer_id}>
                        <strong>{activity.name}</strong>
                        <span>{activity.description}</span>
                        <b>{(activity.price_amount * travelersCount).toLocaleString("ru-RU")} {activity.currency}</b>
                        <em>{t.rating} {activity.rating ?? "нет"} · {activity.provider}</em>
                        <div className="activity-stepper" aria-label={`${t.quantity}: ${activity.name}`}>
                          <button type="button" aria-label={`${t.decrease}: ${activity.name}`} disabled={!quantity} onClick={() => changeActivityQuantity(activity, -1)}>−</button>
                          <strong>{quantity}</strong>
                          <button type="button" aria-label={`${t.increase}: ${activity.name}`} onClick={() => changeActivityQuantity(activity, 1)}>+</button>
                        </div>
                        <SourceLink href={activity.source_url} label={t.link} />
                      </div>
                    );
                  })}
                </div>
              </article>
            );
          })}

          <section className="panel final-plan">
            <div className="section-title">
              <h3>{t.finalPlan}</h3>
              <span>{selectedActivityCount}</span>
            </div>
            <div className="budget-card">
              <span>{t.finalTotal}</span>
              <strong>{finalTotal.toLocaleString("ru-RU")} RUB</strong>
            </div>
            <ol>
              {result.cities.map((city, index) => (
                <li key={`${city.city_id}-${index}`}>{city.name}</li>
              ))}
              {selectedActivities.map((activity) => (
                <li key={activity.offer_id}>
                  {activity.name} x{activityQuantities[activity.offer_id] ?? 0}: {(activity.price_amount * travelersCount * (activityQuantities[activity.offer_id] ?? 0)).toLocaleString("ru-RU")} RUB
                </li>
              ))}
            </ol>
          </section>
        </section>
      )}
    </main>
  );
}

const AdminHealthPage = lazy(() => import("./AdminHealthPage"));

export function App() {
  if (window.location.pathname.startsWith("/admin/health")) {
    return <Suspense fallback={<main className="app-shell" role="status">Загрузка…</main>}><AdminHealthPage /></Suspense>;
  }
  return <TripPlannerApp />;
}
