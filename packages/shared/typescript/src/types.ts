export type TransportMode = "avia" | "train" | "suburban" | "bus" | "car" | "taxi" | "mixed";
export type AvailabilityStatus = "confirmed" | "cached" | "estimated" | "unavailable";
export type ActivityCategory = "attraction" | "food";
export type PlanningStatus = "draft" | "queued" | "running" | "completed" | "degraded" | "failed";
export type RankingMode = "balanced" | "cheapest" | "fastest" | "comfort";

export interface Budget {
  amount: number;
  currency: "RUB";
}

export interface CityInput {
  city_id: string;
}

export interface StayInput {
  city_id: string;
  nights: number;
}

export interface Preferences {
  transport_modes: TransportMode[];
  ranking: RankingMode;
  max_transfers: number;
}

export interface TripCreate {
  cities: CityInput[];
  date_start: string;
  date_end: string;
  stays: StayInput[];
  travelers_count: number;
  budget: Budget;
  preferences: Preferences;
}

export interface City {
  city_id: string;
  name: string;
  country: string;
  region: string;
  lat: number;
  lon: number;
  timezone: string;
  aliases: string[];
  popularity_score: number;
}

export interface CitySuggestion extends City {
  score: number;
}

export interface TripSegment {
  segment_id: string;
  from_city: City;
  to_city: City;
  position: number;
  date_window_start: string;
  date_window_end: string;
}

export interface ProviderStatus {
  provider: string;
  ok: boolean;
  status: "ok" | "degraded" | "unavailable";
  latency_ms: number;
  message?: string | null;
  checked_at: string;
}

export interface BackendHealth {
  status: string;
  env: string;
  backend: {
    ok: boolean;
    service: string;
  };
  providers: {
    ok: boolean;
    items: ProviderStatus[];
  };
  llmops: {
    openrouter: {
      ok: boolean;
      status: "configured" | "missing_key" | string;
      model: string;
      fallback_models?: string[];
      probe_endpoint: string;
      env_var?: string;
      env_source?: string;
    };
    ollama?: {
      ok: boolean;
      status: "configured" | "missing_key" | string;
      model: string;
      env_var?: string;
    };
    langsmith?: {
      ok: boolean;
      status: "configured" | "missing_key" | string;
      project: string;
      env_var?: string;
    };
  };
  observability?: {
    grafana: {
      name: string;
      url: string;
      health_url: string;
      ok: boolean;
      status: "ok" | "unavailable" | string;
      status_code?: number;
      message?: string;
    };
    prometheus: {
      name: string;
      url: string;
      health_url: string;
      ok: boolean;
      status: "ok" | "unavailable" | string;
      status_code?: number;
      message?: string;
    };
    metrics: {
      url: string;
      ok: boolean;
      status: "ok" | string;
    };
  };
  links: {
    grafana: string;
    grafana_llmops_dashboard?: string;
    prometheus: string;
    prometheus_metrics: string;
  };
  admin: {
    user: string;
  };
}

export interface AdminLoginResponse {
  token: string;
  token_type: "bearer";
  username: string;
}

export interface AgentLogItem {
  ts: string;
  agent: string;
  event: string;
  status: string;
  trace_id?: string | null;
  trip_id?: string | null;
  [key: string]: unknown;
}

export interface AdminMetricsSummary {
  agent_latency_ms: {
    p50: number;
    p95: number;
    p99: number;
    samples: number;
  };
  llm_latency_ms: {
    p50: number;
    p95: number;
    p99: number;
    samples: number;
  };
  retry_events: {
    total: number;
    recent: AgentLogItem[];
  };
  hallucination_blocks: {
    total: number;
    recent: AgentLogItem[];
  };
  charts?: {
    agent_latency_ms: Array<{ label: string; value: number; status: string }>;
    llm_latency_ms: Array<{ label: string; value: number; status: string }>;
    retries: Array<{ label: string; value: number }>;
    hallucinations: Array<{ label: string; value: number }>;
  };
  recent_agent_logs: AgentLogItem[];
  links: {
    grafana: string;
    grafana_llmops_dashboard?: string;
    prometheus: string;
    prometheus_metrics: string;
  };
}

export interface TransportOffer {
  offer_id: string;
  segment_id: string;
  provider: string;
  mode: TransportMode;
  title: string;
  price_amount: number;
  currency: string;
  departure_at: string;
  arrival_at: string;
  duration_minutes: number;
  transfers: number;
  source_url: string;
  availability_status: AvailabilityStatus;
  confidence: number;
  rank_score: number;
  reasons: string[];
  fetched_at: string;
}

export interface StayOffer {
  offer_id: string;
  city_id: string;
  provider: string;
  name: string;
  price_amount: number;
  currency: string;
  rating?: number | null;
  lat?: number | null;
  lon?: number | null;
  source_url: string;
  availability_status: AvailabilityStatus;
  confidence: number;
  rank_score: number;
  reasons: string[];
  fetched_at: string;
}

export interface ActivityOffer {
  offer_id: string;
  city_id: string;
  provider: string;
  category: ActivityCategory;
  name: string;
  description: string;
  price_amount: number;
  currency: string;
  rating?: number | null;
  lat?: number | null;
  lon?: number | null;
  source_url: string;
  availability_status: AvailabilityStatus;
  confidence: number;
  reasons: string[];
  fetched_at: string;
}

export interface BudgetSummary {
  transport_total: number;
  stay_total: number;
  reserve_amount: number;
  estimated_local_transfer_total: number;
  total_planned: number;
  unallocated: number;
  currency: string;
  warnings: string[];
}

export interface TripResult {
  trip_id: string;
  status: PlanningStatus;
  cities: City[];
  segments: TripSegment[];
  transport_offers: Record<string, TransportOffer[]>;
  stay_offers: Record<string, StayOffer[]>;
  activity_offers: Record<string, ActivityOffer[]>;
  budget_summary: BudgetSummary;
  provider_statuses: ProviderStatus[];
  warnings: string[];
  explanation: string;
  map_points: City[];
  generated_at: string;
}

export interface TripStored {
  trip_id: string;
  status: PlanningStatus;
  request: TripCreate;
  result?: TripResult | null;
  created_at: string;
  updated_at: string;
}
