import pilotNetwork from "@/data/pilot-network.json";
import { BULL_TEMPLE_COORDS, haversineKm } from "@/lib/theme";
import type {
  AdminDecision,
  AdminFlowsResponse,
  AdminOverviewMetrics,
  Anomaly,
  BusLiveState,
  CrowdSnapshot,
  DemoStatusResponse,
  DispatchRecommendation,
  FlowLink,
  FlowNode,
  FlowSeverity,
  PreviewImpactPoint,
  PreviewImpactResponse,
  Route,
  RouteDetail,
  RouteStop,
  StopWithCrowd,
} from "@/types/contracts";

interface RawStop {
  stop_id: string;
  stop_code: string | null;
  stop_name: string;
  stop_lat: number;
  stop_lon: number;
  ward: string | null;
  ward_key: string | null;
  outside_wards: boolean;
  n_routes: number;
  w_ward: number;
  w_ward_routes: number;
}

interface RawRoute {
  route_id: string;
  agency_id: string;
  route_short_name: string;
  route_long_name: string;
  route_desc: string | null;
  route_type: number;
  primary_pattern_id: string | null;
  stop_ids: string[];
}

export interface CpiChartPoint {
  label: string;
  offsetMin: number;
  historicalCpi: number | null;
  forecastCpi: number | null;
  baselineCpi: number | null;
}

export interface ZoneOption {
  id: string;
  label: string;
  subtitle: string;
  stopIds: string[];
  center: { lat: number; lon: number };
}

const RAW_STOPS = (pilotNetwork as { stops: RawStop[]; routes: RawRoute[] }).stops;
const RAW_ROUTES = (pilotNetwork as { stops: RawStop[]; routes: RawRoute[] }).routes;
const STOP_MAP = new Map(RAW_STOPS.map((s) => [s.stop_id, s]));

const BASAVANAGUDI_STOP_IDS = new Set(
  RAW_STOPS.filter(
    (s) => haversineKm(s.stop_lat, s.stop_lon, BULL_TEMPLE_COORDS.lat, BULL_TEMPLE_COORDS.lon) <= 2.0
  ).map((s) => s.stop_id)
);

const MAJESTIC_STOP_IDS = new Set(
  RAW_STOPS.filter(
    (s) =>
      haversineKm(s.stop_lat, s.stop_lon, 12.9774, 77.5713) <= 1.6 ||
      s.stop_name.toLowerCase().includes("majestic") ||
      s.stop_name.toLowerCase().includes("kempegowda")
  ).map((s) => s.stop_id)
);

const SILK_BOARD_STOP_IDS = new Set(
  RAW_STOPS.filter(
    (s) =>
      haversineKm(s.stop_lat, s.stop_lon, 12.9177, 77.6233) <= 1.8 ||
      s.stop_name.toLowerCase().includes("silk board")
  ).map((s) => s.stop_id)
);

const KR_MARKET_STOP_IDS = new Set(
  RAW_STOPS.filter(
    (s) =>
      haversineKm(s.stop_lat, s.stop_lon, 12.9634, 77.5754) <= 1.4 ||
      s.stop_name.toLowerCase().includes("kr market")
  ).map((s) => s.stop_id)
);

export const PILOT_ZONES: ZoneOption[] = [
  {
    id: "zone:basavanagudi",
    label: "Basavanagudi Fair Zone",
    subtitle: `${BASAVANAGUDI_STOP_IDS.size} pilot stops within 2.0 km of Bull Temple`,
    stopIds: Array.from(BASAVANAGUDI_STOP_IDS),
    center: BULL_TEMPLE_COORDS,
  },
  {
    id: "zone:majestic",
    label: "Majestic / KBS Hub",
    subtitle: `${MAJESTIC_STOP_IDS.size} interchange & feeder stops`,
    stopIds: Array.from(MAJESTIC_STOP_IDS),
    center: { lat: 12.9774, lon: 77.5713 },
  },
  {
    id: "zone:silk_board",
    label: "Silk Board Corridor",
    subtitle: `${SILK_BOARD_STOP_IDS.size} ORR / 500-D corridor stops`,
    stopIds: Array.from(SILK_BOARD_STOP_IDS),
    center: { lat: 12.9177, lon: 77.6233 },
  },
  {
    id: "zone:kr_market",
    label: "KR Market Precinct",
    subtitle: `${KR_MARKET_STOP_IDS.size} market core stops`,
    stopIds: Array.from(KR_MARKET_STOP_IDS),
    center: { lat: 12.9634, lon: 77.5754 },
  },
];

