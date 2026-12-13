import { IS_MOCK_MODE, getApiBase } from "./config";
import {
  mockAckDispatch,
  mockAuthMe,
  mockGetAssignment,
  mockGetRouteDetail,
  mockGetTripContext,
  mockLogin,
  mockPostBoarding,
} from "./mock";
import type {
  AuthMeResponse,
  DispatchRecommendation,
  DriverAssignment,
  DriverBoardingRequest,
  DriverBoardingResponse,
  DriverTripContext,
  LoginResponse,
  RouteDetail,
} from "./types";

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function requestJson<T>(
  path: string,
  options: {
    method?: "GET" | "POST" | "DELETE";
    token?: string | null;
    body?: unknown;
  } = {}
): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (options.token) {
    headers.Authorization = `Bearer ${options.token}`;
  }

  const apiBase = getApiBase();
  let res: Response;
  try {
    res = await fetch(`${apiBase}${path}`, {
      method: options.method || "GET",
      headers,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      cache: "no-store",
    });
  } catch {
    throw new ApiError(
      `Unable to reach TransitPulse backend at ${apiBase}. Check Wi-Fi/LAN URL or enable mock mode.`,
      0
    );
  }

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const payload = (await res.json()) as { detail?: string; message?: string };
      detail = payload.detail || payload.message || detail;
    } catch {
      // ignore non-JSON body
    }
    throw new ApiError(detail, res.status);
  }

  return (await res.json()) as T;
}

export async function loginDriver(username: string, password: string): Promise<LoginResponse> {
  if (IS_MOCK_MODE) {
    return mockLogin(username);
  }
  return requestJson<LoginResponse>("/auth/login", {
    method: "POST",
    body: {
      role: "driver",
      username: username.trim(),
      password,
    },
  });
}

export async function fetchAuthMe(token: string): Promise<AuthMeResponse> {
  if (IS_MOCK_MODE) {
    return mockAuthMe(token);
  }
  return requestJson<AuthMeResponse>("/auth/me", { token });
}

export async function fetchDriverAssignment(token: string, driverId?: string): Promise<DriverAssignment> {
  if (IS_MOCK_MODE) {
    return mockGetAssignment(driverId || "drv-01");
  }
  return requestJson<DriverAssignment>("/driver/assignment", { token });
}

export async function fetchDriverTripContext(
  token: string,
  driverId?: string
): Promise<DriverTripContext> {
  if (IS_MOCK_MODE) {
    return mockGetTripContext(driverId || "drv-01");
  }
  return requestJson<DriverTripContext>("/driver/trips/current", { token });
}

export async function fetchRouteDetail(token: string, routeId: string): Promise<RouteDetail> {
  if (IS_MOCK_MODE) {
    return mockGetRouteDetail(routeId);
  }
  return requestJson<RouteDetail>(`/routes/${encodeURIComponent(routeId)}`, { token });
}

export async function postDriverBoarding(
  token: string,
  payload: DriverBoardingRequest
): Promise<DriverBoardingResponse> {
  if (IS_MOCK_MODE) {
    return mockPostBoarding(payload);
  }
  return requestJson<DriverBoardingResponse>("/driver/boarding", {
    method: "POST",
    token,
    body: payload,
  });
}

export async function ackDriverDispatch(
  token: string,
  recommendationId: string
): Promise<DispatchRecommendation> {
  if (IS_MOCK_MODE) {
    return mockAckDispatch(recommendationId);
  }
  return requestJson<DispatchRecommendation>(
    `/driver/dispatches/${encodeURIComponent(recommendationId)}/ack`,
    {
      method: "POST",
      token,
    }
  );
}

