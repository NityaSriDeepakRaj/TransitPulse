-- TransitPulse Database Schema (Plain PostgreSQL 15+ / Neon compatible)
-- Grounded in data/cleaned/*.csv and data/reference/*.csv
-- Optional TimescaleDB hypertables live in db/timescale_optional.sql.
-- Privacy invariant: NO personally identifiable information (PII) is stored for passengers.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- ============================================================================
-- 1. STATIC REFERENCE & GTFS NETWORK TABLES
-- ============================================================================

-- Source: data/cleaned/ward_weights.csv (ward_key, ward, population, weight)
CREATE TABLE IF NOT EXISTS wards (
    ward_key    TEXT PRIMARY KEY,
    ward        TEXT NOT NULL,
    population  INTEGER NOT NULL CHECK (population >= 0),
    weight      DOUBLE PRECISION NOT NULL CHECK (weight >= 0.0 AND weight <= 1.0)
);

-- Source: data/reference/depots.csv (Depots, Name, Mobile_Number, E_mail, Coordinates)
-- Note: 3 depots in source CSV have empty Coordinates, so lat/lon are nullable.
CREATE TABLE IF NOT EXISTS depots (
    depot_id        TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    mobile_number   TEXT,
    email           TEXT,
    lat             DOUBLE PRECISION CHECK (lat IS NULL OR lat BETWEEN -90 AND 90),
    lon             DOUBLE PRECISION CHECK (lon IS NULL OR lon BETWEEN -180 AND 180),
    coordinates_raw TEXT
);

-- Source: data/reference/fleet_performance.csv (unpivoted parameter x fiscal_year)
CREATE TABLE IF NOT EXISTS fleet_performance (
    parameter   TEXT NOT NULL,
    fiscal_year TEXT NOT NULL,
    value_raw   TEXT,
    value_num   DOUBLE PRECISION,
    PRIMARY KEY (parameter, fiscal_year)
);

-- Source: data/cleaned/stops.csv merged with data/cleaned/stop_weights.csv
CREATE TABLE IF NOT EXISTS stops (
    stop_id                 TEXT PRIMARY KEY,
    stop_code               TEXT,
    stop_name               TEXT NOT NULL,
    stop_desc               TEXT,
    stop_lat                DOUBLE PRECISION NOT NULL CHECK (stop_lat BETWEEN -90 AND 90),
    stop_lon                DOUBLE PRECISION NOT NULL CHECK (stop_lon BETWEEN -180 AND 180),
    zone_id                 TEXT,
    stop_url                TEXT,
    location_type           SMALLINT,
    parent_station          TEXT,
    platform_code           TEXT,
    wheelchair_boarding     SMALLINT,
    -- Demand weighting columns from stop_weights.csv
    ward                    TEXT,
    ward_key                TEXT REFERENCES wards(ward_key) ON DELETE SET NULL,
    outside_wards           BOOLEAN NOT NULL DEFAULT FALSE,
    n_routes                DOUBLE PRECISION DEFAULT 0 CHECK (n_routes >= 0),
    stops_in_ward           INTEGER CHECK (stops_in_ward >= 0),
    dist_to_ward_centroid_m DOUBLE PRECISION CHECK (dist_to_ward_centroid_m >= 0),
    w_ward                  DOUBLE PRECISION DEFAULT 0 CHECK (w_ward >= 0),
    w_ward_routes           DOUBLE PRECISION DEFAULT 0 CHECK (w_ward_routes >= 0)
);

CREATE INDEX IF NOT EXISTS idx_stops_ward_key ON stops (ward_key);
CREATE INDEX IF NOT EXISTS idx_stops_geo ON stops (stop_lat, stop_lon);

-- Source: data/cleaned/routes.csv
CREATE TABLE IF NOT EXISTS routes (
    route_id            TEXT PRIMARY KEY,
    agency_id           TEXT NOT NULL DEFAULT 'BMTC',
    route_short_name    TEXT NOT NULL,
    route_long_name     TEXT NOT NULL,
    route_desc          TEXT,
    route_type          INTEGER NOT NULL DEFAULT 3,
    route_url           TEXT
);

CREATE INDEX IF NOT EXISTS idx_routes_short_name ON routes (route_short_name);

-- Source: data/cleaned/route_patterns.csv (up to 2 dominant directional patterns per route)
CREATE TABLE IF NOT EXISTS route_patterns (
    pattern_id      TEXT PRIMARY KEY,
    route_id        TEXT NOT NULL REFERENCES routes(route_id) ON DELETE CASCADE,
    direction_id    SMALLINT CHECK (direction_id IN (0, 1)),
    n_trips         INTEGER NOT NULL CHECK (n_trips >= 1)
);

CREATE INDEX IF NOT EXISTS idx_route_patterns_route ON route_patterns (route_id, direction_id);

-- Source: data/cleaned/route_stops.csv
CREATE TABLE IF NOT EXISTS route_stops (
    route_id        TEXT NOT NULL REFERENCES routes(route_id) ON DELETE CASCADE,
    pattern_id      TEXT NOT NULL REFERENCES route_patterns(pattern_id) ON DELETE CASCADE,
    stop_id         TEXT NOT NULL REFERENCES stops(stop_id) ON DELETE CASCADE,
    stop_sequence   INTEGER NOT NULL CHECK (stop_sequence >= 1),
    PRIMARY KEY (route_id, pattern_id, stop_sequence)
);

CREATE INDEX IF NOT EXISTS idx_route_stops_stop_id ON route_stops (stop_id, route_id);
CREATE INDEX IF NOT EXISTS idx_route_stops_pattern ON route_stops (pattern_id, stop_sequence);

-- Source: data/cleaned/trips.csv
CREATE TABLE IF NOT EXISTS trips (
    trip_id                 TEXT PRIMARY KEY,
    route_id                TEXT NOT NULL REFERENCES routes(route_id) ON DELETE CASCADE,
    pattern_id              TEXT REFERENCES route_patterns(pattern_id) ON DELETE SET NULL,
    service_id              TEXT NOT NULL,
    trip_headsign           TEXT,
    trip_short_name         TEXT,
    direction_id            SMALLINT CHECK (direction_id IN (0, 1)),
    shape_id                TEXT,
    wheelchair_accessible   SMALLINT NOT NULL DEFAULT 0,
    bikes_allowed           SMALLINT NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_trips_route_dir ON trips (route_id, direction_id);
CREATE INDEX IF NOT EXISTS idx_trips_pattern_id ON trips (pattern_id);
CREATE INDEX IF NOT EXISTS idx_trips_shape_id ON trips (shape_id);

-- Source: data/cleaned/edges.csv
CREATE TABLE IF NOT EXISTS edges (
    edge_id     BIGSERIAL PRIMARY KEY,
    route_id    TEXT NOT NULL REFERENCES routes(route_id) ON DELETE CASCADE,
    from_stop   TEXT NOT NULL REFERENCES stops(stop_id) ON DELETE CASCADE,
    to_stop     TEXT NOT NULL REFERENCES stops(stop_id) ON DELETE CASCADE,
    dist_m      DOUBLE PRECISION NOT NULL CHECK (dist_m >= 0)
);

CREATE INDEX IF NOT EXISTS idx_edges_route ON edges (route_id, from_stop, to_stop);

-- Supporting GTFS tables from data/cleaned/shapes.csv and data/cleaned/stop_times.csv
CREATE TABLE IF NOT EXISTS shapes (
    shape_id            TEXT NOT NULL,
    shape_pt_lat        DOUBLE PRECISION NOT NULL CHECK (shape_pt_lat BETWEEN -90 AND 90),
    shape_pt_lon        DOUBLE PRECISION NOT NULL CHECK (shape_pt_lon BETWEEN -180 AND 180),
    shape_pt_sequence   INTEGER NOT NULL CHECK (shape_pt_sequence >= 0),
    shape_dist_traveled DOUBLE PRECISION CHECK (shape_dist_traveled >= 0),
    PRIMARY KEY (shape_id, shape_pt_sequence)
);

CREATE TABLE IF NOT EXISTS stop_times (
    trip_id             TEXT NOT NULL REFERENCES trips(trip_id) ON DELETE CASCADE,
    arrival_time        INTERVAL NOT NULL,
    departure_time      INTERVAL NOT NULL,
    stop_id             TEXT NOT NULL REFERENCES stops(stop_id) ON DELETE CASCADE,
    stop_sequence       INTEGER NOT NULL CHECK (stop_sequence >= 1),
    shape_dist_traveled DOUBLE PRECISION CHECK (shape_dist_traveled >= 0),
    timepoint           SMALLINT DEFAULT 1,
    PRIMARY KEY (trip_id, stop_sequence)
);

CREATE INDEX IF NOT EXISTS idx_stop_times_stop_id ON stop_times (stop_id, arrival_time);

-- ============================================================================
-- 2. ACCOUNTS, FLEET, DRIVER ASSIGNMENTS & LIVE TELEMETRY TABLES
-- ============================================================================

-- Demo/service accounts for admin, driver, and simulator roles.
-- Commuter (`user`) identities remain strictly anonymous in `passengers`.
CREATE TABLE IF NOT EXISTS accounts (
    id              TEXT PRIMARY KEY,
    role            TEXT NOT NULL CHECK (role IN ('admin', 'driver', 'simulator')),
    display_name    TEXT NOT NULL,
    username        TEXT NOT NULL UNIQUE,
    password_hash   TEXT NOT NULL,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_accounts_role ON accounts (role) WHERE is_active = TRUE;

CREATE TABLE IF NOT EXISTS buses (
    bus_id              TEXT PRIMARY KEY,
    depot_id            TEXT REFERENCES depots(depot_id) ON DELETE SET NULL,
    current_route_id    TEXT REFERENCES routes(route_id) ON DELETE SET NULL,
    current_trip_id     TEXT REFERENCES trips(trip_id) ON DELETE SET NULL,
    capacity            INTEGER NOT NULL DEFAULT 50 CHECK (capacity > 0),
    status              TEXT NOT NULL DEFAULT 'active'
                        CHECK (status IN ('active', 'idle', 'reassigned', 'maintenance', 'offline')),
    driver_id           TEXT REFERENCES accounts(id) ON DELETE SET NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_buses_route_status ON buses (current_route_id, status);
CREATE INDEX IF NOT EXISTS idx_buses_driver_id ON buses (driver_id);

-- Time-bounded driver-to-bus/route/trip assignments (`valid_to IS NULL` = active)
CREATE TABLE IF NOT EXISTS driver_assignments (
    assignment_id   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    driver_id       TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    bus_id          TEXT NOT NULL REFERENCES buses(bus_id) ON DELETE CASCADE,
    route_id        TEXT NOT NULL REFERENCES routes(route_id) ON DELETE CASCADE,
    trip_id         TEXT REFERENCES trips(trip_id) ON DELETE SET NULL,
    valid_from      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    valid_to        TIMESTAMPTZ,
    CHECK (valid_to IS NULL OR valid_to >= valid_from)
);

CREATE INDEX IF NOT EXISTS idx_driver_assignments_driver ON driver_assignments (driver_id, valid_from DESC);
CREATE INDEX IF NOT EXISTS idx_driver_assignments_bus ON driver_assignments (bus_id, valid_from DESC);
CREATE UNIQUE INDEX IF NOT EXISTS idx_driver_assignments_active_driver ON driver_assignments (driver_id) WHERE valid_to IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_driver_assignments_active_bus ON driver_assignments (bus_id) WHERE valid_to IS NULL;

-- Time-series GPS & occupancy telemetry (optional TimescaleDB hypertable in db/timescale_optional.sql)
CREATE TABLE IF NOT EXISTS bus_positions (
    ts              TIMESTAMPTZ NOT NULL,
    bus_id          TEXT NOT NULL REFERENCES buses(bus_id) ON DELETE CASCADE,
    route_id        TEXT REFERENCES routes(route_id) ON DELETE SET NULL,
    trip_id         TEXT REFERENCES trips(trip_id) ON DELETE SET NULL,
    lat             DOUBLE PRECISION NOT NULL CHECK (lat BETWEEN -90 AND 90),
    lon             DOUBLE PRECISION NOT NULL CHECK (lon BETWEEN -180 AND 180),
    speed_kmh       DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (speed_kmh >= 0),
    heading_deg     DOUBLE PRECISION CHECK (heading_deg >= 0 AND heading_deg < 360),
    next_stop_id    TEXT REFERENCES stops(stop_id) ON DELETE SET NULL,
    stop_sequence   INTEGER CHECK (stop_sequence >= 1),
    onboard_count   INTEGER NOT NULL DEFAULT 0 CHECK (onboard_count >= 0),
    PRIMARY KEY (bus_id, ts)
);

CREATE INDEX IF NOT EXISTS idx_bus_positions_route_ts ON bus_positions (route_id, ts DESC);

-- ============================================================================
-- 3. ANONYMOUS PASSENGERS, PRIORITY QUEUES, TICKETS & SENSOR COUNTS
-- ============================================================================

-- Strictly anonymous: only UUID + priority_class, zero personal data or raw coordinates.
CREATE TABLE IF NOT EXISTS passengers (
    passenger_id    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    priority_class  TEXT NOT NULL DEFAULT 'general'
                    CHECK (priority_class IN ('general', 'senior', 'disabled', 'student')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS queue_requests (
    request_id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    passenger_id        UUID REFERENCES passengers(passenger_id) ON DELETE SET NULL,
    stop_id             TEXT NOT NULL REFERENCES stops(stop_id) ON DELETE CASCADE,
    route_id            TEXT REFERENCES routes(route_id) ON DELETE SET NULL,
    destination_stop_id TEXT REFERENCES stops(stop_id) ON DELETE SET NULL,
    priority_class      TEXT NOT NULL DEFAULT 'general'
                        CHECK (priority_class IN ('general', 'senior', 'disabled', 'student')),
    status              TEXT NOT NULL DEFAULT 'waiting'
                        CHECK (status IN ('waiting', 'boarding', 'bypassed', 'abandoned', 'served', 'cancelled', 'expired')),
    bypass_count        INTEGER NOT NULL DEFAULT 0 CHECK (bypass_count >= 0),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    served_at           TIMESTAMPTZ,
    served_by_bus_id    TEXT REFERENCES buses(bus_id) ON DELETE SET NULL,
    CHECK (served_at IS NULL OR served_at >= created_at)
);

CREATE INDEX IF NOT EXISTS idx_queue_requests_stop_status ON queue_requests (stop_id, status, created_at);
CREATE INDEX IF NOT EXISTS idx_queue_requests_served_at ON queue_requests (served_at) WHERE status = 'served';

-- Fare validation & pass taps (optional TimescaleDB hypertable in db/timescale_optional.sql)
CREATE TABLE IF NOT EXISTS tickets (
    ticket_id           UUID NOT NULL DEFAULT gen_random_uuid(),
    origin_stop         TEXT NOT NULL REFERENCES stops(stop_id) ON DELETE RESTRICT,
    destination_stop    TEXT REFERENCES stops(stop_id) ON DELETE RESTRICT,
    bus_id              TEXT NOT NULL REFERENCES buses(bus_id) ON DELETE CASCADE,
    route_id            TEXT REFERENCES routes(route_id) ON DELETE SET NULL,
    trip_id             TEXT REFERENCES trips(trip_id) ON DELETE SET NULL,
    passenger_id        UUID REFERENCES passengers(passenger_id) ON DELETE SET NULL,
    issued_at           TIMESTAMPTZ NOT NULL,
    source              TEXT NOT NULL CHECK (source IN ('ticket', 'pass_tap')),
    PRIMARY KEY (ticket_id, issued_at)
);

CREATE INDEX IF NOT EXISTS idx_tickets_bus_ts ON tickets (bus_id, issued_at DESC);
CREATE INDEX IF NOT EXISTS idx_tickets_origin_ts ON tickets (origin_stop, issued_at DESC);

-- Automated passenger counter (APC) / door sensor events (optional TimescaleDB hypertable in db/timescale_optional.sql)
CREATE TABLE IF NOT EXISTS sensor_counts (
    sensor_event_id UUID NOT NULL DEFAULT gen_random_uuid(),
    bus_id          TEXT NOT NULL REFERENCES buses(bus_id) ON DELETE CASCADE,
    stop_id         TEXT NOT NULL REFERENCES stops(stop_id) ON DELETE RESTRICT,
    route_id        TEXT REFERENCES routes(route_id) ON DELETE SET NULL,
    trip_id         TEXT REFERENCES trips(trip_id) ON DELETE SET NULL,
    boarded         INTEGER NOT NULL DEFAULT 0 CHECK (boarded >= 0),
    alighted        INTEGER NOT NULL DEFAULT 0 CHECK (alighted >= 0),
    ts              TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (sensor_event_id, ts)
);

CREATE INDEX IF NOT EXISTS idx_sensor_counts_bus_ts ON sensor_counts (bus_id, ts DESC);
CREATE INDEX IF NOT EXISTS idx_sensor_counts_stop_ts ON sensor_counts (stop_id, ts DESC);

-- ============================================================================
-- 4. CROWD SNAPSHOTS, AI DISPATCH, ADMIN DECISIONS & ANOMALIES
-- ============================================================================

-- Stop-level crowd pressure snapshots (optional TimescaleDB hypertable in db/timescale_optional.sql)
-- Wait times (wait_p95, avg_wait, max_wait) are stored in seconds; growth_rate is in pax/min.
CREATE TABLE IF NOT EXISTS crowd_snapshots (
    stop_id     TEXT NOT NULL REFERENCES stops(stop_id) ON DELETE CASCADE,
    ts          TIMESTAMPTZ NOT NULL,
    waiting     INTEGER NOT NULL DEFAULT 0 CHECK (waiting >= 0),
    unserved    INTEGER NOT NULL DEFAULT 0 CHECK (unserved >= 0),
    growth_rate DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    cpi         DOUBLE PRECISION NOT NULL CHECK (cpi >= 0.0 AND cpi <= 100.0),
    wait_p95    DOUBLE PRECISION NOT NULL DEFAULT 0.0 CHECK (wait_p95 >= 0.0),
    avg_wait    DOUBLE PRECISION CHECK (avg_wait >= 0.0),
    max_wait    DOUBLE PRECISION CHECK (max_wait >= 0.0),
    wait_gini   DOUBLE PRECISION CHECK (wait_gini >= 0.0 AND wait_gini <= 1.0),
    PRIMARY KEY (stop_id, ts)
);

CREATE INDEX IF NOT EXISTS idx_crowd_snapshots_ts_cpi ON crowd_snapshots (ts DESC, cpi DESC);

CREATE TABLE IF NOT EXISTS dispatch_recommendations (
    recommendation_id   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    route_id            TEXT NOT NULL REFERENCES routes(route_id) ON DELETE CASCADE,
    from_route_id       TEXT REFERENCES routes(route_id) ON DELETE SET NULL,
    depot_id            TEXT REFERENCES depots(depot_id) ON DELETE SET NULL,
    bus_id              TEXT NOT NULL REFERENCES buses(bus_id) ON DELETE CASCADE,
    score               DOUBLE PRECISION NOT NULL CHECK (score >= 0.0),
    score_breakdown     JSONB NOT NULL DEFAULT '{}'::jsonb,
    expected_impact     JSONB NOT NULL DEFAULT '{}'::jsonb,
    status              TEXT NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending', 'approved', 'rejected', 'executed', 'expired')),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at          TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_dispatch_rec_status_created ON dispatch_recommendations (status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_dispatch_rec_route ON dispatch_recommendations (route_id, created_at DESC);

CREATE TABLE IF NOT EXISTS admin_decisions (
    decision_id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    recommendation_id   UUID REFERENCES dispatch_recommendations(recommendation_id) ON DELETE SET NULL,
    admin_id            TEXT NOT NULL,
    action              TEXT NOT NULL CHECK (action IN ('approve', 'reject', 'override', 'manual_dispatch')),
    reason              TEXT,
    override_payload    JSONB,
    decided_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_admin_decisions_rec ON admin_decisions (recommendation_id);
CREATE INDEX IF NOT EXISTS idx_admin_decisions_decided_at ON admin_decisions (decided_at DESC);

-- Detector-generated anomalies ONLY (must never hold simulator ground-truth labels).
CREATE TABLE IF NOT EXISTS anomalies (
    anomaly_id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    type                TEXT NOT NULL CHECK (type IN (
                            'bus_bunching',
                            'ghost_bus',
                            'sudden_surge',
                            'sensor_ticket_mismatch',
                            'missing_tickets',
                            'slow_ticketing',
                            'over_travel',
                            'sensor_fault',
                            'off_route',
                            'extended_dwell',
                            'other'
                        )),
    bus_id              TEXT REFERENCES buses(bus_id) ON DELETE SET NULL,
    route_id            TEXT REFERENCES routes(route_id) ON DELETE SET NULL,
    stop_id             TEXT REFERENCES stops(stop_id) ON DELETE SET NULL,
    severity            TEXT NOT NULL DEFAULT 'medium'
                        CHECK (severity IN ('low', 'medium', 'high', 'critical')),
    detected_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    resolved_at         TIMESTAMPTZ,
    details             JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_anomalies_detected_at ON anomalies (detected_at DESC);
CREATE INDEX IF NOT EXISTS idx_anomalies_type_unresolved ON anomalies (type, detected_at DESC) WHERE resolved_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_anomalies_bus_id ON anomalies (bus_id, detected_at DESC);

-- Simulator-injected ground-truth anomaly labels (EVALUATION CODE ONLY).
-- Backend services and anomaly detectors MUST NEVER read from this table.
CREATE TABLE IF NOT EXISTS anomaly_ground_truth (
    anomaly_id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    type                TEXT NOT NULL CHECK (type IN (
                            'missing_tickets',
                            'slow_ticketing',
                            'over_travel',
                            'sensor_fault',
                            'bus_bunching',
                            'ghost_bus',
                            'sudden_surge',
                            'other'
                        )),
    bus_id              TEXT REFERENCES buses(bus_id) ON DELETE SET NULL,
    route_id            TEXT REFERENCES routes(route_id) ON DELETE SET NULL,
    stop_id             TEXT REFERENCES stops(stop_id) ON DELETE SET NULL,
    severity            TEXT NOT NULL DEFAULT 'medium'
                        CHECK (severity IN ('low', 'medium', 'high', 'critical')),
    detected_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    details             JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_anomaly_gt_detected_at ON anomaly_ground_truth (detected_at DESC);
CREATE INDEX IF NOT EXISTS idx_anomaly_gt_type ON anomaly_ground_truth (type, detected_at DESC);
