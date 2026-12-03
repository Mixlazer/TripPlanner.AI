import { useMutation, useQuery } from "@tanstack/react-query";
import { Activity, BarChart3, ExternalLink, KeyRound } from "lucide-react";
import { useEffect, useState } from "react";
import { ApiError, adminLogin, apiUrl, getAdminMetrics, getAgentLogs, getBackendHealth, runOpenRouterProbe } from "./api";
import { labels } from "./i18n";

export default function AdminHealthPage() {
  const t = labels.ru;
  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("");
  const [adminToken, setAdminToken] = useState(sessionStorage.getItem("tripplanner_admin_token") ?? "");
  const [openRouterModel, setOpenRouterModel] = useState("");
  const [probePrompt, setProbePrompt] = useState("Проверь многоагентный контур TripPlanner.AI: гео, транспорт, проживание, активности, бюджет.");
  const [probeRetries, setProbeRetries] = useState(1);

  const login = useMutation({
    mutationFn: () => adminLogin(username, password),
    onSuccess: (data) => {
      sessionStorage.setItem("tripplanner_admin_token", data.token);
      setAdminToken(data.token);
      setPassword("");
    },
  });

  const backendHealth = useQuery({
    queryKey: ["backend-health", adminToken],
    queryFn: () => getBackendHealth(adminToken),
    refetchInterval: 30_000,
    staleTime: 10_000,
    enabled: Boolean(adminToken),
    retry: false,
  });

  const adminMetrics = useQuery({
    queryKey: ["admin-metrics", adminToken],
    queryFn: () => getAdminMetrics(adminToken),
    refetchInterval: 2_000,
    staleTime: 1_000,
    enabled: Boolean(adminToken),
    retry: false,
  });

  const agentLogs = useQuery({
    queryKey: ["agent-logs", adminToken],
    queryFn: () => getAgentLogs(adminToken),
    refetchInterval: 2_000,
    staleTime: 1_000,
    enabled: Boolean(adminToken),
    retry: false,
  });

  const llmProbe = useMutation({
    mutationFn: () => runOpenRouterProbe(openRouterModel, probePrompt, adminToken, probeRetries),
  });

  const sessionExpired = [backendHealth.error, adminMetrics.error, agentLogs.error, llmProbe.error].some(
    error => error instanceof ApiError && error.status === 403,
  );
  useEffect(() => {
    if (sessionExpired) {
      sessionStorage.removeItem("tripplanner_admin_token");
      setAdminToken("");
    }
  }, [sessionExpired]);

  const metrics = adminMetrics.data;

  if (!adminToken) {
    return (
      <main className="app-shell admin-shell">
        <header className="topbar">
          <div>
            <p className="eyebrow">Админ-панель</p>
            <h1>Вход</h1>
          </div>
          <KeyRound size={22} />
        </header>

        <form className="panel llmops-panel" onSubmit={(event) => {
          event.preventDefault();
          login.mutate();
        }}>
          <label className="field">
            <span>Логин</span>
            <input value={username} autoComplete="username" required onChange={(event) => setUsername(event.target.value)} />
          </label>
          <label className="field">
            <span>Пароль</span>
            <input type="password" autoComplete="current-password" required value={password} onChange={(event) => setPassword(event.target.value)} />
          </label>
          <button className="primary-action static-action" type="submit" disabled={login.isPending}>
            {login.isPending ? "Входим..." : "Войти"}
          </button>
          {login.error && <p className="error-text">{login.error.message}</p>}
        </form>
      </main>
    );
  }

  return (
    <main className="app-shell admin-shell">
      <header className="topbar">
        <div>
          <p className="eyebrow">Админ-панель</p>
          <h1>{t.backendHealth}</h1>
        </div>
        <button
          className="language-button"
          onClick={() => {
            sessionStorage.removeItem("tripplanner_admin_token");
            setAdminToken("");
          }}
        >
          Выйти
        </button>
      </header>

      <section className="panel llmops-panel">
        <div className="admin-links">
          <a href={backendHealth.data?.links.grafana_llmops_dashboard ?? "http://localhost:3000/d/tripplanner-llmops/tripplanner-ai-llmops-agentic-health"} target="_blank" rel="noreferrer">
            LLMOps dashboard <ExternalLink size={14} />
          </a>
          <a href={backendHealth.data?.links.grafana ?? "http://localhost:3000"} target="_blank" rel="noreferrer">
            Grafana <ExternalLink size={14} />
          </a>
          <a href={backendHealth.data?.links.prometheus ?? "http://localhost:9090"} target="_blank" rel="noreferrer">
            Prometheus <ExternalLink size={14} />
          </a>
          <a href={apiUrl(backendHealth.data?.links.prometheus_metrics ?? "/metrics")} target="_blank" rel="noreferrer">
            /metrics <ExternalLink size={14} />
          </a>
        </div>
        <div className="health-grid">
          <div className="health-pill">
            <span>{t.healthStatus}</span>
            <strong>{backendHealth.data?.status ?? (backendHealth.isLoading ? "loading" : "unknown")}</strong>
          </div>
          <div className="health-pill">
            <span>{t.providersHealth}</span>
            <strong>{backendHealth.data?.providers.ok ? "ok" : backendHealth.data ? "degraded" : "unknown"}</strong>
          </div>
          <div className="health-pill">
            <span>{t.llmops}</span>
            <strong>{backendHealth.data?.llmops.openrouter.status ?? "unknown"}</strong>
          </div>
          <div className="health-pill">
            <span>Grafana</span>
            <strong>{backendHealth.data?.observability?.grafana.ok ? "ok" : backendHealth.data ? "down" : "unknown"}</strong>
          </div>
          <div className="health-pill">
            <span>Prometheus</span>
            <strong>{backendHealth.data?.observability?.prometheus.ok ? "ok" : backendHealth.data ? "down" : "unknown"}</strong>
          </div>
          <div className="health-pill">
            <span>/metrics</span>
            <strong>{backendHealth.data?.observability?.metrics.status ?? "unknown"}</strong>
          </div>
        </div>
        {backendHealth.data?.observability && (
          <p className="admin-hint">
            Если Grafana или Prometheus в статусе `down`, запусти Docker Desktop и затем `docker compose -f infra/docker-compose.yml up -d prometheus grafana`.
          </p>
        )}
        {backendHealth.data && <pre className="probe-result compact-json">{JSON.stringify(backendHealth.data, null, 2)}</pre>}
        {backendHealth.error && <p className="error-text">{backendHealth.error.message}</p>}
      </section>

      <section className="panel">
        <div className="section-title">
          <BarChart3 size={18} />
          <h2>Agentic / LLM метрики</h2>
          <span>обновление 2с</span>
        </div>
        <div className="metric-grid">
          <MetricCard title="Agent latency p50" value={`${metrics?.agent_latency_ms.p50 ?? 0} ms`} />
          <MetricCard title="Agent latency p95" value={`${metrics?.agent_latency_ms.p95 ?? 0} ms`} />
          <MetricCard title="Agent latency p99" value={`${metrics?.agent_latency_ms.p99 ?? 0} ms`} />
          <MetricCard title="LLM latency p50" value={`${metrics?.llm_latency_ms.p50 ?? 0} ms`} />
          <MetricCard title="LLM latency p95" value={`${metrics?.llm_latency_ms.p95 ?? 0} ms`} />
          <MetricCard title="LLM latency p99" value={`${metrics?.llm_latency_ms.p99 ?? 0} ms`} />
          <MetricCard title="Retries" value={String(metrics?.retry_events.total ?? 0)} tone="warn" />
          <MetricCard title="Hallucination blocks" value={String(metrics?.hallucination_blocks.total ?? 0)} tone="danger" />
        </div>
        <div className="mini-chart">
          <LatencyBar label="Agent p50" value={metrics?.agent_latency_ms.p50 ?? 0} max={Math.max(metrics?.agent_latency_ms.p99 ?? 1, 1)} />
          <LatencyBar label="Agent p95" value={metrics?.agent_latency_ms.p95 ?? 0} max={Math.max(metrics?.agent_latency_ms.p99 ?? 1, 1)} />
          <LatencyBar label="Agent p99" value={metrics?.agent_latency_ms.p99 ?? 0} max={Math.max(metrics?.agent_latency_ms.p99 ?? 1, 1)} />
          <LatencyBar label="LLM p50" value={metrics?.llm_latency_ms.p50 ?? 0} max={Math.max(metrics?.llm_latency_ms.p99 ?? 1, 1)} />
          <LatencyBar label="LLM p95" value={metrics?.llm_latency_ms.p95 ?? 0} max={Math.max(metrics?.llm_latency_ms.p99 ?? 1, 1)} />
          <LatencyBar label="LLM p99" value={metrics?.llm_latency_ms.p99 ?? 0} max={Math.max(metrics?.llm_latency_ms.p99 ?? 1, 1)} />
        </div>
        <div className="chart-grid">
          <MetricSparkline title="Agent latency events" items={metrics?.charts?.agent_latency_ms ?? []} unit="ms" />
          <MetricSparkline title="LLM latency events" items={metrics?.charts?.llm_latency_ms ?? []} unit="ms" />
          <MetricBars title="Retries timeline" items={metrics?.charts?.retries ?? []} emptyLabel="ретраев пока нет" />
          <MetricBars title="Hallucinations / guardrails" items={metrics?.charts?.hallucinations ?? []} emptyLabel="блокировок пока нет" tone="danger" />
        </div>
      </section>

      <section className="panel llmops-panel">
        <div className="section-title">
          <h2>{t.llmops}</h2>
        </div>
        <label className="field">
          <span>{t.openRouterModel}</span>
          <input value={openRouterModel || backendHealth.data?.llmops.openrouter.model || ""} onChange={(event) => setOpenRouterModel(event.target.value)} />
        </label>
        <p className="admin-hint">OpenRouter ключ задается только на backend: `OPENROUTER_API_KEY`. Не вводи API ключ в браузере.</p>
        <label className="field">
          <span>{t.probePrompt}</span>
          <input value={probePrompt} onChange={(event) => setProbePrompt(event.target.value)} />
        </label>
        <label className="field">
          <span>Retries probe</span>
          <input type="number" min={1} max={3} value={probeRetries} onChange={(event) => setProbeRetries(Number(event.target.value))} />
        </label>
        <button className="secondary-action" onClick={() => llmProbe.mutate()} disabled={llmProbe.isPending}>
          {llmProbe.isPending ? "Проверяем..." : t.runProbe}
        </button>
        {llmProbe.data && <pre className="probe-result">{JSON.stringify(llmProbe.data, null, 2)}</pre>}
        {llmProbe.error && <p className="error-text">{llmProbe.error.message}</p>}
      </section>

      <section className="panel">
        <div className="section-title">
          <Activity size={18} />
          <h2>Логи агентов realtime</h2>
          <span>{agentLogs.data?.length ?? 0}</span>
        </div>
        <div className="agent-log-list">
          {(agentLogs.data ?? []).slice().reverse().map((item, index) => (
            <div className="agent-log-row" key={`${item.ts}-${item.agent}-${item.event}-${index}`}>
              <span>{new Date(item.ts).toLocaleTimeString("ru-RU")}</span>
              <strong>{item.agent}</strong>
              <em>{item.event}</em>
              <b>{item.status}</b>
            </div>
          ))}
        </div>
      </section>
    </main>
  );
}

