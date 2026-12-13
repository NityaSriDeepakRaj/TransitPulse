import { getApiBaseUrl, isMockEnvEnabled } from "./config";
import type {
  AuthMeResponse,
  BusArrivalEta,
  CreateQueueRequest,
  LoginResponse,
  PriorityClass,
  QueueRequestView,
  StopCrowdResponse,
  StopWithCrowd,
} from "./contracts";
import { mockBackend } from "./mockData";

export interface ApiClientOptions {
  token: string | null;
  mockMode: boolean;
}

class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function fetchJson<T>(
  path: string,
  init: RequestInit = {},
  token?: string | null,
): Promise<T> {
  const headers = new Headers(init.headers);
  if (!headers.has("Content-Type") && init.body) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const res = await fetch(`${getApiBaseUrl()}${path}`, {
    ...init,
    headers,
  });

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const errBody = await res.json();
      if (typeof errBody?.detail === "string") {
        detail = errBody.detail;
      } else if (typeof errBody?.message === "string") {
        detail = errBody.message;
      }
    } catch {
      // ignore non-json errors
    }
    throw new ApiError(detail, res.status);
  }

  return (await res.json()) as T;
}

export function shouldUseMock(explicitMock: boolean): boolean {
  return explicitMock || isMockEnvEnabled();
}

export async function guestStart(
  priorityClass: PriorityClass = "general",
  mockMode = false,
): Promise<LoginResponse> {
  if (shouldUseMock(mockMode)) {
    return mockBackend.guestLogin(priorityClass);
  }
  return fetchJson<LoginResponse>("/auth/guest", {
    method: "POST",
    body: JSON.stringify({ priority_class: priorityClass }),
  });
}

export async function loginPassenger(
  input: { passenger_id?: string; priority_class: PriorityClass },
  mockMode = false,
): Promise<LoginResponse> {
  if (shouldUseMock(mockMode)) {
    return mockBackend.login(input.passenger_id, input.priority_class);
  }
  return fetchJson<LoginResponse>("/auth/login", {
    method: "POST",
    body: JSON.stringify({
      role: "user",
      priority_class: input.priority_class,
      ...(input.passenger_id?.trim() ? { passenger_id: input.passenger_id.trim() } : {}),
    }),
  });
}

export async function getAuthMe(token: string, mockMode = false): Promise<AuthMeResponse> {
  if (shouldUseMock(mockMode)) {
    const parts = token.split("-");
    const prio = (parts[parts.length - 1] as PriorityClass) || "general";
    return {
      role: "passenger",
      subject_id: token,
      display_name: "Demo Rider",
      priority_class: prio,
    };
  }
  return fetchJson<AuthMeResponse>("/auth/me", { method: "GET" }, token);
}

export async function listStops(
  opts: {
    token: string;
    search?: string;
    lat?: number;
    lon?: number;
    radius_m?: number;
    mockMode?: boolean;
  },
): Promise<StopWithCrowd[]> {
  if (shouldUseMock(Boolean(opts.mockMode))) {
    return mockBackend.listStops({
      search: opts.search,
      lat: opts.lat,
      lon: opts.lon,
      radius_m: opts.radius_m,
    });
  }
  const params = new URLSearchParams();
  if (opts.search?.trim()) params.set("search", opts.search.trim());
  if (opts.lat != null && opts.lon != null) {
    params.set("lat", String(opts.lat));
    params.set("lon", String(opts.lon));
    params.set("radius_m", String(opts.radius_m ?? 2500));
  }
  const qs = params.toString();
  const data = await fetchJson<{ items: StopWithCrowd[] }>(
    `/stops${qs ? `?${qs}` : ""}`,
    { method: "GET" },
    opts.token,
  );
  return data.items;
}

export async function getStopCrowd(
  stopId: string,
  token: string,
  mockMode = false,
): Promise<StopCrowdResponse> {
  if (shouldUseMock(mockMode)) {
    return mockBackend.getStopCrowd(stopId);
  }
  return fetchJson<StopCrowdResponse>(
    `/stops/${encodeURIComponent(stopId)}/crowd`,
    { method: "GET" },
    token,
  );
}

export async function getStopEtas(
  stopId: string,
  token: string,
  mockMode = false,
  createdAtIso?: string,
): Promise<BusArrivalEta[]> {
  if (shouldUseMock(mockMode)) {
    return mockBackend.getStopEtas(stopId, createdAtIso);
  }
  const params = new URLSearchParams({ stop_id: stopId });
  const data = await fetchJson<{ stop_id: string; arrivals: BusArrivalEta[] }>(
    `/eta?${params.toString()}`,
    { method: "GET" },
    token,
  );
  return data.arrivals;
}

export async function joinQueue(
  opts: {
    token: string;
    body: CreateQueueRequest;
    lat?: number;
    lon?: number;
    passenger_id?: string;
    mockMode?: boolean;
  },
): Promise<QueueRequestView> {
  if (shouldUseMock(Boolean(opts.mockMode))) {
    return mockBackend.createQueueRequest({
      stop_id: opts.body.stop_id,
      lat: opts.lat,
      lon: opts.lon,
      priority_class: opts.body.priority_class,
      passenger_id: opts.passenger_id,
    });
  }
  const params = new URLSearchParams();
  if (opts.lat != null && opts.lon != null && !opts.body.stop_id) {
    params.set("lat", String(opts.lat));
    params.set("lon", String(opts.lon));
  }
  const qs = params.toString();
  return fetchJson<QueueRequestView>(
    `/queue-requests${qs ? `?${qs}` : ""}`,
    {
      method: "POST",
      body: JSON.stringify(opts.body),
    },
    opts.token,
  );
}

export async function getQueueRequest(
  requestId: string,
  token: string,
  mockMode = false,
): Promise<QueueRequestView> {
  if (shouldUseMock(mockMode)) {
    return mockBackend.getQueueRequest(requestId);
  }
  return fetchJson<QueueRequestView>(
    `/queue-requests/${encodeURIComponent(requestId)}`,
    { method: "GET" },
    token,
  );
}

export async function leaveQueue(
  requestId: string,
  token: string,
  mockMode = false,
): Promise<QueueRequestView> {
  if (shouldUseMock(mockMode)) {
    return mockBackend.leaveQueueRequest(requestId);
  }
  return fetchJson<QueueRequestView>(
    `/queue-requests/${encodeURIComponent(requestId)}`,
    { method: "DELETE" },
    token,
  );
}

export { ApiError };
