-- Optional TimescaleDB extension and hypertable conversion for TransitPulse.
-- Safe to run on plain PostgreSQL (including Neon): no-ops if timescaledb is unavailable.

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_available_extensions WHERE name = 'timescaledb') THEN
        CREATE EXTENSION IF NOT EXISTS timescaledb;
        PERFORM create_hypertable('bus_positions', 'ts', if_not_exists => TRUE, migrate_data => TRUE);
        PERFORM create_hypertable('tickets', 'issued_at', if_not_exists => TRUE, migrate_data => TRUE);
        PERFORM create_hypertable('sensor_counts', 'ts', if_not_exists => TRUE, migrate_data => TRUE);
        PERFORM create_hypertable('crowd_snapshots', 'ts', if_not_exists => TRUE, migrate_data => TRUE);
    ELSE
        RAISE NOTICE 'timescaledb extension is not available; skipping hypertable creation.';
    END IF;
END
$$;
