import type {
  AuthMeResponse,
  DispatchRecommendation,
  DriverAssignment,
  DriverBoardingRequest,
  DriverBoardingResponse,
  DriverStopQueueSummary,
  DriverTripContext,
  LoginResponse,
  RouteDetail,
  RouteInfo,
} from "./types";

interface MockDriverSeed {
  username: string;
  driverId: string;
  displayName: string;
  busId: string;
  routeId: string;
  tripId: string;
  onboard: number;
}

const MOCK_ROUTES: Record<string, RouteInfo> = {
  "BMTC:500D": {
    route_id: "BMTC:500D",
    agency_id: "BMTC",
    route_short_name: "500-D",
    route_long_name: "Banashankari Bus Station ⇔ Silk Board / KR Pura",
    route_desc: "Ring Road Corridor · High-Frequency",
    route_type: 3,
  },
  "BMTC:8b7778e3b9e9": {
    route_id: "BMTC:8b7778e3b9e9",
    agency_id: "BMTC",
    route_short_name: "401-K",
    route_long_name: "Kengeri Bus Stand ⇔ Yelahanka Old Town",
    route_desc: "Mobile ticketing; Ordinary",
    route_type: 3,
  },
  "BMTC:f47aea8bdcbd": {
    route_id: "BMTC:f47aea8bdcbd",
    agency_id: "BMTC",
    route_short_name: "143",
    route_long_name: "KR Market ⇔ Neelasandra Bus Stand",
    route_desc: "Mobile ticketing; Ordinary",
    route_type: 3,
  },
  "BMTC:828f720439ce": {
    route_id: "BMTC:828f720439ce",
    agency_id: "BMTC",
    route_short_name: "215",
    route_long_name: "Amruthanagara ⇔ KR Market",
    route_desc: "Mobile ticketing; Ordinary",
    route_type: 3,
  },
  "BMTC:7b52009b64fd": {
    route_id: "BMTC:7b52009b64fd",
    agency_id: "BMTC",
    route_short_name: "12",
    route_long_name: "Banashankari Bus Station ⇔ Kempegowda Bus Station (Majestic)",
    route_desc: "Mobile ticketing; Ordinary",
    route_type: 3,
  },
};

