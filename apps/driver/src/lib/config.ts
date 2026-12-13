export const DEFAULT_API_ORIGIN = "http://localhost:8000";

export function getApiOrigin(): string {
  const configured = (process.env.NEXT_PUBLIC_API_URL || "").trim().replace(/\/+$/, "");
  let raw = configured || DEFAULT_API_ORIGIN;

  if (
    typeof window !== "undefined" &&
    (!configured || configured === DEFAULT_API_ORIGIN || configured === "http://127.0.0.1:8000")
  ) {
    const host = window.location.hostname;
    if (host && host !== "localhost" && host !== "127.0.0.1") {
      raw = `http://${host}:8000`;
    }
  }

  return raw.endsWith("/api/v1") ? raw.slice(0, -"/api/v1".length) : raw;
}

export function getApiBase(): string {
  return `${getApiOrigin()}/api/v1`;
}

export function getWsUrl(path: string, token: string): string {
  const wsOrigin = getApiOrigin().replace(/^http:\/\//i, "ws://").replace(/^https:\/\//i, "wss://");
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  return `${wsOrigin}${normalizedPath}?token=${encodeURIComponent(token)}`;
}

export const IS_MOCK_MODE = process.env.NEXT_PUBLIC_MOCK === "1";

export const SESSION_STORAGE_KEY = "tp_driver_session_v1";
export const THEME_STORAGE_KEY = "tp_driver_theme_v1";
