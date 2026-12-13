import {
  AGING_STEP_SEC,
  type BusArrivalEta,
  type CrowdSnapshot,
  type LoginResponse,
  type PriorityClass,
  type QueueRequestView,
  type StopCrowdResponse,
  type StopWithCrowd,
  PRIORITY_OPTIONS,
} from "./contracts";
import { cpiToBand } from "./severity";

function makeSnapshot(
  stopId: string,
  waiting: number,
  unserved: number,
  cpi: number,
  waitP95: number,
  growthRate = 0.4,
): CrowdSnapshot {
  return {
    stop_id: stopId,
    ts: new Date().toISOString(),
    waiting,
    unserved,
    growth_rate: growthRate,
    cpi,
    wait_p95: waitP95,
    avg_wait: Math.round(waitP95 * 0.54),
    max_wait: Math.round(waitP95 * 1.15),
    wait_gini: 0.22,
  };
}

export const MOCK_STOPS: StopWithCrowd[] = [
  {
    stop_id: "5zunAhWl",
    stop_code: "31169",
    stop_name: "Kempegowda Bus Station (Majestic/KBS)",
    stop_lat: 12.97749,
    stop_lon: 77.57327,
    ward: "Gandhi Nagar",
    ward_key: "gandhi_nagar",
    outside_wards: false,
    n_routes: 8,
    latest_crowd: makeSnapshot("5zunAhWl", 34, 5, 71.5, 680, 1.1),
  },
  {
    stop_id: "6rOBUPYn",
    stop_code: "38494",
    stop_name: "Basavanagudi Police Station",
    stop_lat: 12.94168,
    stop_lon: 77.57396,
    ward: "Basavanagudi",
    ward_key: "basavanagudi",
    outside_wards: false,
    n_routes: 4,
    latest_crowd: makeSnapshot("6rOBUPYn", 44, 9, 84.2, 890, 1.8),
  },
  {
    stop_id: "53wdnJ4A",
    stop_code: "37277",
    stop_name: "Central Silk Board",
    stop_lat: 12.91736,
    stop_lon: 77.6236,
    ward: "HSR Layout",
    ward_key: "hsr_layout",
    outside_wards: false,
    n_routes: 6,
    latest_crowd: makeSnapshot("53wdnJ4A", 26, 2, 54.0, 510, 0.7),
  },
  {
    stop_id: "6fsNmFMo",
    stop_code: "30186",
    stop_name: "Shivajinagara Bus Station",
    stop_lat: 12.98396,
    stop_lon: 77.60323,
    ward: "Shivajinagara",
    ward_key: "shivajinagara",
    outside_wards: false,
    n_routes: 5,
    latest_crowd: makeSnapshot("6fsNmFMo", 19, 1, 41.2, 390, 0.4),
  },
  {
    stop_id: "3GQJEct5",
    stop_code: "34156",
    stop_name: "Banashankari Bus Station",
    stop_lat: 12.91779,
    stop_lon: 77.57272,
    ward: "Banashankari",
    ward_key: "banashankari",
    outside_wards: false,
    n_routes: 6,
    latest_crowd: makeSnapshot("3GQJEct5", 14, 0, 24.6, 240, 0.2),
  },
  {
    stop_id: "2fBAvg3P",
    stop_code: "28496",
    stop_name: "KR Market",
    stop_lat: 12.96154,
    stop_lon: 77.57736,
    ward: "KR Market",
    ward_key: "kr_market",
    outside_wards: false,
    n_routes: 7,
    latest_crowd: makeSnapshot("2fBAvg3P", 29, 3, 62.8, 610, 0.9),
  },
  {
    stop_id: "9gYYnZ8P",
    stop_code: "39117",
    stop_name: "Jayanagara 3rd Block",
    stop_lat: 12.93349,
    stop_lon: 77.58396,
    ward: "Jayanagara",
    ward_key: "jayanagara",
    outside_wards: false,
    n_routes: 4,
    latest_crowd: makeSnapshot("9gYYnZ8P", 9, 0, 18.4, 180, 0.1),
  },
  {
    stop_id: "D5UFTWZD",
    stop_code: "35763",
    stop_name: "National College Jayanagara",
    stop_lat: 12.92462,
    stop_lon: 77.57804,
    ward: "Basavanagudi",
    ward_key: "basavanagudi",
    outside_wards: false,
    n_routes: 3,
    latest_crowd: makeSnapshot("D5UFTWZD", 21, 1, 46.5, 420, 0.5),
  },
  {
    stop_id: "Jv5anQS2",
    stop_code: "29230",
    stop_name: "Tin Factory",
    stop_lat: 12.99698,
    stop_lon: 77.66937,
    ward: "KR Pura",
    ward_key: "kr_pura",
    outside_wards: false,
    n_routes: 4,
    latest_crowd: makeSnapshot("Jv5anQS2", 31, 4, 65.1, 590, 0.8),
  },
  {
    stop_id: "7UxKfO00",
    stop_code: "29563",
    stop_name: "Vijayanagara Bus Station",
    stop_lat: 12.966,
    stop_lon: 77.53555,
    ward: "Vijayanagara",
    ward_key: "vijayanagara",
    outside_wards: false,
    n_routes: 4,
    latest_crowd: makeSnapshot("7UxKfO00", 12, 0, 22.0, 210, 0.2),
  },
  {
    stop_id: "08iLxddU",
    stop_code: "33382",
    stop_name: "Malleshwara Circle",
    stop_lat: 12.99713,
    stop_lon: 77.56844,
    ward: "Malleshwaram",
    ward_key: "malleshwaram",
    outside_wards: false,
    n_routes: 3,
    latest_crowd: makeSnapshot("08iLxddU", 8, 0, 15.8, 160, 0.1),
  },
  {
    stop_id: "0gzsjuFR",
    stop_code: "28767",
    stop_name: "Corporation",
    stop_lat: 12.96701,
    stop_lon: 77.58822,
    ward: "Sampangi Rama Nagar",
    ward_key: "sampangi_rama_nagar",
    outside_wards: false,
    n_routes: 5,
    latest_crowd: makeSnapshot("0gzsjuFR", 16, 0, 34.5, 320, 0.3),
  },
];