const ROUTE_STOPS_CATALOG: Record<string, DriverStopQueueSummary[]> = {
  "BMTC:500D": [
    {
      stop_id: "S-BSK-01",
      stop_name: "Banashankari TTMC",
      stop_sequence: 4,
      waiting: 24,
      cpi: 68.5,
      priority_breakdown: { general: 16, senior: 4, disabled: 1, student: 3 },
    },
    {
      stop_id: "S-JYN-02",
      stop_name: "Jayanagara 4th Block",
      stop_sequence: 5,
      waiting: 14,
      cpi: 44.2,
      priority_breakdown: { general: 10, senior: 2, disabled: 0, student: 2 },
    },
    {
      stop_id: "S-JDP-03",
      stop_name: "Jayadeva Hospital",
      stop_sequence: 6,
      waiting: 34,
      cpi: 84.1,
      priority_breakdown: { general: 21, senior: 7, disabled: 2, student: 4 },
    },
    {
      stop_id: "S-BTM-04",
      stop_name: "BTM Layout Water Tank",
      stop_sequence: 7,
      waiting: 9,
      cpi: 26.4,
      priority_breakdown: { general: 7, senior: 1, disabled: 0, student: 1 },
    },
    {
      stop_id: "S-SLK-05",
      stop_name: "Central Silk Board",
      stop_sequence: 8,
      waiting: 28,
      cpi: 74.0,
      priority_breakdown: { general: 20, senior: 3, disabled: 1, student: 4 },
    },
    {
      stop_id: "S-HSR-06",
      stop_name: "HSR Layout BDA Complex",
      stop_sequence: 9,
      waiting: 7,
      cpi: 21.8,
      priority_breakdown: { general: 6, senior: 0, disabled: 0, student: 1 },
    },
  ],
  "BMTC:8b7778e3b9e9": [
    {
      stop_id: "S-VJN-01",
      stop_name: "Vijayanagara TTMC",
      stop_sequence: 6,
      waiting: 19,
      cpi: 55.4,
      priority_breakdown: { general: 13, senior: 3, disabled: 1, student: 2 },
    },
    {
      stop_id: "S-MLW-02",
      stop_name: "Malleshwara Circle",
      stop_sequence: 7,
      waiting: 11,
      cpi: 33.8,
      priority_breakdown: { general: 8, senior: 2, disabled: 0, student: 1 },
    },
    {
      stop_id: "S-YWT-03",
      stop_name: "Yeshwanthapura Bus Station",
      stop_sequence: 8,
      waiting: 27,
      cpi: 72.1,
      priority_breakdown: { general: 19, senior: 4, disabled: 0, student: 4 },
    },
    {
      stop_id: "S-BEL-04",
      stop_name: "BEL Circle",
      stop_sequence: 9,
      waiting: 6,
      cpi: 18.2,
      priority_breakdown: { general: 5, senior: 0, disabled: 0, student: 1 },
    },
  ],
  "BMTC:f47aea8bdcbd": [
    {
      stop_id: "S-KRM-01",
      stop_name: "KR Market",
      stop_sequence: 2,
      waiting: 29,
      cpi: 76.5,
      priority_breakdown: { general: 20, senior: 5, disabled: 1, student: 3 },
    },
    {
      stop_id: "S-CRP-02",
      stop_name: "Corporation Circle",
      stop_sequence: 3,
      waiting: 13,
      cpi: 39.0,
      priority_breakdown: { general: 9, senior: 2, disabled: 0, student: 2 },
    },
    {
      stop_id: "S-RCH-03",
      stop_name: "Richmond Circle",
      stop_sequence: 4,
      waiting: 8,
      cpi: 24.5,
      priority_breakdown: { general: 6, senior: 1, disabled: 0, student: 1 },
    },
    {
      stop_id: "S-NLS-04",
      stop_name: "Neelasandra Bus Stand",
      stop_sequence: 5,
      waiting: 16,
      cpi: 49.3,
      priority_breakdown: { general: 12, senior: 2, disabled: 0, student: 2 },
    },
  ],
  "BMTC:828f720439ce": [
    {
      stop_id: "S-BLT-01",
      stop_name: "Bull Temple (Basavanagudi)",
      stop_sequence: 5,
      waiting: 38,
      cpi: 88.4,
      priority_breakdown: { general: 24, senior: 8, disabled: 2, student: 4 },
    },
    {
      stop_id: "S-NCL-02",
      stop_name: "National College",
      stop_sequence: 6,
      waiting: 22,
      cpi: 63.2,
      priority_breakdown: { general: 14, senior: 3, disabled: 1, student: 4 },
    },
    {
      stop_id: "S-KRM-03",
      stop_name: "KR Market",
      stop_sequence: 7,
      waiting: 15,
      cpi: 46.0,
      priority_breakdown: { general: 11, senior: 2, disabled: 0, student: 2 },
    },
  ],
  "BMTC:7b52009b64fd": [
    {
      stop_id: "S-BSK-01",
      stop_name: "Banashankari Bus Station",
      stop_sequence: 1,
      waiting: 16,
      cpi: 47.6,
      priority_breakdown: { general: 11, senior: 2, disabled: 0, student: 3 },
    },
    {
      stop_id: "S-NCL-02",
      stop_name: "National College",
      stop_sequence: 2,
      waiting: 26,
      cpi: 71.0,
      priority_breakdown: { general: 18, senior: 4, disabled: 1, student: 3 },
    },
    {
      stop_id: "S-KBS-03",
      stop_name: "Kempegowda Bus Station (Majestic)",
      stop_sequence: 3,
      waiting: 31,
      cpi: 81.2,
      priority_breakdown: { general: 22, senior: 5, disabled: 1, student: 3 },
    },
  ],
};

const DRIVER_SEEDS: MockDriverSeed[] = [
  {
    username: "driver1",
    driverId: "drv-01",
    displayName: "Driver 1 (500-D)",
    busId: "BUS-500-D-01",
    routeId: "BMTC:500D",
    tripId: "TRIP-500D-104",
    onboard: 31,
  },
  {
    username: "driver2",
    driverId: "drv-02",
    displayName: "Driver 2 (401-K)",
    busId: "BUS-401-K-01",
    routeId: "BMTC:8b7778e3b9e9",
    tripId: "TRIP-401K-208",
    onboard: 18,
  },
  {
    username: "driver3",
    driverId: "drv-03",
    displayName: "Driver 3 (143)",
    busId: "BUS-143-01",
    routeId: "BMTC:f47aea8bdcbd",
    tripId: "TRIP-143-072",
    onboard: 24,
  },
  {
    username: "driver4",
    driverId: "drv-04",
    displayName: "Driver 4 (215)",
    busId: "BUS-215-01",
    routeId: "BMTC:828f720439ce",
    tripId: "TRIP-215-119",
    onboard: 39,
  },
  {
    username: "driver5",
    driverId: "drv-05",
    displayName: "Driver 5 (12)",
    busId: "BUS-12-01",
    routeId: "BMTC:7b52009b64fd",
    tripId: "TRIP-12-055",
    onboard: 22,
  },
];

interface MockRuntime {
  assignments: Record<string, DriverAssignment>;
  onboardByBus: Record<string, number>;
  stopsByRoute: Record<string, DriverStopQueueSummary[]>;
  dispatchesByBus: Record<string, DispatchRecommendation[]>;
}

