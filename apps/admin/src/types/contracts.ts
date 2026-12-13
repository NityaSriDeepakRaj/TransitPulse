export type Role = "user" | "passenger" | "driver" | "admin" | "simulator";

export type PriorityClass = "general" | "senior" | "disabled" | "student";

export type BusStatus = "active" | "idle" | "reassigned" | "maintenance" | "offline";

export type DispatchStatus = "pending" | "approved" | "rejected" | "executed" | "expired";

export type AdminAction = "approve" | "reject" | "override" | "manual_dispatch";

export type AnomalyType =
  | "bus_bunching"
  | "ghost_bus"
  | "sudden_surge"
  | "sensor_ticket_mismatch"
  | "missing_tickets"
  | "slow_ticketing"
  | "over_travel"
  | "sensor_fault"
  | "off_route"
  | "extended_dwell"
  | "other";

export type AnomalySeverity = "low" | "medium" | "high" | "critical";

export type CrowdSeverity = "low" | "moderate" | "high" | "critical";

export interface DriverAssignment {
  assignment_id: string;
  driver_id: string;
  bus_id: string;
  route_id: string;
  trip_id?: string | null;
  valid_from: string;
  valid_to?: string | null;
}

export interface LoginResponse {
  access_token: string;
  token_type: "Bearer";
  role: Role;
  subject_id: string;
  display_name?: string | null;
  bus_id?: string | null;
  assignment?: DriverAssignment | null;
}

export interface AuthMeResponse {
  role: Role;
  subject_id: string;
  display_name?: string | null;
  priority_class?: PriorityClass;
  bus_id?: string | null;
  assignment?: DriverAssignment | null;
}

export interface Route {
  route_id: string;
  agency_id: string;
  route_short_name: string;
  route_long_name: string;
  route_desc?: string | null;
  route_type: number;
}

