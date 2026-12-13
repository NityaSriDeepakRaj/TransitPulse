export type Role = "user" | "passenger" | "driver" | "admin" | "simulator";
export type PriorityClass = "general" | "senior" | "disabled" | "student";
export type BusStatus = "active" | "idle" | "reassigned" | "maintenance" | "offline";
export type DispatchStatus = "pending" | "approved" | "rejected" | "executed" | "expired";
export type AdminAction = "approve" | "reject" | "override" | "manual_dispatch";
export type CrowdBand = "low" | "moderate" | "high" | "critical";

export interface DriverAssignment {
  assignment_id: string;
  driver_id: string;
  bus_id: string;
  route_id: string;
  trip_id: string | null;
  valid_from: string;
  valid_to: string | null;
}

export interface LoginRequest {
  role: "driver";
  username: string;
  password: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: "Bearer";
  role: Role;
  subject_id: string;
  display_name: string | null;
  bus_id: string | null;
  assignment: DriverAssignment | null;
}

export interface AuthMeResponse {
  role: Role;
  subject_id: string;
  display_name: string | null;
  priority_class?: PriorityClass | null;
  bus_id: string | null;
  assignment: DriverAssignment | null;
}

export interface RouteInfo {
  route_id: string;
  agency_id: string;
  route_short_name: string;
  route_long_name: string;
  route_desc: string | null;
  route_type: number;
}

export interface RoutePattern {
  pattern_id: string;
  route_id: string;
  direction_id: number | null;
  n_trips: number;
}

export interface RouteStop {
  route_id: string;
  pattern_id: string;
  stop_id: string;
  stop_sequence: number;
  stop_name: string;
  stop_lat: number;
  stop_lon: number;
}

export interface RouteDetail extends RouteInfo {
  patterns: RoutePattern[];
  stops: RouteStop[];
  edges: Array<{
    route_id: string;
    from_stop: string;
    to_stop: string;
    dist_m: number;
  }>;
}

export interface BusLiveState {
  bus_id: string;
  depot_id: string | null;
  current_route_id: string | null;
  current_trip_id: string | null;
  capacity: number;
  status: BusStatus;
  lat: number | null;
  lon: number | null;
  speed_kmh: number | null;
  heading_deg: number | null;
  next_stop_id: string | null;
  onboard_count: number;
  load_factor_pct: number;
  ts: string | null;
}

export interface PriorityBreakdown {
  general: number;
  senior: number;
  disabled: number;
  student: number;
}

export interface DriverStopQueueSummary {
  stop_id: string;
  stop_name: string;
  stop_sequence: number;
  waiting: number;
  cpi: number;
  priority_breakdown: PriorityBreakdown;
}

export interface ScoreBreakdown {
  target_cpi_norm: number;
  headway_gap_norm: number;
  eta_proximity_norm: number;
  donor_slack_norm: number;
}

export interface ExpectedImpact {
  expected_cpi_delta: number;
  expected_crowd_reduction_pct: number;
  expected_wait_reduction_sec: number;
  passengers_relieved: number;
}

export interface DispatchRecommendation {
  recommendation_id: string;
  route_id: string;
  from_route_id: string | null;
  depot_id: string | null;
  bus_id: string;
  bus_ids: string[];
  bus_count: number;
  to_pattern_id: string | null;
  zone_name: string | null;
  summary: string | null;
  reason: string | null;
  constraints_checked: Record<string, unknown>;
  forecast_hook_used: string | null;
  score: number;
  score_breakdown: ScoreBreakdown;
  expected_impact: ExpectedImpact;
  status: DispatchStatus;
  created_at: string;
  expires_at: string | null;
}

export interface DriverTripContext {
  bus: BusLiveState;
  assignment: DriverAssignment | null;
  upcoming_stops: DriverStopQueueSummary[];
  active_dispatches: DispatchRecommendation[];
}

export interface DriverBoardingRequest {
  bus_id: string;
  stop_id: string;
  boarded: number;
  alighted: number;
  served_request_ids?: string[];
  ts?: string;
}

export interface DriverBoardingResponse {
  sensor_event_id: string;
  served_request_ids: string[];
  onboard_count: number;
}

/* WebSocket Contract (contracts/events.md v1.0) */
export interface WsEnvelope<T = Record<string, unknown>> {
  event_id: string;
  event_type: string;
  version: string;
  ts: string;
  source: "simulator" | "backend" | "user_app" | "driver_app" | "admin_app";
  payload: T;
}

export interface BusPositionUpdatedPayload {
  bus_id: string;
  route_id: string | null;
  trip_id: string | null;
  lat: number;
  lon: number;
  speed_kmh: number;
  heading_deg: number | null;
  next_stop_id: string | null;
  stop_sequence: number | null;
  onboard_count: number;
  capacity: number;
  eta_next_stop_sec: number | null;
}

export interface SensorCountRecordedPayload {
  sensor_event_id: string;
  bus_id: string;
  stop_id: string;
  route_id: string | null;
  trip_id: string | null;
  boarded: number;
  alighted: number;
  ts: string;
}

export interface StopCrowdUpdatedPayload {
  stop_id: string;
  ts: string;
  waiting: number;
  unserved: number;
  growth_rate: number;
  cpi: number;
  wait_p95: number;
  avg_wait: number | null;
  max_wait: number | null;
  wait_gini: number | null;
  priority_breakdown?: PriorityBreakdown;
}

export interface DispatchDecidedPayload {
  decision_id: string;
  recommendation_id: string | null;
  admin_id: string;
  action: AdminAction;
  reason: string | null;
  bus_id: string;
  target_route_id: string;
  from_route_id: string | null;
  override_payload: Record<string, unknown> | null;
  decided_at: string;
}

export interface DriverAssignmentUpdatedPayload {
  assignment_id: string;
  driver_id: string;
  bus_id: string;
  route_id: string;
  trip_id: string | null;
  valid_from: string;
  valid_to: string | null;
  reason: "scheduled" | "dispatch_approved" | "manual_dispatch" | "shift_change";
}

export function getCrowdBand(cpi: number): CrowdBand {
  if (cpi < 30) return "low";
  if (cpi < 60) return "moderate";
  if (cpi < 80) return "high";
  return "critical";
}

export function getCrowdLabel(band: CrowdBand): string {
  switch (band) {
    case "low":
      return "Calm";
    case "moderate":
      return "Rising";
    case "high":
      return "Crowded";
    case "critical":
      return "Overcrowded";
  }
}

export function formatEtaSec(etaSec: number | null | undefined): string {
  if (etaSec === null || etaSec === undefined || etaSec < 0) return "--";
  if (etaSec < 60) return `${Math.max(1, Math.round(etaSec))}s`;
  const mins = Math.round(etaSec / 60);
  return `${mins} min`;
}

