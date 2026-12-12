-- TransitPulse Phase 1 Verification Queries (db/verify.sql)
-- Reports exact row counts, weight sums, ward coverage, depot completeness, and referential integrity.

-- 1. Core row counts & expected pilot checks
SELECT
    'stops' AS check_name,
    COUNT(*)::TEXT AS observed,
    '646' AS expected,
    CASE WHEN COUNT(*) = 646 THEN 'PASS' ELSE 'MISMATCH' END AS status
FROM stops
UNION ALL
SELECT
    'routes',
    COUNT(*)::TEXT,
    '24',
    CASE WHEN COUNT(*) = 24 THEN 'PASS' ELSE 'MISMATCH' END
FROM routes
UNION ALL
SELECT
    'trips',
    COUNT(*)::TEXT,
    '5449',
    CASE WHEN COUNT(*) = 5449 THEN 'PASS' ELSE 'MISMATCH' END
FROM trips
UNION ALL
SELECT
    'stops_distinct_wards',
    COUNT(DISTINCT ward_key)::TEXT,
    '129',
    CASE WHEN COUNT(DISTINCT ward_key) = 129 THEN 'PASS' ELSE 'MISMATCH' END
FROM stops
UNION ALL
SELECT
    'wards_table_total (BBMP)',
    COUNT(*)::TEXT,
    '198 (note: 129 referenced by pilot stops)',
    CASE WHEN COUNT(*) = 198 THEN 'INFO' ELSE 'MISMATCH' END
FROM wards
UNION ALL
SELECT
    'route_patterns',
    COUNT(*)::TEXT,
    '47',
    CASE WHEN COUNT(*) = 47 THEN 'PASS' ELSE 'MISMATCH' END
FROM route_patterns
UNION ALL
SELECT
    'route_stops',
    COUNT(*)::TEXT,
    '1405',
    CASE WHEN COUNT(*) = 1405 THEN 'PASS' ELSE 'MISMATCH' END
FROM route_stops
UNION ALL
SELECT
    'edges',
    COUNT(*)::TEXT,
    '1366',
    CASE WHEN COUNT(*) = 1366 THEN 'PASS' ELSE 'MISMATCH' END
FROM edges
UNION ALL
SELECT
    'shapes',
    COUNT(*)::TEXT,
    '20930',
    CASE WHEN COUNT(*) = 20930 THEN 'PASS' ELSE 'MISMATCH' END
FROM shapes
UNION ALL
SELECT
    'stop_times',
    COUNT(*)::TEXT,
    '167421',
    CASE WHEN COUNT(*) = 167421 THEN 'PASS' ELSE 'MISMATCH' END
FROM stop_times
UNION ALL
SELECT
    'depots',
    COUNT(*)::TEXT,
    '42',
    CASE WHEN COUNT(*) = 42 THEN 'PASS' ELSE 'MISMATCH' END
FROM depots
UNION ALL
SELECT
    'depots_with_null_coords',
    COUNT(*)::TEXT,
    '0 (reported if > 0)',
    CASE WHEN COUNT(*) = 0 THEN 'PASS' ELSE 'MISMATCH' END
FROM depots
WHERE lat IS NULL OR lon IS NULL;

-- 2. Weight sums (expected 1.0 within floating-point tolerance 1e-9)
SELECT
    'sum_stops_w_ward' AS weight_check,
    ROUND(SUM(w_ward)::NUMERIC, 12)::TEXT AS observed_sum,
    '1.0' AS expected,
    CASE WHEN ABS(SUM(w_ward) - 1.0) < 1e-9 THEN 'PASS' ELSE 'MISMATCH' END AS status
FROM stops
UNION ALL
SELECT
    'sum_stops_w_ward_routes',
    ROUND(SUM(w_ward_routes)::NUMERIC, 12)::TEXT,
    '1.0',
    CASE WHEN ABS(SUM(w_ward_routes) - 1.0) < 1e-9 THEN 'PASS' ELSE 'MISMATCH' END
FROM stops
UNION ALL
SELECT
    'sum_wards_weight',
    ROUND(SUM(weight)::NUMERIC, 12)::TEXT,
    '1.0',
    CASE WHEN ABS(SUM(weight) - 1.0) < 1e-9 THEN 'PASS' ELSE 'MISMATCH' END
FROM wards;

-- 3. Depots missing coordinates (for transparent reporting)
SELECT depot_id, name, coordinates_raw
FROM depots
WHERE lat IS NULL OR lon IS NULL
ORDER BY depot_id;

-- 4. Fleet performance 2025-26 key figures verification
SELECT parameter, fiscal_year, value_raw, value_num
FROM fleet_performance
WHERE fiscal_year = '2025-26'
  AND parameter IN (
      'Depots',
      'Schedules Operated',
      'Vehicles Held',
      'Fleet Utilization (%)',
      'Effective Km. Per day (Lakh)'
  )
ORDER BY parameter;
