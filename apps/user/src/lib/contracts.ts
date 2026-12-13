export type Role = "user" | "passenger" | "driver" | "admin" | "simulator";

export type PriorityClass = "general" | "student" | "senior" | "disabled";

export type QueueStatus =
  | "waiting"
  | "boarding"
  | "bypassed"
  | "abandoned"
  | "served"
  | "cancelled"
  | "expired";

export type CrowdBand = "low" | "moderate" | "high" | "critical";

export interface LoginRequest {
  role: Role;
  priority_class?: PriorityClass;
  passenger_id?: string;
  username?: string;
  password?: string;
}

export interface GuestLoginRequest {
  priority_class?: PriorityClass;
}

export interface LoginResponse {
  access_token: string;
  token_type: "Bearer";
  role: Role;
  subject_id: string;
  display_name?: string | null;
}

export interface AuthMeResponse {
  role: Role;
  subject_id: string;
  display_name?: string | null;
  priority_class?: PriorityClass | null;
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

export interface CreateQueueRequest {
  stop_id?: string | null;
  route_id?: string | null;
  destination_stop_id?: string | null;
  priority_class: PriorityClass;
}

export interface QueueRequestView {
  request_id: string;
  passenger_id?: string | null;
  stop_id: string;
  route_id?: string | null;
  destination_stop_id?: string | null;
  priority_class: PriorityClass;
  status: QueueStatus;
  bypass_count: number;
  priority_score: number;
  queue_rank?: number | null;
  wait_sec: number;
  next_bus_eta_sec?: number | null;
  created_at: string;
  served_at?: string | null;
  served_by_bus_id?: string | null;
}

export interface BusArrivalEta {
  bus_id: string;
  route_id: string;
  route_short_name: string;
  eta_sec: number;
  onboard_count: number;
  capacity: number;
  predicted_load_pct: number;
  crowd_band: CrowdBand;
}

export interface StopCrowdResponse {
  stop_id: string;
  current: CrowdSnapshot;
  history: CrowdSnapshot[];
}

export interface WsEnvelope<T = Record<string, unknown>> {
  event_id: string;
  event_type: string;
  version: string;
  ts: string;
  source: "simulator" | "backend" | "user_app" | "driver_app" | "admin_app";
  payload: T;
}

export interface StopCrowdUpdatedPayload extends CrowdSnapshot {
  priority_breakdown?: Record<PriorityClass, number>;
}

export interface PriorityMeta {
  id: PriorityClass;
  label: string;
  subtitle: string;
  baseWeight: number;
}

export const PRIORITY_OPTIONS: PriorityMeta[] = [
  {
    id: "general",
    label: "General",
    subtitle: "Standard commuter queue",
    baseWeight: 1.0,
  },
  {
    id: "student",
    label: "Student",
    subtitle: "School & college pass holders",
    baseWeight: 1.5,
  },
  {
    id: "senior",
    label: "Senior Citizen",
    subtitle: "Age 60+ priority boarding",
    baseWeight: 3.0,
  },
  {
    id: "disabled",
    label: "Person with Disability",
    subtitle: "Accessible priority boarding",
    baseWeight: 4.0,
  },
];

export const AGING_STEP_SEC = 300;