const MOCK_STOP_ROUTES: Record<string, Array<{ routeId: string; shortName: string }>> = {
  "5zunAhWl": [
    { routeId: "BMTC:7b52009b64fd", shortName: "12" },
    { routeId: "BMTC:cd135a1a2a19", shortName: "210-N" },
    { routeId: "BMTC:a6e0d96245d1", shortName: "252-F" },
  ],
  "6rOBUPYn": [
    { routeId: "BMTC:1f673338423b", shortName: "500-A" },
    { routeId: "BMTC:8832ee5344e8", shortName: "45-D" },
  ],
  "53wdnJ4A": [
    { routeId: "BMTC:547f8d325735", shortName: "500-D" },
    { routeId: "BMTC:5ec999e42040", shortName: "V-500D" },
  ],
  "6fsNmFMo": [
    { routeId: "BMTC:3d1160264615", shortName: "300-E" },
    { routeId: "BMTC:c82fc564c16f", shortName: "290-E" },
  ],
  "3GQJEct5": [
    { routeId: "BMTC:7b52009b64fd", shortName: "12" },
    { routeId: "BMTC:0bbf9a9ecba4", shortName: "V-500CA" },
  ],
  "2fBAvg3P": [
    { routeId: "BMTC:f47aea8bdcbd", shortName: "143" },
    { routeId: "BMTC:828f720439ce", shortName: "215" },
  ],
  "9gYYnZ8P": [
    { routeId: "BMTC:870ac91a7650", shortName: "60-A" },
    { routeId: "BMTC:1f673338423b", shortName: "500-A" },
  ],
  D5UFTWZD: [
    { routeId: "BMTC:1f673338423b", shortName: "500-A" },
    { routeId: "BMTC:870ac91a7650", shortName: "60-A" },
  ],
  Jv5anQS2: [
    { routeId: "BMTC:3d1160264615", shortName: "300-E" },
    { routeId: "BMTC:0bbf9a9ecba4", shortName: "V-500CA" },
  ],
  "7UxKfO00": [
    { routeId: "BMTC:870ac91a7650", shortName: "60-A" },
    { routeId: "BMTC:8b7778e3b9e9", shortName: "401-K" },
  ],
  "08iLxddU": [
    { routeId: "BMTC:e7f6c900c54f", shortName: "410-FA" },
    { routeId: "BMTC:be629044cd9a", shortName: "90-E" },
  ],
  "0gzsjuFR": [
    { routeId: "BMTC:1f673338423b", shortName: "500-A" },
    { routeId: "BMTC:f4844a9f4e95", shortName: "144-E" },
  ],
};

