import type {
  AdminDecision,
  AdminDecisionRequest,
  AdminFlowsResponse,
  AdminOverviewMetrics,
  Anomaly,
  AuthMeResponse,
  BusLiveState,
  CrowdSnapshot,
  DemoStatusResponse,
  DispatchRecommendation,
  DispatchStatus,
  ForecastResponse,
  LoginResponse,
  PreviewImpactResponse,
  Route,
  RouteDetail,
  StopWithCrowd,
} from "@/types/contracts";

export const DEFAULT_API_BASE = "http://localhost:8000";

export function getApiOrigin(): string {
  const configured = (process.env.NEXT_PUBLIC_API_URL || "").trim().replace(/\/+$/, "");
  let raw = configured || DEFAULT_API_BASE;

  if (
    typeof window !== "undefined" &&
    (!configured || configured === DEFAULT_API_BASE || configured === "http://127.0.0.1:8000")
  ) {
    const host = window.location.hostname;
    if (host && host !== "localhost" && host !== "127.0.0.1") {
      raw = `http://${host}:8000`;
    }
  }

  return raw.endsWith("/api/v1") ? raw.slice(0, -7) : raw;
}

export function getApiBase(): string {
  return `${getApiOrigin()}/api/v1`;
}

export function getWsUrl(token: string): string {
  const origin = getApiOrigin();
  const wsOrigin = origin.replace(/^https:\/\//i, "wss://").replace(/^http:\/\//i, "ws://");
  return `${wsOrigin}/ws/admin?token=${encodeURIComponent(token)}`;
}

export function isEnvMockEnabled(): boolean {
  return process.env.NEXT_PUBLIC_MOCK === "1";
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
    this.name = "ApiError";
  }
}

async function apiFetch<T>(path: string, token?: string | null, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers || {});
  if (!headers.has("Content-Type") && init?.body) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const res = await fetch(`${getApiBase()}${path}`, {
    ...init,
    headers,
    cache: "no-store",
  });
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      msg = data.detail || data.message || msg;
    } catch {
      // ignore non-JSON body
    }
    throw new ApiError(res.status, msg);
  }
  return (await res.json()) as T;
}

export const api = {
  health: () =>
    apiFetch<{ status: string; db_connected: boolean; ts: string }>("/health"),

  login: (username: string, password: string) =>
    apiFetch<LoginResponse>("/auth/login", null, {
      method: "POST",
      body: JSON.stringify({ role: "admin", username, password }),
    }),

  me: (token: string) => apiFetch<AuthMeResponse>("/auth/me", token),

  getOverview: (token: string, windowMinutes = 60) =>
    apiFetch<AdminOverviewMetrics>(`/admin/overview?window_minutes=${windowMinutes}`, token),

  listStops: (token: string, params?: { route_id?: string; search?: string }) => {
    const qs = new URLSearchParams();
    if (params?.route_id) qs.set("route_id", params.route_id);
    if (params?.search) qs.set("search", params.search);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiFetch<{ items: StopWithCrowd[] }>(`/stops${suffix}`, token);
  },

  getStopCrowd: (token: string, stopId: string, windowMinutes = 60) =>
    apiFetch<{ stop_id: string; current: CrowdSnapshot; history: CrowdSnapshot[] }>(
      `/stops/${encodeURIComponent(stopId)}/crowd?window_minutes=${windowMinutes}`,
      token
    ),

  listRoutes: (token: string) =>
    apiFetch<{ items: Route[] }>("/routes", token),

  getRouteDetail: (token: string, routeId: string) =>
    apiFetch<RouteDetail>(`/routes/${encodeURIComponent(routeId)}`, token),

  listBuses: (token: string) =>
    apiFetch<{ items: BusLiveState[] }>("/buses", token),

  listDispatches: (token: string, statusFilter?: DispatchStatus, refresh = true) => {
    const qs = new URLSearchParams();
    if (statusFilter) qs.set("status", statusFilter);
    if (refresh) qs.set("refresh", "true");
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiFetch<{ items: DispatchRecommendation[] }>(`/admin/dispatches${suffix}`, token);
  },

  decideDispatch: (
    token: string,
    recommendationId: string,
    body: { action: "approve" | "reject" | "override"; reason?: string | null; override_payload?: Record<string, unknown> | null }
  ) =>
    apiFetch<AdminDecision>(`/admin/dispatches/${encodeURIComponent(recommendationId)}/decision`, token, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  listAnomalies: (token: string, resolved?: boolean) => {
    const qs = resolved !== undefined ? `?resolved=${resolved}` : "";
    return apiFetch<{ items: Anomaly[] }>(`/admin/anomalies${qs}`, token);
  },

  resolveAnomaly: (token: string, anomalyId: string) =>
    apiFetch<Anomaly>(`/admin/anomalies/${encodeURIComponent(anomalyId)}/resolve`, token, {
      method: "POST",
    }),

  demoStatus: (token: string) => apiFetch<DemoStatusResponse>("/admin/demo/status", token),

  demoStart: (
    token: string,
    body: { scenario_name: string; speed_factor: number; seed?: number | null }
  ) =>
    apiFetch<DemoStatusResponse>("/admin/demo/start", token, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  demoTriggerFair: (token: string) =>
    apiFetch<DemoStatusResponse>("/admin/demo/trigger-fair", token, { method: "POST" }),

  demoSpeed: (token: string, speed_factor: number) =>
    apiFetch<DemoStatusResponse>("/admin/demo/speed", token, {
      method: "POST",
      body: JSON.stringify({ speed_factor }),
    }),

  demoReset: (token: string) =>
    apiFetch<DemoStatusResponse>("/admin/demo/reset", token, { method: "POST" }),

  getAdminForecast: (
    token: string,
    params: { stop_id?: string | null; zone_id?: string | null; stop_ids?: string[]; window_minutes?: number }
  ) => {
    const qs = new URLSearchParams();
    if (params.stop_id) qs.set("stop_id", params.stop_id);
    if (params.zone_id) qs.set("zone_id", params.zone_id);
    if (params.stop_ids?.length) qs.set("stop_ids", params.stop_ids.join(","));
    if (params.window_minutes) qs.set("window_minutes", String(params.window_minutes));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiFetch<ForecastResponse>(`/admin/forecasts${suffix}`, token);
  },

  previewRecommendation: (token: string, recommendationId: string) =>
    apiFetch<PreviewImpactResponse>(
      `/admin/recommendations/${encodeURIComponent(recommendationId)}/preview`,
      token,
      { method: "POST" }
    ),

  getAdminFlows: (token: string, windowMin = 30) =>
    apiFetch<AdminFlowsResponse>(`/admin/flows?window_min=${windowMin}`, token),
};

export type { AdminDecisionRequest };
