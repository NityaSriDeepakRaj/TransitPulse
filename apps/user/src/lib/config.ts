export const DEFAULT_API_ORIGIN = "http://localhost:8000";

export function isMockEnvEnabled(): boolean {
  return process.env.NEXT_PUBLIC_MOCK === "1";
}

export function getApiOrigin(): string {
  const configured = process.env.NEXT_PUBLIC_API_URL?.trim().replace(/\/+$/, "");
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

  raw = raw.replace(/\/+$/, "");
  if (raw.endsWith("/api/v1")) {
    raw = raw.slice(0, -"/api/v1".length);
  }
  return raw;
}

export function getApiBaseUrl(): string {
  return `${getApiOrigin()}/api/v1`;
}

export function getUserWsUrl(token: string): string {
  const origin = getApiOrigin();
  const wsOrigin = origin.replace(/^https:\/\//i, "wss://").replace(/^http:\/\//i, "ws://");
  return `${wsOrigin}/ws/user?token=${encodeURIComponent(token)}`;
}