export interface RoutePattern {
  pattern_id: string;
  route_id: string;
  direction_id?: number | null;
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

export interface Edge {
  route_id: string;
  from_stop: string;
  to_stop: string;
  dist_m: number;
}

export interface RouteDetail extends Route {
  patterns: RoutePattern[];
  stops: RouteStop[];
  edges: Edge[];
}

export interface CrowdSnapshot {
  stop_id: string;
  ts: string;
  waiting: number;
  unserved: number;
  growth_rate: number;
  cpi: number;
  wait_p95: number;
  avg_wait?: number | null;
  max_wait?: number | null;
  wait_gini?: number | null;
}

export interface StopWithCrowd {
  stop_id: string;
  stop_code?: string | null;
  stop_name: string;
  stop_lat: number;
  stop_lon: number;
  ward?: string | null;
  ward_key?: string | null;
  outside_wards: boolean;
  n_routes?: number | null;
  w_ward?: number | null;
  w_ward_routes?: number | null;
  latest_crowd?: CrowdSnapshot | null;
}

export interface BusLiveState {
  bus_id: string;
  depot_id?: string | null;
  current_route_id?: string | null;
  current_trip_id?: string | null;
  capacity: number;
  status: BusStatus;
  lat?: number | null;
  lon?: number | null;
  speed_kmh?: number | null;
  heading_deg?: number | null;
  next_stop_id?: string | null;
  onboard_count: number;
  load_factor_pct: number;
  ts?: string | null;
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
  from_route_id?: string | null;
  depot_id?: string | null;
  bus_id: string;
  bus_ids: string[];
  bus_count: number;
  to_pattern_id?: string | null;
  zone_name?: string | null;
  summary?: string | null;
  reason?: string | null;
  constraints_checked?: Record<string, unknown>;
  forecast_hook_used?: string | null;
  score: number;
  score_breakdown: ScoreBreakdown;
  expected_impact: ExpectedImpact;
  status: DispatchStatus;
  created_at: string;
  expires_at?: string | null;
}

export interface AdminDecisionRequest {
  action: "approve" | "reject" | "override";
  reason?: string | null;
  override_payload?: Record<string, unknown> | null;
}

export interface AdminDecision {
  decision_id: string;
  recommendation_id?: string | null;
  admin_id: string;
  action: AdminAction;
  reason?: string | null;
  override_payload?: Record<string, unknown> | null;
  decided_at: string;
}

export interface AdminOverviewMetrics {
  ts: string;
  avg_cpi: number;
  total_waiting: number;
  total_unserved: number;
  avg_wait: number;
  max_wait: number;
  wait_p95: number;
  wait_gini: number;
  crowd_reduction_pct: number;
  fleet_utilization_ops_pct: number;
  fleet_utilization_cap_pct: number;
  active_buses: number;
  total_buses: number;
  active_anomalies: number;
}

export interface Anomaly {
  anomaly_id: string;
  type: AnomalyType;
  bus_id?: string | null;
  route_id?: string | null;
  stop_id?: string | null;
  severity: AnomalySeverity;
  confidence: number;
  detected_at: string;
  resolved_at?: string | null;
  details: Record<string, unknown>;
}

export interface DemoStatusResponse {
  running: boolean;
  paused: boolean;
  scenario_name?: string | null;
  speed_factor: number;
  sim_time_sec?: number | null;
  sim_ts?: string | null;
  fair_triggered: boolean;
  connected: boolean;
}

export interface RouteCpiEntry {
  route_id: string;
  route_short_name: string;
  avg_cpi: number;
  max_cpi: number;
  total_waiting: number;
  total_unserved: number;
  active_buses: number;
}

export interface ForecastHorizonPoint {
  horizon_min: number;
  predicted_cpi: number;
  baseline_cpi: number;
  with_dispatch_cpi: number;
}

export interface ForecastHistoryPoint {
  ts: string;
  offset_min: number;
  cpi: number;
}

export interface ForecastResponse {
  target_type: "stop" | "zone";
  target_id: string;
  target_label: string;
  model_name: string;
  using_fallback: boolean;
  generated_at: string;
  current_cpi: number;
  horizons: ForecastHorizonPoint[];
  history: ForecastHistoryPoint[];
  top_drivers: string[];
}

export interface PreviewImpactPoint {
  offset_min: number;
  no_action_cpi: number;
  with_move_cpi: number;
  no_action_wait_sec: number;
  with_move_wait_sec: number;
  no_action_waiting: number;
  with_move_waiting: number;
  no_action_unserved: number;
  with_move_unserved: number;
}

export interface PreviewImpactSummary {
  avg_wait_delta_pct: number;
  waiting_now_delta: number;
  unserved_delta: number;
  cpi_delta: number;
  no_action_end_wait_sec: number;
  with_move_end_wait_sec: number;
  no_action_end_waiting: number;
  with_move_end_waiting: number;
  no_action_end_unserved: number;
  with_move_end_unserved: number;
}

export interface PreviewConservation {
  bus_count_conserved: boolean;
  no_action_buses: number;
  with_move_buses: number;
  max_bus_load_with_move: number;
  buses_moved: number;
}

export interface PreviewImpactResponse {
  recommendation_id: string;
  estimate_mode: "simulation" | "forecast_fallback";
  estimate_label: string;
  cached: boolean;
  horizon_min: number;
  sample_interval_min: number;
  focus_zone_label: string;
  focus_stop_count: number;
  series: PreviewImpactPoint[];
  summary: PreviewImpactSummary;
  conservation: PreviewConservation;
  warning?: string | null;
}

export interface WsEnvelope<T = Record<string, unknown>> {
  event_id: string;
  event_type: string;
  version: string;
  ts: string;
  source: string;
  payload: T;
}

export type FlowSeverity = "calm" | "rising" | "crowded" | "overcrowded";

export interface FlowNode {
  id: string;
  name: string;
  cpi: number;
  severity: FlowSeverity;
  origin_count: number;
  destination_count: number;
}

export interface FlowLink {
  origin_zone: string;
  destination_zone: string;
  count: number;
}

export interface AdminFlowsResponse {
  window_min: number;
  generated_at: string;
  total_passengers: number;
  nodes: FlowNode[];
  links: FlowLink[];
}