const runtime: MockRuntime = {
  assignments: Object.fromEntries(
    DRIVER_SEEDS.map((d) => [
      d.driverId,
      {
        assignment_id: `asgn-${d.driverId}`,
        driver_id: d.driverId,
        bus_id: d.busId,
        route_id: d.routeId,
        trip_id: d.tripId,
        valid_from: new Date().toISOString(),
        valid_to: null,
      },
    ])
  ),
  onboardByBus: Object.fromEntries(DRIVER_SEEDS.map((d) => [d.busId, d.onboard])),
  stopsByRoute: structuredClone(ROUTE_STOPS_CATALOG),
  dispatchesByBus: {
    "BUS-500-D-01": [
      {
        recommendation_id: "rec-demo-500d-01",
        route_id: "BMTC:500D",
        from_route_id: "BMTC:8b7778e3b9e9",
        depot_id: "DEPOT-04",
        bus_id: "BUS-500-D-01",
        bus_ids: ["BUS-500-D-01"],
        bus_count: 1,
        to_pattern_id: "P-500D-0",
        zone_name: "Jayadeva – Silk Board Corridor",
        summary: "Reinforce Route 500-D toward Jayadeva & Silk Board surge",
        reason: "CPI reached 84.1 at Jayadeva Hospital with 34 waiting passengers; donor route 401-K has spare headway slack.",
        constraints_checked: { min_buses_per_route: true, max_headway_sec: true },
        forecast_hook_used: "CurrentTrendForecastHook",
        score: 84.6,
        score_breakdown: {
          target_cpi_norm: 0.89,
          headway_gap_norm: 0.78,
          eta_proximity_norm: 0.81,
          donor_slack_norm: 0.86,
        },
        expected_impact: {
          expected_cpi_delta: -21.4,
          expected_crowd_reduction_pct: 28.0,
          expected_wait_reduction_sec: 270,
          passengers_relieved: 38,
        },
        status: "approved",
        created_at: new Date().toISOString(),
        expires_at: new Date(Date.now() + 5 * 60_000).toISOString(),
      },
    ],
  },
};

function findSeed(usernameOrId: string): MockDriverSeed {
  const norm = usernameOrId.trim().toLowerCase();
  return (
    DRIVER_SEEDS.find(
      (d) => d.username.toLowerCase() === norm || d.driverId.toLowerCase() === norm
    ) || DRIVER_SEEDS[0]
  );
}

export function mockLogin(username: string): LoginResponse {
  const seed = findSeed(username);
  const asgn = runtime.assignments[seed.driverId];
  return {
    access_token: `mock-jwt-${seed.driverId}`,
    token_type: "Bearer",
    role: "driver",
    subject_id: seed.driverId,
    display_name: seed.displayName,
    bus_id: asgn.bus_id,
    assignment: asgn,
  };
}

export function mockAuthMe(token: string): AuthMeResponse {
  const driverId = token.replace(/^mock-jwt-/, "") || "drv-01";
  const seed = findSeed(driverId);
  const asgn = runtime.assignments[seed.driverId];
  return {
    role: "driver",
    subject_id: seed.driverId,
    display_name: seed.displayName,
    bus_id: asgn.bus_id,
    assignment: asgn,
  };
}

export function mockGetAssignment(driverId: string): DriverAssignment {
  return runtime.assignments[driverId] || runtime.assignments["drv-01"];
}

export function mockGetTripContext(driverId: string): DriverTripContext {
  const asgn = mockGetAssignment(driverId);
  const stops = runtime.stopsByRoute[asgn.route_id] || ROUTE_STOPS_CATALOG["BMTC:500D"];
  const onboard = runtime.onboardByBus[asgn.bus_id] ?? 24;
  const capacity = 50;
  const dispatches = runtime.dispatchesByBus[asgn.bus_id] || [];

  return {
    bus: {
      bus_id: asgn.bus_id,
      depot_id: "DEPOT-04",
      current_route_id: asgn.route_id,
      current_trip_id: asgn.trip_id,
      capacity,
      status: dispatches.some((d) => d.status === "approved" || d.status === "executed")
        ? "reassigned"
        : "active",
      lat: 12.9178,
      lon: 77.5728,
      speed_kmh: 22.4,
      heading_deg: 90,
      next_stop_id: stops[0]?.stop_id ?? null,
      onboard_count: onboard,
      load_factor_pct: Math.round((onboard / capacity) * 1000) / 10,
      ts: new Date().toISOString(),
    },
    assignment: asgn,
    upcoming_stops: stops.map((s) => ({ ...s, priority_breakdown: { ...s.priority_breakdown } })),
    active_dispatches: dispatches.map((d) => ({ ...d })),
  };
}

