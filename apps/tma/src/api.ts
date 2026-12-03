import type { AdminLoginResponse, AdminMetricsSummary, AgentLogItem, BackendHealth, CitySuggestion, TripCreate, TripStored } from "./types";
import { retrieveRawInitData } from "@tma.js/sdk-react";

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/+$/, "");

export class ApiError extends Error {
  constructor(readonly status: number, message: string) {
    super(message);
  }
}

export function apiUrl(path: string): string {
  if (/^https?:\/\//.test(path)) return path;
  const normalized = path.startsWith("/") ? path : `/${path}`;
  if (API_BASE_URL) return `${API_BASE_URL}${normalized}`;
  return normalized;
}

function normalizeQuery(value: string): string {
  return value.trim().toLowerCase().replaceAll("ё", "е").replace(/[\s-]+/g, " ");
}

const cyrillicToLatin: Record<string, string> = {
  а: "a",
  б: "b",
  в: "v",
  г: "g",
  д: "d",
  е: "e",
  ж: "zh",
  з: "z",
  и: "i",
  й: "y",
  к: "k",
  л: "l",
  м: "m",
  н: "n",
  о: "o",
  п: "p",
  р: "r",
  с: "s",
  т: "t",
  у: "u",
  ф: "f",
  х: "h",
  ц: "ts",
  ч: "ch",
  ш: "sh",
  щ: "sch",
  ы: "y",
  э: "e",
  ю: "yu",
  я: "ya",
  ь: "",
  ъ: "",
};

function transliterateQuery(value: string): string {
  return normalizeQuery(value).split("").map((char) => cyrillicToLatin[char] ?? char).join("");
}

function queryVariants(value: string): string[] {
  return Array.from(new Set([normalizeQuery(value), transliterateQuery(value)].filter(Boolean)));
}

async function fallbackSuggestCities(query: string): Promise<CitySuggestion[]> {
  const normalized = normalizeQuery(query);
  if (normalized.length < 2) return [];
  const queries = queryVariants(normalized);
  const { fallbackCities } = await import("./cityCatalog");
  return fallbackCities.map((city) => {
    let matchScore = 0;
    [city.name, ...city.aliases].forEach((name, index) => {
      const candidates = queryVariants(name);
      const isAlias = index > 0;
      if (candidates.some((candidate) => queries.some((queryValue) => candidate.startsWith(queryValue)))) {
        matchScore = Math.max(matchScore, isAlias ? 0.96 : 0.9);
      } else if (candidates.some((candidate) => queries.some((queryValue) => candidate.includes(queryValue)))) {
        matchScore = Math.max(matchScore, isAlias ? 0.78 : 0.7);
      }
    });
    if (matchScore === 0) return null;
    return { ...city, score: (matchScore * 0.75) + (city.popularity_score * 0.25) };
  })
    .filter((city): city is CitySuggestion => city !== null)
    .sort((a, b) => b.score - a.score)
    .slice(0, 30);
}

function telegramInitData(): string {
  try {
    return retrieveRawInitData() ?? window.Telegram?.WebApp?.initData ?? "";
  } catch {
    return window.Telegram?.WebApp?.initData ?? "";
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(apiUrl(path), {
    ...options,
    headers: {
      "Content-Type": "application/json",
      "X-Telegram-Init-Data": telegramInitData(),
      ...(options.headers ?? {}),
    },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = body?.detail;
    const message = typeof detail === "string" ? detail : detail?.[0]?.msg;
    throw new ApiError(response.status, message || `HTTP ${response.status}`);
  }
  return response.json() as Promise<T>;
}

function adminHeaders(adminToken: string): Record<string, string> {
  return adminToken ? { Authorization: `Bearer ${adminToken}` } : {};
}

export async function suggestCities(query: string, signal?: AbortSignal): Promise<CitySuggestion[]> {
  if (query.trim().length < 2) return [];
  try {
    const data = await request<{ items: CitySuggestion[] }>(`/api/geo/suggest?q=${encodeURIComponent(query)}&limit=30`, { signal });
    return data.items;
  } catch (error) {
    if (signal?.aborted || (error instanceof ApiError && error.status < 500)) throw error;
    return fallbackSuggestCities(query);
  }
}

export async function adminLogin(username: string, password: string): Promise<AdminLoginResponse> {
  return request<AdminLoginResponse>("/api/admin/login", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
}

export async function getBackendHealth(adminToken = ""): Promise<BackendHealth> {
  return request<BackendHealth>("/api/admin/health", {
    headers: adminHeaders(adminToken),
  });
}

export async function getAdminMetrics(adminToken = ""): Promise<AdminMetricsSummary> {
  return request<AdminMetricsSummary>("/api/admin/metrics-summary", {
    headers: adminHeaders(adminToken),
  });
}

export async function getAgentLogs(adminToken = ""): Promise<AgentLogItem[]> {
  const data = await request<{ items: AgentLogItem[] }>("/api/admin/agent-logs", {
    headers: adminHeaders(adminToken),
  });
  return data.items;
}

export async function createTrip(payload: TripCreate): Promise<TripStored> {
  return request<TripStored>("/api/trips", {
    method: "POST",
    headers: { "Idempotency-Key": crypto.randomUUID() },
    body: JSON.stringify(payload),
  });
}

export async function planTrip(tripId: string): Promise<TripStored> {
  return request<TripStored>(`/api/trips/${tripId}/plan`, {
    method: "POST",
  });
}

export type TripPlanningEvents = {
  trip_id: string;
  status: string;
  trace_id?: string;
  current_step?: {
    ts?: string;
    agent?: string;
    event?: string;
    status?: string;
    label?: string;
  };
  agent_events: Array<{
    ts?: string;
    agent?: string;
    event?: string;
    status?: string;
    label?: string;
  }>;
};

export async function getTripEvents(tripId: string): Promise<TripPlanningEvents> {
  return request<TripPlanningEvents>(`/api/trips/${tripId}/events`);
}

export async function runOpenRouterProbe(model: string, prompt: string, adminToken = "", retries = 1): Promise<Record<string, unknown>> {
  return request<Record<string, unknown>>("/api/llmops/openrouter/test", {
    method: "POST",
    headers: adminHeaders(adminToken),
    body: JSON.stringify({ model, prompt, retries }),
  });
}

declare global {
  interface Window {
    Telegram?: {
      WebApp?: {
        initData?: string;
        ready?: () => void;
        expand?: () => void;
        openLink?: (url: string, options?: { try_instant_view?: boolean }) => void;
        MainButton?: {
          setText: (text: string) => void;
          show: () => void;
          hide: () => void;
          onClick: (handler: () => void) => void;
        };
        HapticFeedback?: {
          notificationOccurred: (type: "error" | "success" | "warning") => void;
          impactOccurred: (style: "light" | "medium" | "heavy") => void;
        };
      };
    };
  }
}