// Deterministic pseudo-random helper so initial mock state is consistent across renders
function seededUnit(seedStr: string): number {
  let h = 2166136261;
  for (let i = 0; i < seedStr.length; i++) {
    h ^= seedStr.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return ((h >>> 0) % 10000) / 10000;
}

function buildInitialRecommendations(fairTriggered: boolean, nowIso: string): DispatchRecommendation[] {
  const expiresIso = new Date(Date.now() + 5 * 60_000).toISOString();
  const route12 = RAW_ROUTES.find((r) => r.route_short_name === "12") || RAW_ROUTES[0];
  const route290E = RAW_ROUTES.find((r) => r.route_short_name === "290-E") || RAW_ROUTES[9];
  const route500D = RAW_ROUTES.find((r) => r.route_short_name === "500-D") || RAW_ROUTES[16];
  const route252F = RAW_ROUTES.find((r) => r.route_short_name === "252-F") || RAW_ROUTES[8];
  const route210N = RAW_ROUTES.find((r) => r.route_short_name === "210-N") || RAW_ROUTES[3];
  const route90E = RAW_ROUTES.find((r) => r.route_short_name === "90-E") || RAW_ROUTES[18];

  const fairCpi = fairTriggered ? 86.4 : 68.2;
  const fairWaiting = fairTriggered ? 168 : 94;

  return [
    {
      recommendation_id: "11111111-1111-4111-8111-111111110001",
      route_id: route12.route_id,
      from_route_id: route290E.route_id,
      depot_id: "DEPOT-04",
      bus_id: "BUS-290E-04",
      bus_ids: ["BUS-290E-04", "BUS-290E-07", "BUS-290E-11"],
      bus_count: 3,
      to_pattern_id: route12.primary_pattern_id,
      zone_name: "Basavanagudi",
      summary: `Move 3 buses from route ${route290E.route_short_name} to Basavanagudi zone`,
      reason: `Basavanagudi corridor (${route12.route_short_name}) projected CPI ${fairCpi.toFixed(1)} with ${fairWaiting} waiting near Bull Temple; donor route ${route290E.route_short_name} has low CPI 21.4 and 4 spare buses above minimum service.`,
      constraints_checked: {
        min_service: true,
        min_buses_remaining_on_donor: 3,
        max_headway: true,
        deadhead: true,
        avg_deadhead_sec: 540,
        cooldown: true,
      },
      forecast_hook_used: "current_cpi_trend",
      score: fairTriggered ? 91.2 : 82.6,
      score_breakdown: {
        target_cpi_norm: fairTriggered ? 0.91 : 0.78,
        headway_gap_norm: 0.84,
        eta_proximity_norm: 0.76,
        donor_slack_norm: 0.88,
      },
      expected_impact: {
        expected_cpi_delta: -24.5,
        expected_crowd_reduction_pct: 36.0,
        expected_wait_reduction_sec: 310,
        passengers_relieved: 145,
      },
      status: "pending",
      created_at: nowIso,
      expires_at: expiresIso,
    },
    {
      recommendation_id: "11111111-1111-4111-8111-111111110002",
      route_id: route500D.route_id,
      from_route_id: route252F.route_id,
      depot_id: "DEPOT-13",
      bus_id: "BUS-252F-02",
      bus_ids: ["BUS-252F-02", "BUS-252F-05"],
      bus_count: 2,
      to_pattern_id: route500D.primary_pattern_id,
      zone_name: "Silk Board",
      summary: `Move 2 buses from route ${route252F.route_short_name} to Silk Board (${route500D.route_short_name})`,
      reason: `Silk Board ORR corridor (${route500D.route_short_name}) projected CPI 74.8 with 68 waiting and 14 bypassed riders; donor route ${route252F.route_short_name} has low CPI 24.0 and 3 spare above min service.`,
      constraints_checked: {
        min_service: true,
        min_buses_remaining_on_donor: 2,
        max_headway: true,
        deadhead: true,
        avg_deadhead_sec: 720,
        cooldown: true,
      },
      forecast_hook_used: "current_cpi_trend",
      score: 76.4,
      score_breakdown: {
        target_cpi_norm: 0.75,
        headway_gap_norm: 0.72,
        eta_proximity_norm: 0.64,
        donor_slack_norm: 0.81,
      },
      expected_impact: {
        expected_cpi_delta: -16.8,
        expected_crowd_reduction_pct: 28.5,
        expected_wait_reduction_sec: 225,
        passengers_relieved: 92,
      },
      status: "pending",
      created_at: nowIso,
      expires_at: expiresIso,
    },
    {
      recommendation_id: "11111111-1111-4111-8111-111111110003",
      route_id: route210N.route_id,
      from_route_id: route90E.route_id,
      depot_id: "DEPOT-02",
      bus_id: "BUS-90E-03",
      bus_ids: ["BUS-90E-03"],
      bus_count: 1,
      to_pattern_id: route210N.primary_pattern_id,
      zone_name: "Basavanagudi",
      summary: `Move 1 bus from route ${route90E.route_short_name} to Basavanagudi (${route210N.route_short_name})`,
      reason: `South corridor feeder (${route210N.route_short_name}) wait p95 reached 15m; donor route ${route90E.route_short_name} maintains 12m headway with 2 spare buses.`,
      constraints_checked: {
        min_service: true,
        min_buses_remaining_on_donor: 2,
        max_headway: true,
        deadhead: true,
        avg_deadhead_sec: 480,
        cooldown: true,
      },
      forecast_hook_used: "current_cpi_trend",
      score: 68.9,
      score_breakdown: {
        target_cpi_norm: 0.68,
        headway_gap_norm: 0.7,
        eta_proximity_norm: 0.73,
        donor_slack_norm: 0.64,
      },
      expected_impact: {
        expected_cpi_delta: -11.2,
        expected_crowd_reduction_pct: 19.4,
        expected_wait_reduction_sec: 165,
        passengers_relieved: 48,
      },
      status: "pending",
      created_at: nowIso,
      expires_at: expiresIso,
    },
  ];
}

function buildInitialAnomalies(nowIso: string): Anomaly[] {
  const bullStop =
    RAW_STOPS.find((s) => BASAVANAGUDI_STOP_IDS.has(s.stop_id)) || RAW_STOPS[0];
  const silkStop =
    RAW_STOPS.find((s) => SILK_BOARD_STOP_IDS.has(s.stop_id)) || RAW_STOPS[10];
  const majesticStop =
    RAW_STOPS.find((s) => MAJESTIC_STOP_IDS.has(s.stop_id)) || RAW_STOPS[20];
  const krStop =
    RAW_STOPS.find((s) => KR_MARKET_STOP_IDS.has(s.stop_id)) || RAW_STOPS[30];

  const t1 = new Date(Date.now() - 4 * 60_000).toISOString();
  const t2 = new Date(Date.now() - 8 * 60_000).toISOString();
  const t3 = new Date(Date.now() - 12 * 60_000).toISOString();

  return [
    {
      anomaly_id: "22222222-2222-4222-8222-222222220001",
      type: "missing_tickets",
      bus_id: "BUS-12-03",
      route_id: RAW_ROUTES[0].route_id,
      stop_id: bullStop.stop_id,
      severity: "high",
      confidence: 0.92,
      detected_at: nowIso,
      resolved_at: null,
      details: {
        sensor_boarded: 27,
        ticketed_boarded: 16,
        unreconciled_gap: 11,
        stop_name: bullStop.stop_name,
        note: "Door sensor counted 27 boardings vs 16 tickets/pass taps",
      },
    },
    {
      anomaly_id: "22222222-2222-4222-8222-222222220002",
      type: "slow_ticketing",
      bus_id: "BUS-500D-06",
      route_id: RAW_ROUTES[16].route_id,
      stop_id: silkStop.stop_id,
      severity: "medium",
      confidence: 0.84,
      detected_at: t1,
      resolved_at: null,
      details: {
        median_issue_lag_sec: 118,
        boarded_count: 22,
        stop_name: silkStop.stop_name,
        note: "Ticket issuance lagging door boarding by ~2 min",
      },
    },
    {
      anomaly_id: "22222222-2222-4222-8222-222222220003",
      type: "over_travel",
      bus_id: "BUS-215-02",
      route_id: RAW_ROUTES[5].route_id,
      stop_id: krStop.stop_id,
      severity: "medium",
      confidence: 0.79,
      detected_at: t2,
      resolved_at: null,
      details: {
        alighted_beyond_ticket_dest: 7,
        avg_extra_stops: 3.2,
        stop_name: krStop.stop_name,
        note: "7 passengers alighted 3+ stops past ticketed destination",
      },
    },
    {
      anomaly_id: "22222222-2222-4222-8222-222222220004",
      type: "sensor_fault",
      bus_id: "BUS-401K-05",
      route_id: RAW_ROUTES[12].route_id,
      stop_id: majesticStop.stop_id,
      severity: "high",
      confidence: 0.95,
      detected_at: t3,
      resolved_at: null,
      details: {
        fault_mode: "zero_read",
        zero_stops_with_tickets: 4,
        stop_name: majesticStop.stop_name,
        note: "Rear door counter reported 0/0 across 4 stops despite 19 issued tickets",
      },
    },
  ];
}

export class MockAdminEngine {
  private stops: StopWithCrowd[] = [];
  private buses: BusLiveState[] = [];
  private recommendations: DispatchRecommendation[] = [];
  private anomalies: Anomaly[] = [];
  private fairTriggered = true;
  private scenarioName = "basavanagudi_fair";
  private speedFactor = 60;
  private running = true;
  private simTimeSec = 17 * 3600 + 25 * 60; // 17:25
  private busesMovedCount = 0;
  private crowdReductionPct = 14.2;
  private busProgress: Map<string, { routeIdx: number; stopIdx: number }> = new Map();
  private previewCache: Map<string, PreviewImpactResponse> = new Map();

  constructor() {
    this.init(true, "basavanagudi_fair");
  }

  private init(fairTriggered: boolean, scenarioName: string) {
    this.fairTriggered = fairTriggered;
    this.scenarioName = scenarioName;
    this.running = true;
    this.simTimeSec = fairTriggered ? 17 * 3600 + 25 * 60 : 8 * 3600 + 40 * 60;
    this.busesMovedCount = 0;
    this.crowdReductionPct = fairTriggered ? 8.4 : 14.2;
    const nowIso = new Date().toISOString();

    this.stops = RAW_STOPS.map((s) => {
      const r = seededUnit(s.stop_id);
      const inFair = BASAVANAGUDI_STOP_IDS.has(s.stop_id);
      const inSilk = SILK_BOARD_STOP_IDS.has(s.stop_id);
      const inMaj = MAJESTIC_STOP_IDS.has(s.stop_id);

      let baseCpi = 12 + r * 28 + (s.n_routes - 1) * 5;
      if (inSilk) baseCpi = 48 + r * 28;
      if (inMaj) baseCpi = 38 + r * 30;
      if (inFair) {
        baseCpi = fairTriggered ? 68 + r * 28 : 32 + r * 24;
      }
      if (scenarioName === "route_failure_401k" && s.stop_name.toLowerCase().includes("kengeri")) {
        baseCpi = Math.max(baseCpi, 76 + r * 18);
      }

      const cpi = Number(Math.min(98, Math.max(4, baseCpi)).toFixed(1));
      const waiting = Math.max(1, Math.round((cpi / 100) * 58 + r * 6));
      const unserved = cpi >= 60 ? Math.max(1, Math.round((cpi - 50) * 0.28)) : 0;
      const growthRate = Number(
        (inFair && fairTriggered ? 1.4 + r * 1.4 : cpi > 55 ? 0.6 + r * 0.8 : (r - 0.3) * 0.4).toFixed(2)
      );
      const avgWait = Math.round(140 + cpi * 6.5);
      const waitP95 = Math.round(avgWait * 1.65);

      return {
        stop_id: s.stop_id,
        stop_code: s.stop_code,
        stop_name: s.stop_name,
        stop_lat: s.stop_lat,
        stop_lon: s.stop_lon,
        ward: s.ward,
        ward_key: s.ward_key,
        outside_wards: s.outside_wards,
        n_routes: s.n_routes,
        w_ward: s.w_ward,
        w_ward_routes: s.w_ward_routes,
        latest_crowd: {
          stop_id: s.stop_id,
          ts: nowIso,
          waiting,
          unserved,
          growth_rate: growthRate,
          cpi,
          wait_p95: waitP95,
          avg_wait: avgWait,
          max_wait: Math.round(waitP95 * 1.18),
          wait_gini: Number((0.18 + (cpi / 100) * 0.19).toFixed(3)),
        },
      };
    });

    // Spawn 32 live buses across pilot routes
    this.buses = [];
    this.busProgress.clear();
    let idx = 0;
    for (let rIdx = 0; rIdx < Math.min(16, RAW_ROUTES.length); rIdx++) {
      const route = RAW_ROUTES[rIdx];
      if (!route.stop_ids.length) continue;
      const count = rIdx < 6 ? 3 : 2;
      for (let b = 0; b < count; b++) {
        idx++;
        const stopIdx = Math.floor(((b + 0.3) / count) * route.stop_ids.length) % route.stop_ids.length;
        const st = STOP_MAP.get(route.stop_ids[stopIdx]);
        if (!st) continue;
        const busId = `BUS-${route.route_short_name.replace(/[^A-Z0-9]/gi, "")}-${String(b + 1).padStart(2, "0")}`;
        const load = Math.min(50, Math.max(8, Math.round(14 + seededUnit(busId) * 34)));
        this.busProgress.set(busId, { routeIdx: rIdx, stopIdx });
        this.buses.push({
          bus_id: busId,
          depot_id: `DEPOT-${String((idx % 12) + 1).padStart(2, "0")}`,
          current_route_id: route.route_id,
          current_trip_id: `TRIP-${route.route_short_name}-${100 + idx}`,
          capacity: 50,
          status: "active",
          lat: st.stop_lat,
          lon: st.stop_lon,
          speed_kmh: Number((18 + seededUnit(busId + "spd") * 14).toFixed(1)),
          heading_deg: Math.round(seededUnit(busId + "hdg") * 360),
          next_stop_id: route.stop_ids[(stopIdx + 1) % route.stop_ids.length],
          onboard_count: load,
          load_factor_pct: Number(((load / 50) * 100).toFixed(1)),
          ts: nowIso,
        });
      }
    }

    this.recommendations = buildInitialRecommendations(fairTriggered, nowIso);
    this.previewCache.clear();
    this.anomalies = buildInitialAnomalies(nowIso);
  }

  tick() {
    if (!this.running) return;
    const nowIso = new Date().toISOString();
    const stepSec = Math.max(10, Math.round(this.speedFactor));
    this.simTimeSec = (this.simTimeSec + stepSec) % 86400;

    // Move buses along their route stops
    for (const bus of this.buses) {
      const prog = this.busProgress.get(bus.bus_id);
      if (!prog) continue;
      const route = RAW_ROUTES[prog.routeIdx];
      if (!route || !route.stop_ids.length) continue;
      prog.stopIdx = (prog.stopIdx + 1) % route.stop_ids.length;
      const curStop = STOP_MAP.get(route.stop_ids[prog.stopIdx]);
      const nextStop = STOP_MAP.get(route.stop_ids[(prog.stopIdx + 1) % route.stop_ids.length]);
      if (curStop) {
        bus.lat = curStop.stop_lat;
        bus.lon = curStop.stop_lon;
        bus.next_stop_id = nextStop?.stop_id || curStop.stop_id;
        bus.ts = nowIso;
        const delta = Math.round((Math.random() - 0.48) * 5);
        bus.onboard_count = Math.min(bus.capacity, Math.max(4, bus.onboard_count + delta));
        bus.load_factor_pct = Number(((bus.onboard_count / bus.capacity) * 100).toFixed(1));
      }
    }

    // Gently nudge stop CPIs
    for (const stop of this.stops) {
      if (!stop.latest_crowd) continue;
      const inFair = BASAVANAGUDI_STOP_IDS.has(stop.stop_id);
      const drift = inFair && this.fairTriggered && this.busesMovedCount < 2 ? 0.6 : -0.15;
      const jitter = (Math.random() - 0.5) * 2.2;
      const nextCpi = Number(
        Math.min(99, Math.max(3, stop.latest_crowd.cpi + drift + jitter)).toFixed(1)
      );
      stop.latest_crowd = {
        ...stop.latest_crowd,
        ts: nowIso,
        cpi: nextCpi,
        waiting: Math.max(1, Math.round((nextCpi / 100) * 56)),
        unserved: nextCpi >= 60 ? Math.max(0, Math.round((nextCpi - 52) * 0.25)) : 0,
      };
    }
  }

  getOverview(): AdminOverviewMetrics {
    const snaps = this.stops.map((s) => s.latest_crowd).filter((c): c is CrowdSnapshot => Boolean(c));
    const avgCpi = snaps.length
      ? Number((snaps.reduce((acc, s) => acc + s.cpi, 0) / snaps.length).toFixed(1))
      : 0;
    const totalWaiting = snaps.reduce((acc, s) => acc + s.waiting, 0);
    const totalUnserved = snaps.reduce((acc, s) => acc + s.unserved, 0);
    const avgWait = snaps.length
      ? Number((snaps.reduce((acc, s) => acc + (s.avg_wait || 0), 0) / snaps.length).toFixed(0))
      : 0;
    const waitP95 = snaps.length
      ? Number(Math.max(...snaps.map((s) => s.wait_p95)).toFixed(0))
      : 0;
    const activeBuses = this.buses.filter((b) => b.status === "active" || b.status === "reassigned");
    const totalCap = activeBuses.reduce((a, b) => a + b.capacity, 0) || 1;
    const totalOnboard = activeBuses.reduce((a, b) => a + b.onboard_count, 0);

    return {
      ts: new Date().toISOString(),
      avg_cpi: avgCpi,
      total_waiting: totalWaiting,
      total_unserved: totalUnserved,
      avg_wait: avgWait,
      max_wait: Math.round(waitP95 * 1.2),
      wait_p95: waitP95,
      wait_gini: Number((0.24 - Math.min(0.08, this.busesMovedCount * 0.015)).toFixed(3)),
      crowd_reduction_pct: Number(this.crowdReductionPct.toFixed(1)),
      fleet_utilization_ops_pct: Number(((activeBuses.length / Math.max(1, this.buses.length)) * 100).toFixed(1)),
      fleet_utilization_cap_pct: Number(((totalOnboard / totalCap) * 100).toFixed(1)),
      active_buses: activeBuses.length,
      total_buses: this.buses.length,
      active_anomalies: this.anomalies.filter((a) => !a.resolved_at).length,
    };
  }

  getBusesMoved(): number {
    return this.busesMovedCount;
  }

  listStops(): StopWithCrowd[] {
    return this.stops;
  }

  listRoutes(): Route[] {
    return RAW_ROUTES.map((r) => ({
      route_id: r.route_id,
      agency_id: r.agency_id,
      route_short_name: r.route_short_name,
      route_long_name: r.route_long_name,
      route_desc: r.route_desc,
      route_type: r.route_type,
    }));
  }

  getRouteDetail(routeId: string): RouteDetail | null {
    const r = RAW_ROUTES.find((rt) => rt.route_id === routeId);
    if (!r) return null;
    const routeStops: RouteStop[] = r.stop_ids
      .map((sid, idx) => {
        const st = STOP_MAP.get(sid);
        if (!st) return null;
        return {
          route_id: r.route_id,
          pattern_id: r.primary_pattern_id || `${r.route_id}:0`,
          stop_id: sid,
          stop_sequence: idx + 1,
          stop_name: st.stop_name,
          stop_lat: st.stop_lat,
          stop_lon: st.stop_lon,
        };
      })
      .filter((x): x is RouteStop => x !== null);

    return {
      route_id: r.route_id,
      agency_id: r.agency_id,
      route_short_name: r.route_short_name,
      route_long_name: r.route_long_name,
      route_desc: r.route_desc,
      route_type: r.route_type,
      patterns: r.primary_pattern_id
        ? [{ pattern_id: r.primary_pattern_id, route_id: r.route_id, direction_id: 0, n_trips: 48 }]
        : [],
      stops: routeStops,
      edges: [],
    };
  }

  listBuses(): BusLiveState[] {
    return this.buses;
  }

  listDispatches(): DispatchRecommendation[] {
    return this.recommendations;
  }

  decideDispatch(
    recommendationId: string,
    action: "approve" | "reject" | "override",
    reason?: string | null
  ): AdminDecision {
    const rec = this.recommendations.find((r) => r.recommendation_id === recommendationId);
    const nowIso = new Date().toISOString();
    if (rec) {
      if (action === "reject") {
        rec.status = "rejected";
      } else {
        rec.status = "approved";
        this.busesMovedCount += rec.bus_count || rec.bus_ids.length || 1;
        this.crowdReductionPct = Number((this.crowdReductionPct + 8.5).toFixed(1));
        // Mark affected buses as reassigned & ease target zone CPI
        const targetRouteIdx = RAW_ROUTES.findIndex((r) => r.route_id === rec.route_id);
        for (const bid of rec.bus_ids) {
          const bus = this.buses.find((b) => b.bus_id === bid);
          if (bus) {
            bus.status = "reassigned";
            bus.current_route_id = rec.route_id;
            if (targetRouteIdx >= 0) {
              this.busProgress.set(bid, { routeIdx: targetRouteIdx, stopIdx: 0 });
            }
          }
        }
        for (const st of this.stops) {
          if (
            st.latest_crowd &&
            ((rec.zone_name === "Basavanagudi" && BASAVANAGUDI_STOP_IDS.has(st.stop_id)) ||
              (rec.zone_name === "Silk Board" && SILK_BOARD_STOP_IDS.has(st.stop_id)))
          ) {
            st.latest_crowd = {
              ...st.latest_crowd,
              cpi: Number(Math.max(18, st.latest_crowd.cpi - 18.5).toFixed(1)),
              unserved: Math.max(0, Math.round(st.latest_crowd.unserved * 0.45)),
              growth_rate: Number((st.latest_crowd.growth_rate * 0.4).toFixed(2)),
            };
          }
        }
      }
    }
    return {
      decision_id: crypto.randomUUID(),
      recommendation_id: recommendationId,
      admin_id: "admin-mock-01",
      action,
      reason: reason || null,
      override_payload: null,
      decided_at: nowIso,
    };
  }

  markRecommendationExecuted(recommendationId: string) {
    const rec = this.recommendations.find((r) => r.recommendation_id === recommendationId);
    if (rec && rec.status === "approved") {
      rec.status = "executed";
    }
  }

  listAnomalies(): Anomaly[] {
    return this.anomalies;
  }

  resolveAnomaly(anomalyId: string): Anomaly | null {
    const item = this.anomalies.find((a) => a.anomaly_id === anomalyId);
    if (item) {
      item.resolved_at = new Date().toISOString();
    }
    return item || null;
  }

  getDemoStatus(): DemoStatusResponse {
    const hh = String(Math.floor(this.simTimeSec / 3600)).padStart(2, "0");
    const mm = String(Math.floor((this.simTimeSec % 3600) / 60)).padStart(2, "0");
    const ss = String(this.simTimeSec % 60).padStart(2, "0");
    return {
      running: this.running,
      paused: false,
      scenario_name: this.scenarioName,
      speed_factor: this.speedFactor,
      sim_time_sec: this.simTimeSec,
      sim_ts: `2026-12-13T${hh}:${mm}:${ss}Z`,
      fair_triggered: this.fairTriggered,
      connected: true,
    };
  }

  demoStart(scenarioName: string, speedFactor: number): DemoStatusResponse {
    this.speedFactor = speedFactor;
    this.init(scenarioName === "basavanagudi_fair", scenarioName);
    return this.getDemoStatus();
  }

  demoTriggerFair(): DemoStatusResponse {
    this.fairTriggered = true;
    this.scenarioName = "basavanagudi_fair";
    const nowIso = new Date().toISOString();
    for (const st of this.stops) {
      if (BASAVANAGUDI_STOP_IDS.has(st.stop_id) && st.latest_crowd) {
        const boosted = Number(Math.min(97, Math.max(st.latest_crowd.cpi + 26, 74)).toFixed(1));
        st.latest_crowd = {
          ...st.latest_crowd,
          cpi: boosted,
          waiting: Math.round((boosted / 100) * 62),
          unserved: Math.round((boosted - 48) * 0.35),
          growth_rate: 2.3,
          ts: nowIso,
        };
      }
    }
    this.recommendations = buildInitialRecommendations(true, nowIso);
    return this.getDemoStatus();
  }

  demoSetSpeed(speedFactor: number): DemoStatusResponse {
    this.speedFactor = speedFactor;
    return this.getDemoStatus();
  }

  demoReset(): DemoStatusResponse {
    this.init(false, "normal_weekday");
    return this.getDemoStatus();
  }

  getZoneForecastSeries(zoneId: string, selectedStopId?: string | null): CpiChartPoint[] {
    let currentCpi = 52;
    let avgGrowth = 0.6;
    if (selectedStopId) {
      const stop = this.stops.find((s) => s.stop_id === selectedStopId);
      if (stop?.latest_crowd) {
        currentCpi = stop.latest_crowd.cpi;
        avgGrowth = stop.latest_crowd.growth_rate;
      }
    } else {
      const zone = PILOT_ZONES.find((z) => z.id === zoneId) || PILOT_ZONES[0];
      const zoneSet = new Set(zone.stopIds);
      const zSnaps = this.stops
        .filter((s) => zoneSet.has(s.stop_id) && s.latest_crowd)
        .map((s) => s.latest_crowd!);
      if (zSnaps.length) {
        currentCpi = zSnaps.reduce((a, b) => a + b.cpi, 0) / zSnaps.length;
        avgGrowth = zSnaps.reduce((a, b) => a + b.growth_rate, 0) / zSnaps.length;
      }
    }

    const reliefBoost = Math.min(20, this.busesMovedCount * 4.5);
    const histOffsets = [-30, -25, -20, -15, -10, -5, 0];
    const forecastOffsets = [5, 10, 15, 30];

    const points: CpiChartPoint[] = [];
    for (const off of histOffsets) {
      const wave = Math.sin(off / 8) * 2.5;
      const val = Number(
        Math.max(5, Math.min(99, currentCpi + (off / 5) * Math.max(0.4, avgGrowth * 2.1) + wave)).toFixed(1)
      );
      points.push({
        label: off === 0 ? "Now" : `${off}m`,
        offsetMin: off,
        historicalCpi: val,
        forecastCpi: off === 0 ? val : null,
        baselineCpi: off === 0 ? val : null,
      });
    }

    for (const off of forecastOffsets) {
      const rawSurge = currentCpi + (off / 5) * Math.max(0.5, avgGrowth * 1.9);
      const baseline = Number(Math.min(99, Math.max(8, rawSurge)).toFixed(1));
      const withDispatch = Number(
        Math.min(98, Math.max(8, rawSurge - reliefBoost * (off / 15))).toFixed(1)
      );
      points.push({
        label: `+${off}m`,
        offsetMin: off,
        historicalCpi: null,
        forecastCpi: withDispatch,
        baselineCpi: baseline,
      });
    }

    return points;
  }

  previewRecommendation(recommendationId: string): PreviewImpactResponse | null {
    const existing = this.previewCache.get(recommendationId);
    if (existing) {
      return { ...existing, cached: true };
    }
    const rec = this.recommendations.find((r) => r.recommendation_id === recommendationId);
    if (!rec) return null;

    const rawRoute = RAW_ROUTES.find((r) => r.route_id === rec.route_id);
    const focusIds = new Set(rawRoute?.stop_ids || []);
    const focusStops = this.stops.filter(
      (s) =>
        focusIds.has(s.stop_id) ||
        (rec.zone_name === "Basavanagudi" && BASAVANAGUDI_STOP_IDS.has(s.stop_id))
    );
    const snaps = focusStops
      .map((s) => s.latest_crowd)
      .filter((c): c is CrowdSnapshot => Boolean(c));

    const startCpi = snaps.length
      ? snaps.reduce((a, b) => a + b.cpi, 0) / snaps.length
      : 64.0;
    const startWait = snaps.length
      ? snaps.reduce((a, b) => a + (b.avg_wait || 420), 0) / snaps.length
      : 480;
    const startWaiting = snaps.length
      ? Math.min(260, Math.round(snaps.reduce((a, b) => a + b.waiting, 0) * 0.25))
      : 140;
    const startUnserved = snaps.length
      ? Math.max(4, Math.round(snaps.reduce((a, b) => a + b.unserved, 0) * 0.25))
      : 18;

    const nBuses = Math.max(1, rec.bus_count || rec.bus_ids.length || 1);
    const series: PreviewImpactPoint[] = [];

    for (let off = 0; off <= 30; off += 2) {
      const tFrac = off / 30;
      const deadheadRamp = Math.max(0, Math.min(1, (off - 6) / 20));
      const noActionCpi = Number(Math.min(98, startCpi + 11.5 * tFrac).toFixed(1));
      const withMoveCpi = Number(
        Math.max(18, noActionCpi - (10 + nBuses * 4.8) * deadheadRamp).toFixed(1)
      );
      const noActionWait = Number((startWait * (1 + 0.28 * tFrac)).toFixed(1));
      const withMoveWait = Number(
        Math.max(140, noActionWait * (1 - (0.14 + nBuses * 0.055) * deadheadRamp)).toFixed(1)
      );
      const noActionWaiting = Math.round(startWaiting * (1 + 0.24 * tFrac));
      const withMoveWaiting = Math.max(
        12,
        Math.round(noActionWaiting - nBuses * 24 * deadheadRamp)
      );
      const noActionUnserved = Math.round(startUnserved + 16 * tFrac);
      const withMoveUnserved = Math.max(
        0,
        Math.round(noActionUnserved - Math.min(noActionUnserved, (6 + nBuses * 5) * deadheadRamp))
      );

      series.push({
        offset_min: off,
        no_action_cpi: noActionCpi,
        with_move_cpi: withMoveCpi,
        no_action_wait_sec: noActionWait,
        with_move_wait_sec: withMoveWait,
        no_action_waiting: noActionWaiting,
        with_move_waiting: withMoveWaiting,
        no_action_unserved: noActionUnserved,
        with_move_unserved: withMoveUnserved,
      });
    }

    const endPt = series[series.length - 1];
    const avgWaitDeltaPct = Number(
      (((endPt.with_move_wait_sec - endPt.no_action_wait_sec) / Math.max(1, endPt.no_action_wait_sec)) * 100).toFixed(1)
    );

    const out: PreviewImpactResponse = {
      recommendation_id: recommendationId,
      estimate_mode: "simulation",
      estimate_label: "Simulated estimate over the next 30 min",
      cached: false,
      horizon_min: 30,
      sample_interval_min: 2,
      focus_zone_label: rec.zone_name || rawRoute?.route_short_name || rec.route_id,
      focus_stop_count: focusStops.length,
      series,
      summary: {
        avg_wait_delta_pct: avgWaitDeltaPct,
        waiting_now_delta: endPt.with_move_waiting - endPt.no_action_waiting,
        unserved_delta: endPt.with_move_unserved - endPt.no_action_unserved,
        cpi_delta: Number((endPt.with_move_cpi - endPt.no_action_cpi).toFixed(1)),
        no_action_end_wait_sec: endPt.no_action_wait_sec,
        with_move_end_wait_sec: endPt.with_move_wait_sec,
        no_action_end_waiting: endPt.no_action_waiting,
        with_move_end_waiting: endPt.with_move_waiting,
        no_action_end_unserved: endPt.no_action_unserved,
        with_move_end_unserved: endPt.with_move_unserved,
      },
      conservation: {
        bus_count_conserved: true,
        no_action_buses: this.buses.length,
        with_move_buses: this.buses.length,
        max_bus_load_with_move: 50,
        buses_moved: nBuses,
      },
      warning: null,
    };
    this.previewCache.set(recommendationId, out);
    return out;
  }

  getFlows(windowMin: 15 | 30 | 60 = 30): AdminFlowsResponse {
    const scale = windowMin === 15 ? 0.54 : windowMin === 60 ? 1.85 : 1.0;

    // Derive zone CPI directly from live mock stops so node colours match the network map
    const cpiForIds = (stopIds: Set<string>, fallback: number): number => {
      const vals: number[] = [];
      for (const s of this.stops) {
        if (stopIds.has(s.stop_id) && s.latest_crowd) {
          vals.push(s.latest_crowd.cpi);
        }
      }
      if (!vals.length) return fallback;
      return Number((vals.reduce((a, b) => a + b, 0) / vals.length).toFixed(1));
    };

    const sev = (cpi: number): FlowSeverity => {
      if (cpi >= 80) return "overcrowded";
      if (cpi >= 60) return "crowded";
      if (cpi >= 30) return "rising";
      return "calm";
    };

    const zoneCpi: Record<string, number> = {
      Basavanagudi: cpiForIds(BASAVANAGUDI_STOP_IDS, this.fairTriggered ? 74.2 : 34.5),
      Majestic: cpiForIds(MAJESTIC_STOP_IDS, 48.6),
      "Silk Board": cpiForIds(SILK_BOARD_STOP_IDS, 52.4),
      "KR Market": cpiForIds(KR_MARKET_STOP_IDS, 56.1),
      Shivajinagar: 41.2,
      Banashankari: 38.4,
      Jayanagar: 43.0,
      "KR Pura": 27.5,
      "ITPL / Whitefield": 24.8,
      Other: 26.0,
    };

    // Deterministic OD matrix: shows concentrated inflow into Basavanagudi during the fair
    const rawPairs: Array<[string, string, number]> = this.fairTriggered
      ? [
          ["Majestic", "Basavanagudi", 148],
          ["KR Market", "Basavanagudi", 114],
          ["Silk Board", "Basavanagudi", 96],
          ["Banashankari", "Basavanagudi", 88],
          ["Jayanagar", "Basavanagudi", 74],
          ["Shivajinagar", "Basavanagudi", 62],
          ["Majestic", "Silk Board", 54],
          ["KR Pura", "Majestic", 46],
          ["ITPL / Whitefield", "Silk Board", 41],
          ["KR Market", "Majestic", 36],
          ["Shivajinagar", "KR Market", 31],
          ["Banashankari", "Jayanagar", 26],
          // Tail corridors rolled into "Other" (keeps top 12)
          ["Basavanagudi", "Majestic", 19],
          ["KR Pura", "Shivajinagar", 15],
          ["ITPL / Whitefield", "KR Pura", 12],
        ]
      : [
          ["Majestic", "Silk Board", 92],
          ["ITPL / Whitefield", "Silk Board", 84],
          ["KR Market", "Majestic", 76],
          ["Shivajinagar", "Majestic", 68],
          ["KR Pura", "Majestic", 61],
          ["Banashankari", "Jayanagar", 54],
          ["Silk Board", "Banashankari", 49],
          ["Basavanagudi", "Majestic", 44],
          ["Jayanagar", "Silk Board", 40],
          ["Majestic", "KR Market", 36],
          ["Silk Board", "KR Market", 31],
          ["Shivajinagar", "KR Market", 27],
          ["Banashankari", "Basavanagudi", 21],
          ["KR Pura", "Shivajinagar", 16],
          ["ITPL / Whitefield", "KR Pura", 13],
        ];

    const scaled = rawPairs
      .map(([o, d, base]) => [o, d, Math.max(1, Math.round(base * scale))] as [string, string, number])
      .sort((a, b) => b[2] - a[2]);

    const totalPassengers = scaled.reduce((acc, row) => acc + row[2], 0);
    const top12 = scaled.slice(0, 12);
    const tailSum = scaled.slice(12).reduce((acc, row) => acc + row[2], 0);

    const links: FlowLink[] = top12.map(([origin_zone, destination_zone, count]) => ({
      origin_zone,
      destination_zone,
      count,
    }));
    if (tailSum > 0) {
      links.push({ origin_zone: "Other", destination_zone: "Other", count: tailSum });
    }

    const originTotals = new Map<string, number>();
    const destTotals = new Map<string, number>();
    const activeZones = new Set<string>();
    for (const l of links) {
      originTotals.set(l.origin_zone, (originTotals.get(l.origin_zone) ?? 0) + l.count);
      destTotals.set(l.destination_zone, (destTotals.get(l.destination_zone) ?? 0) + l.count);
      activeZones.add(l.origin_zone);
      activeZones.add(l.destination_zone);
    }

    const nodes: FlowNode[] = Array.from(activeZones)
      .map((name) => {
        const cpi = zoneCpi[name] ?? 28.0;
        return {
          id: name,
          name,
          cpi,
          severity: sev(cpi),
          origin_count: originTotals.get(name) ?? 0,
          destination_count: destTotals.get(name) ?? 0,
        };
      })
      .sort((a, b) => b.origin_count + b.destination_count - (a.origin_count + a.destination_count));

    return {
      window_min: windowMin,
      generated_at: new Date().toISOString(),
      total_passengers: totalPassengers,
      nodes,
      links,
    };
  }
}