export function mockGetRouteDetail(routeId: string): RouteDetail {
  const base = MOCK_ROUTES[routeId] || MOCK_ROUTES["BMTC:500D"];
  const stops = runtime.stopsByRoute[base.route_id] || ROUTE_STOPS_CATALOG["BMTC:500D"];
  return {
    ...base,
    patterns: [{ pattern_id: `${base.route_short_name}-0`, route_id: base.route_id, direction_id: 0, n_trips: 48 }],
    stops: stops.map((s) => ({
      route_id: base.route_id,
      pattern_id: `${base.route_short_name}-0`,
      stop_id: s.stop_id,
      stop_sequence: s.stop_sequence,
      stop_name: s.stop_name,
      stop_lat: 12.94,
      stop_lon: 77.57,
    })),
    edges: [],
  };
}

export function mockPostBoarding(req: DriverBoardingRequest): DriverBoardingResponse {
  const prev = runtime.onboardByBus[req.bus_id] ?? 24;
  const next = Math.max(0, Math.min(50, prev - req.alighted + req.boarded));
  runtime.onboardByBus[req.bus_id] = next;

  for (const stops of Object.values(runtime.stopsByRoute)) {
    const match = stops.find((s) => s.stop_id === req.stop_id);
    if (match) {
      match.waiting = Math.max(0, match.waiting - req.boarded);
      match.cpi = Math.max(8, Math.round((match.cpi - req.boarded * 1.4) * 10) / 10);
    }
  }

  return {
    sensor_event_id: `mock-sensor-${Date.now()}`,
    served_request_ids: req.served_request_ids || [],
    onboard_count: next,
  };
}

export function mockAckDispatch(recommendationId: string): DispatchRecommendation {
  for (const list of Object.values(runtime.dispatchesByBus)) {
    const rec = list.find((d) => d.recommendation_id === recommendationId);
    if (rec) {
      rec.status = "executed";
      return { ...rec };
    }
  }
  throw new Error("Recommendation not found");
}

export function mockTriggerAdminMove(driverId: string): DispatchRecommendation {
  const asgn = mockGetAssignment(driverId);
  const targetRouteId =
    asgn.route_id === "BMTC:828f720439ce" ? "BMTC:500D" : "BMTC:828f720439ce";
  const targetRouteName = MOCK_ROUTES[targetRouteId]?.route_short_name || targetRouteId;
  const fromRouteName = MOCK_ROUTES[asgn.route_id]?.route_short_name || asgn.route_id;

  const rec: DispatchRecommendation = {
    recommendation_id: `rec-mock-${Date.now()}`,
    route_id: targetRouteId,
    from_route_id: asgn.route_id,
    depot_id: "DEPOT-04",
    bus_id: asgn.bus_id,
    bus_ids: [asgn.bus_id],
    bus_count: 1,
    to_pattern_id: null,
    zone_name: targetRouteId === "BMTC:828f720439ce" ? "Basavanagudi Fair Zone" : "Silk Board Corridor",
    summary: `Reassign ${asgn.bus_id} from ${fromRouteName} to Route ${targetRouteName}`,
    reason:
      targetRouteId === "BMTC:828f720439ce"
        ? "Basavanagudi fair surge: Bull Temple queue reached 38 riders (CPI 88.4)."
        : "Peak corridor relief on Route 500-D at Jayadeva & Silk Board.",
    constraints_checked: { min_buses_per_route: true, max_headway_sec: true },
    forecast_hook_used: "CurrentTrendForecastHook",
    score: 88.2,
    score_breakdown: {
      target_cpi_norm: 0.92,
      headway_gap_norm: 0.81,
      eta_proximity_norm: 0.85,
      donor_slack_norm: 0.84,
    },
    expected_impact: {
      expected_cpi_delta: -24.1,
      expected_crowd_reduction_pct: 31.2,
      expected_wait_reduction_sec: 310,
      passengers_relieved: 42,
    },
    status: "approved",
    created_at: new Date().toISOString(),
    expires_at: new Date(Date.now() + 5 * 60_000).toISOString(),
  };

  runtime.assignments[driverId] = {
    ...asgn,
    assignment_id: `asgn-${Date.now()}`,
    route_id: targetRouteId,
    trip_id: `TRIP-${targetRouteName.replace(/[^A-Z0-9]/gi, "")}-RELIEF`,
    valid_from: new Date().toISOString(),
  };
  runtime.dispatchesByBus[asgn.bus_id] = [rec];
  return rec;
}

export function mockGetRouteShortName(routeId: string | null | undefined): string {
  if (!routeId) return "--";
  return MOCK_ROUTES[routeId]?.route_short_name || routeId;
}

