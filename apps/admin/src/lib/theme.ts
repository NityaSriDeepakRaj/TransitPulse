import type { AnomalySeverity, AnomalyType, CrowdSeverity } from "@/types/contracts";

export const SEVERITY_COLORS: Record<CrowdSeverity, string> = {
  low: "#5B8C6E",
  moderate: "#C9A24B",
  high: "#C6713F",
  critical: "#B0443C",
};

export const SEVERITY_LABELS: Record<CrowdSeverity, string> = {
  low: "Calm",
  moderate: "Rising",
  high: "Crowded",
  critical: "Overcrowded",
};

export const SEVERITY_BADGE_CLASSES: Record<CrowdSeverity, string> = {
  low: "bg-[#5B8C6E]/12 text-[#3F684F] border-[#5B8C6E]/30",
  moderate: "bg-[#C9A24B]/14 text-[#8B6B1E] border-[#C9A24B]/35",
  high: "bg-[#C6713F]/14 text-[#964D24] border-[#C6713F]/35",
  critical: "bg-[#B0443C]/14 text-[#8C2F28] border-[#B0443C]/35",
};

export function getCpiSeverity(cpi: number): CrowdSeverity {
  if (cpi < 30) return "low";
  if (cpi < 60) return "moderate";
  if (cpi < 80) return "high";
  return "critical";
}

export function getAnomalySeverityColor(sev: AnomalySeverity): string {
  if (sev === "low") return SEVERITY_COLORS.low;
  if (sev === "medium") return SEVERITY_COLORS.moderate;
  if (sev === "high") return SEVERITY_COLORS.high;
  return SEVERITY_COLORS.critical;
}

export function getAnomalyBadgeClass(sev: AnomalySeverity): string {
  if (sev === "low") return SEVERITY_BADGE_CLASSES.low;
  if (sev === "medium") return SEVERITY_BADGE_CLASSES.moderate;
  if (sev === "high") return SEVERITY_BADGE_CLASSES.high;
  return SEVERITY_BADGE_CLASSES.critical;
}

export const ANOMALY_TYPE_LABELS: Record<AnomalyType, string> = {
  missing_tickets: "Missing tickets",
  slow_ticketing: "Slow ticketing",
  over_travel: "Over-travel",
  sensor_fault: "Sensor fault",
  sensor_ticket_mismatch: "Ticket–sensor mismatch",
  bus_bunching: "Bus bunching",
  ghost_bus: "Ghost bus",
  sudden_surge: "Sudden surge",
  off_route: "Off route",
  extended_dwell: "Extended dwell",
  other: "Other anomaly",
};

export function formatDurationSec(sec: number | null | undefined): string {
  if (sec === null || sec === undefined || Number.isNaN(sec)) return "—";
  const rounded = Math.max(0, Math.round(sec));
  if (rounded < 60) return `${rounded}s`;
  const mins = Math.floor(rounded / 60);
  const rem = rounded % 60;
  if (mins < 60) return rem > 0 ? `${mins}m ${rem}s` : `${mins}m`;
  const hrs = Math.floor(mins / 60);
  const remM = mins % 60;
  return `${hrs}h ${remM}m`;
}

export function formatRelativeTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export function haversineKm(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const R = 6371;
  const dLat = ((lat2 - lat1) * Math.PI) / 180;
  const dLon = ((lon2 - lon1) * Math.PI) / 180;
  const a =
    Math.sin(dLat / 2) * Math.sin(dLat / 2) +
    Math.cos((lat1 * Math.PI) / 180) *
      Math.cos((lat2 * Math.PI) / 180) *
      Math.sin(dLon / 2) *
      Math.sin(dLon / 2);
  return R * (2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a)));
}

export const BULL_TEMPLE_COORDS = { lat: 12.9427, lon: 77.5678 };