function MetricCard({ title, value, tone = "default" }: { title: string; value: string; tone?: "default" | "warn" | "danger" }) {
  return (
    <div className={`metric-card ${tone}`}>
      <span>{title}</span>
      <strong>{value}</strong>
    </div>
  );
}

function LatencyBar({ label, value, max }: { label: string; value: number; max: number }) {
  const width = `${Math.min(100, Math.round((value / max) * 100))}%`;
  return (
    <div className="latency-bar">
      <span>{label}</span>
      <div>
        <i style={{ width }} />
      </div>
      <b>{value} ms</b>
    </div>
  );
}

function MetricSparkline({ title, items, unit }: { title: string; items: Array<{ label: string; value: number; status?: string }>; unit: string }) {
  const max = Math.max(...items.map((item) => item.value), 1);
  return (
    <div className="chart-card">
      <div className="chart-title">
        <strong>{title}</strong>
        <span>{items.length}</span>
      </div>
      <div className="sparkline">
        {items.length === 0 && <em>нет данных</em>}
        {items.map((item, index) => (
          <i
            className={item.status === "ok" ? "ok" : item.status === "error" || item.status === "failed" ? "bad" : ""}
            key={`${item.label}-${index}`}
            title={`${item.label}: ${item.value} ${unit}`}
            style={{ height: `${Math.max(8, Math.round((item.value / max) * 100))}%` }}
          />
        ))}
      </div>
      <small>max {Math.round(max)} {unit}</small>
    </div>
  );
}

function MetricBars({ title, items, emptyLabel, tone = "default" }: { title: string; items: Array<{ label: string; value: number }>; emptyLabel: string; tone?: "default" | "danger" }) {
  const max = Math.max(...items.map((item) => item.value), 1);
  return (
    <div className={`chart-card ${tone}`}>
      <div className="chart-title">
        <strong>{title}</strong>
        <span>{items.reduce((sum, item) => sum + item.value, 0)}</span>
      </div>
      <div className="event-bars">
        {items.length === 0 && <em>{emptyLabel}</em>}
        {items.map((item) => (
          <div className="event-bar" key={item.label}>
            <span>{item.label}</span>
            <div><i style={{ width: `${Math.max(6, Math.round((item.value / max) * 100))}%` }} /></div>
            <b>{item.value}</b>
          </div>
        ))}
      </div>
    </div>
  );
}

