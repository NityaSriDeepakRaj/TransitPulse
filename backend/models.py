"""Pydantic request and response models aligned with contracts/openapi.yaml."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field

Role = Literal["user", "driver", "admin", "simulator"]
LoginRoleInput = Literal["user", "passenger", "driver", "admin", "simulator"]
PriorityClass = Literal["general", "senior", "disabled", "student"]
QueueStatus = Literal["waiting", "boarding", "bypassed", "abandoned", "served", "cancelled", "expired"]
TicketSource = Literal["ticket", "pass_tap"]
BusStatus = Literal["active", "idle", "reassigned", "maintenance", "offline"]
DispatchStatus = Literal["pending", "approved", "rejected", "executed", "expired"]
AdminAction = Literal["approve", "reject", "override", "manual_dispatch"]
AnomalyType = Literal[
    "bus_bunching",
    "ghost_bus",
    "sudden_surge",
    "sensor_ticket_mismatch",
    "missing_tickets",
    "slow_ticketing",
    "over_travel",
    "sensor_fault",
    "off_route",
    "extended_dwell",
    "other",
]
AnomalySeverity = Literal["low", "medium", "high", "critical"]


class DriverAssignment(BaseModel):
    assignment_id: str
    driver_id: str
    bus_id: str
    route_id: str
    trip_id: str | None = None
    valid_from: str
    valid_to: str | None = None


class LoginRequest(BaseModel):
    role: LoginRoleInput
    priority_class: PriorityClass = "general"
    passenger_id: str | None = None
    username: str | None = None
    password: str | None = None


class LoginResponse(BaseModel):
    access_token: str
    token_type: Literal["Bearer"] = "Bearer"
    role: Role
    subject_id: str
    display_name: str | None = None
    bus_id: str | None = None
    assignment: DriverAssignment | None = None


class AuthMeResponse(BaseModel):
    role: Role
    subject_id: str
    display_name: str | None = None
    priority_class: PriorityClass | None = None
    bus_id: str | None = None
    assignment: DriverAssignment | None = None


class RouteOut(BaseModel):
    route_id: str
    agency_id: str
    route_short_name: str
    route_long_name: str
    route_desc: str | None = None
    route_type: int


class RoutePatternOut(BaseModel):
    pattern_id: str
    route_id: str
    direction_id: int | None = None
    n_trips: int


class RouteStopOut(BaseModel):
    route_id: str
    pattern_id: str
    stop_id: str
    stop_sequence: int
    stop_name: str
    stop_lat: float
    stop_lon: float


class EdgeOut(BaseModel):
    route_id: str
    from_stop: str
    to_stop: str
    dist_m: float


class RouteDetailOut(RouteOut):
    patterns: list[RoutePatternOut]
    stops: list[RouteStopOut]
    edges: list[EdgeOut]


class CrowdSnapshotOut(BaseModel):
    stop_id: str
    ts: str
    waiting: int
    unserved: int
    growth_rate: float = 0.0
    cpi: float
    wait_p95: float
    avg_wait: float | None = None
    max_wait: float | None = None
    wait_gini: float | None = None


class StopWithCrowdOut(BaseModel):
    stop_id: str
    stop_code: str | None = None
    stop_name: str
    stop_lat: float
    stop_lon: float
    ward: str | None = None
    ward_key: str | None = None
    outside_wards: bool = False
    n_routes: float | None = None
    w_ward: float | None = None
    w_ward_routes: float | None = None
    latest_crowd: CrowdSnapshotOut | None = None


class BusLiveStateOut(BaseModel):
    bus_id: str
    depot_id: str | None = None
    current_route_id: str | None = None
    current_trip_id: str | None = None
    capacity: int = 50
    status: BusStatus
    lat: float | None = None
    lon: float | None = None
    speed_kmh: float | None = None
    heading_deg: float | None = None
    next_stop_id: str | None = None
    onboard_count: int = 0
    load_factor_pct: float = 0.0
    ts: str | None = None


class CreateQueueRequest(BaseModel):
    request_id: str | None = None
    passenger_id: str | None = None
    stop_id: str | None = None
    route_id: str | None = None
    destination_stop_id: str | None = None
    priority_class: PriorityClass = "general"
    status: QueueStatus | None = None
    bypass_count: int | None = None
    created_at: str | None = None
    served_at: str | None = None
    served_by_bus_id: str | None = None


class QueueRequestView(BaseModel):
    request_id: str
    passenger_id: str | None = None
    stop_id: str
    route_id: str | None = None
    destination_stop_id: str | None = None
    priority_class: PriorityClass
    status: QueueStatus
    bypass_count: int = 0
    priority_score: float
    queue_rank: int | None = None
    wait_sec: float = 0.0
    next_bus_eta_sec: int | None = None
    created_at: str
    served_at: str | None = None
    served_by_bus_id: str | None = None


class BusArrivalEtaOut(BaseModel):
    bus_id: str
    route_id: str
    route_short_name: str
    eta_sec: int
    onboard_count: int
    capacity: int
    predicted_load_pct: float
    crowd_band: Literal["low", "moderate", "high", "critical"]


class PriorityBreakdownOut(BaseModel):
    general: int = 0
    senior: int = 0
    disabled: int = 0
    student: int = 0


class DriverStopQueueSummaryOut(BaseModel):
    stop_id: str
    stop_name: str
    stop_sequence: int
    waiting: int
    cpi: float
    priority_breakdown: PriorityBreakdownOut


class ScoreBreakdownOut(BaseModel):
    target_cpi_norm: float
    headway_gap_norm: float
    eta_proximity_norm: float
    donor_slack_norm: float


class ExpectedImpactOut(BaseModel):
    expected_cpi_delta: float
    expected_crowd_reduction_pct: float
    expected_wait_reduction_sec: float
    passengers_relieved: int


class DispatchRecommendationOut(BaseModel):
    recommendation_id: str
    route_id: str
    from_route_id: str | None = None
    depot_id: str | None = None
    bus_id: str
    bus_ids: list[str] = Field(default_factory=list)
    bus_count: int = 1
    to_pattern_id: str | None = None
    zone_name: str | None = None
    summary: str | None = None
    reason: str | None = None
    constraints_checked: dict[str, Any] = Field(default_factory=dict)
    forecast_hook_used: str | None = None
    score: float
    score_breakdown: ScoreBreakdownOut
    expected_impact: ExpectedImpactOut
    status: DispatchStatus
    created_at: str
    expires_at: str | None = None


class DriverTripContextOut(BaseModel):
    bus: BusLiveStateOut
    assignment: DriverAssignment | None = None
    upcoming_stops: list[DriverStopQueueSummaryOut]
    active_dispatches: list[DispatchRecommendationOut]


class DriverBoardingRequest(BaseModel):
    bus_id: str
    stop_id: str
    boarded: int = Field(ge=0)
    alighted: int = Field(ge=0)
    served_request_ids: list[str] = Field(default_factory=list)
    ts: str | None = None


class AdminDecisionRequest(BaseModel):
    action: AdminAction
    reason: str | None = None
    override_payload: dict[str, Any] | None = None


class ManualDispatchRequest(BaseModel):
    bus_id: str
    route_id: str
    from_route_id: str | None = None
    reason: str | None = None


class AdminDecisionOut(BaseModel):
    decision_id: str
    recommendation_id: str | None = None
    admin_id: str
    action: AdminAction
    reason: str | None = None
    override_payload: dict[str, Any] | None = None
    decided_at: str


class CreateDriverAssignmentRequest(BaseModel):
    driver_id: str
    bus_id: str
    route_id: str
    trip_id: str | None = None


class AdminOverviewMetricsOut(BaseModel):
    ts: str
    avg_cpi: float
    total_waiting: int
    total_unserved: int
    avg_wait: float
    max_wait: float
    wait_p95: float
    wait_gini: float
    crowd_reduction_pct: float
    fleet_utilization_ops_pct: float
    fleet_utilization_cap_pct: float
    active_buses: int
    total_buses: int
    active_anomalies: int


class WardSummaryOut(BaseModel):
    ward_key: str
    ward: str
    population: int
    weight: float
    stop_count: int
    avg_cpi: float
    total_waiting: int


class DepotSummaryOut(BaseModel):
    depot_id: str
    name: str
    mobile_number: str | None = None
    email: str | None = None
    lat: float | None = None
    lon: float | None = None
    total_buses: int
    active_buses: int


class AnomalyOut(BaseModel):
    anomaly_id: str
    type: AnomalyType
    bus_id: str | None = None
    route_id: str | None = None
    stop_id: str | None = None
    severity: AnomalySeverity
    confidence: float = 0.8
    detected_at: str
    resolved_at: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class BusRegisterInput(BaseModel):
    bus_id: str
    route_id: str | None = None
    trip_id: str | None = None
    capacity: int = 50
    status: BusStatus = "active"


class BusPositionInput(BaseModel):
    ts: str
    bus_id: str
    route_id: str | None = None
    trip_id: str | None = None
    lat: float
    lon: float
    speed_kmh: float = 0.0
    heading_deg: float | None = None
    next_stop_id: str | None = None
    stop_sequence: int | None = None
    onboard_count: int = Field(ge=0)


class SensorCountInput(BaseModel):
    sensor_event_id: str | None = None
    bus_id: str
    stop_id: str
    route_id: str | None = None
    trip_id: str | None = None
    boarded: int = Field(ge=0)
    alighted: int = Field(ge=0)
    ts: str


class TicketInput(BaseModel):
    ticket_id: str | None = None
    origin_stop: str
    destination_stop: str | None = None
    bus_id: str
    route_id: str | None = None
    trip_id: str | None = None
    passenger_id: str | None = None
    issued_at: str
    source: TicketSource


class AnomalyGroundTruthInput(BaseModel):
    anomaly_id: str | None = None
    type: AnomalyType
    bus_id: str | None = None
    route_id: str | None = None
    stop_id: str | None = None
    severity: AnomalySeverity = "medium"
    detected_at: str
    details: dict[str, Any] = Field(default_factory=dict)


class IngestAck(BaseModel):
    accepted: int


class DemoStartRequest(BaseModel):
    scenario_name: str = "normal_weekday"
    speed_factor: float = 60.0
    seed: int | None = None


class DemoSpeedRequest(BaseModel):
    speed_factor: float = Field(ge=0.1)


class DemoStatusResponse(BaseModel):
    running: bool = False
    paused: bool = False
    scenario_name: str | None = None
    speed_factor: float = 60.0
    sim_time_sec: int | None = None
    sim_ts: str | None = None
    fair_triggered: bool = False
    connected: bool = False