function haversineMeters(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const R = 6371000;
  const toRad = (deg: number) => (deg * Math.PI) / 180;
  const dLat = toRad(lat2 - lat1);
  const dLon = toRad(lon2 - lon1);
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

function baseWeightFor(priority: PriorityClass): number {
  return PRIORITY_OPTIONS.find((p) => p.id === priority)?.baseWeight ?? 1.0;
}

const mockRequests = new Map<
  string,
  QueueRequestView & { initialRank: number; initialEtaSec: number }
>();

const GUEST_WORDS = ["Teal", "Banyan", "Silk", "Kaveri", "Metro", "Nandi", "Lalbagh"];

export const mockBackend = {
  async guestLogin(priorityClass: PriorityClass = "general"): Promise<LoginResponse> {
    const word = GUEST_WORDS[Math.floor(Math.random() * GUEST_WORDS.length)];
    const suffix = Math.floor(100 + Math.random() * 900);
    const subjectId = `mock-pax-${crypto.randomUUID().slice(0, 8)}`;
    return {
      access_token: `mock-jwt-${subjectId}-${priorityClass}`,
      token_type: "Bearer",
      role: "passenger",
      subject_id: subjectId,
      display_name: `${word} Rider ${suffix}`,
    };
  },

  async login(passengerId?: string, priorityClass: PriorityClass = "general"): Promise<LoginResponse> {
    const subjectId = passengerId?.trim() || `mock-pax-${crypto.randomUUID().slice(0, 8)}`;
    return {
      access_token: `mock-jwt-${subjectId}-${priorityClass}`,
      token_type: "Bearer",
      role: "user",
      subject_id: subjectId,
      display_name: "Anonymous Passenger",
    };
  },

  async listStops(params?: {
    search?: string;
    lat?: number;
    lon?: number;
    radius_m?: number;
  }): Promise<StopWithCrowd[]> {
    const q = params?.search?.trim().toLowerCase();
    const hasGeo = params?.lat != null && params?.lon != null;
    const radius = params?.radius_m ?? 2500;

    let candidates = MOCK_STOPS.map((stop) => ({
      stop,
      dist: hasGeo
        ? haversineMeters(params!.lat!, params!.lon!, stop.stop_lat, stop.stop_lon)
        : 0,
    }));

    if (q) {
      candidates = candidates.filter(
        ({ stop }) =>
          stop.stop_name.toLowerCase().includes(q) ||
          stop.stop_id.toLowerCase().includes(q) ||
          (stop.ward?.toLowerCase().includes(q) ?? false),
      );
    }

    if (hasGeo) {
      const within = candidates.filter((c) => c.dist <= radius);
      candidates = within.length > 0 ? within : candidates;
      candidates.sort((a, b) => a.dist - b.dist);
    }

    return candidates.map((c) => c.stop);
  },

  async getStopCrowd(stopId: string): Promise<StopCrowdResponse> {
    const found = MOCK_STOPS.find((s) => s.stop_id === stopId);
    const snap = found?.latest_crowd ?? makeSnapshot(stopId, 12, 0, 28, 220, 0.2);
    return {
      stop_id: stopId,
      current: { ...snap, ts: new Date().toISOString() },
      history: [snap],
    };
  },

  async getStopEtas(stopId: string, createdAtIso?: string): Promise<BusArrivalEta[]> {
    const routes = MOCK_STOP_ROUTES[stopId] ?? [
      { routeId: "BMTC:547f8d325735", shortName: "500-D" },
      { routeId: "BMTC:1f673338423b", shortName: "500-A" },
    ];
    const stop = MOCK_STOPS.find((s) => s.stop_id === stopId);
    const stopCpi = stop?.latest_crowd?.cpi ?? 42;
    const elapsedSec = createdAtIso
      ? Math.max(0, Math.floor((Date.now() - Date.parse(createdAtIso)) / 1000))
      : 0;

    return routes.map((r, idx) => {
      const baseEta = 210 + idx * 340;
      const etaSec = Math.max(25, baseEta - (elapsedSec % baseEta));
      const onboard = Math.min(48, Math.max(12, Math.round(stopCpi * 0.55) - idx * 8));
      const capacity = 50;
      const loadPct = Math.round((onboard / capacity) * 1000) / 10;
      return {
        bus_id: `BUS-${r.shortName}-0${idx + 1}`,
        route_id: r.routeId,
        route_short_name: r.shortName,
        eta_sec: etaSec,
        onboard_count: onboard,
        capacity,
        predicted_load_pct: loadPct,
        crowd_band: cpiToBand(loadPct),
      };
    });
  },

  async createQueueRequest(input: {
    stop_id?: string | null;
    lat?: number;
    lon?: number;
    priority_class: PriorityClass;
    passenger_id?: string;
  }): Promise<QueueRequestView> {
    let stopId = input.stop_id ?? null;
    if (!stopId && input.lat != null && input.lon != null) {
      const nearest = await this.listStops({ lat: input.lat, lon: input.lon, radius_m: 10000 });
      stopId = nearest[0]?.stop_id ?? MOCK_STOPS[0].stop_id;
    }
    if (!stopId) {
      stopId = MOCK_STOPS[0].stop_id;
    }
    const stop = MOCK_STOPS.find((s) => s.stop_id === stopId) ?? MOCK_STOPS[0];
    const waiting = stop.latest_crowd?.waiting ?? 14;
    const base = baseWeightFor(input.priority_class);
    // Higher-priority classes start closer to the front of the mock queue
    const estimatedRank =
      input.priority_class === "disabled"
        ? 1
        : input.priority_class === "senior"
          ? Math.max(1, Math.min(3, Math.ceil(waiting * 0.15)))
          : input.priority_class === "student"
            ? Math.max(2, Math.ceil(waiting * 0.4))
            : Math.max(3, Math.ceil(waiting * 0.65));

    const requestId = crypto.randomUUID();
    const createdAt = new Date().toISOString();
    const etas = await this.getStopEtas(stopId, createdAt);
    const nextEta = etas[0]?.eta_sec ?? 240;

    const record: QueueRequestView & { initialRank: number; initialEtaSec: number } = {
      request_id: requestId,
      passenger_id: input.passenger_id ?? null,
      stop_id: stopId,
      route_id: MOCK_STOP_ROUTES[stopId]?.[0]?.routeId ?? null,
      destination_stop_id: null,
      priority_class: input.priority_class,
      status: "waiting",
      bypass_count: 0,
      priority_score: base,
      queue_rank: estimatedRank,
      wait_sec: 0,
      next_bus_eta_sec: nextEta,
      created_at: createdAt,
      served_at: null,
      served_by_bus_id: null,
      initialRank: estimatedRank,
      initialEtaSec: nextEta,
    };
    mockRequests.set(requestId, record);
    return record;
  },

  async getQueueRequest(requestId: string): Promise<QueueRequestView> {
    const rec = mockRequests.get(requestId);
    if (!rec) {
      throw new Error("Queue request not found");
    }
    if (rec.status !== "waiting" && rec.status !== "bypassed") {
      return rec;
    }
    const waitSec = Math.max(0, Math.round((Date.now() - Date.parse(rec.created_at)) / 1000));
    const base = baseWeightFor(rec.priority_class);
    const score = Math.round((base + waitSec / AGING_STEP_SEC) * 100) / 100;
    const rankDrop = Math.floor(waitSec / 20);
    const currentRank = Math.max(1, rec.initialRank - rankDrop);
    const etas = await this.getStopEtas(rec.stop_id, rec.created_at);

    const updated: QueueRequestView = {
      ...rec,
      priority_score: score,
      queue_rank: currentRank,
      wait_sec: waitSec,
      next_bus_eta_sec: etas[0]?.eta_sec ?? rec.initialEtaSec,
    };
    return updated;
  },

  async leaveQueueRequest(requestId: string): Promise<QueueRequestView> {
    const rec = mockRequests.get(requestId);
    if (!rec) {
      throw new Error("Queue request not found");
    }
    rec.status = "cancelled";
    rec.queue_rank = null;
    return { ...rec };
  },
};
