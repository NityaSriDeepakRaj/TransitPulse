
## GTFS  (2026-12-12 17:53)
- Loaded: 10171 stops, 5005 routes, 67343 trips, 2126568 stop_times
- Dropped 1221 stops with missing or out-of-Bengaluru coordinates
- Merged 3531 duplicate stops (same name within 50 m)
- Dropped 33698 stop_times pointing to removed stops or unknown trips
- Removed 520 consecutive repeated stops inside trips
- Dropped 0 trips with decreasing arrival times
- Dropped 21 trips with fewer than 2 valid stops
- After cleaning: 4996 routes, 67274 trips, 2092329 stop_times
- Pilot filter: kept the top 15 routes by stop count and trip count
- Pilot network: 15 routes, 779 stops, 2284 trips
- Kept 43 shapes

## Snap  (2026-12-12 17:53)
- 851 OpenCity stops in Bengaluru bbox
- 258 matched to a GTFS stop within 50 m (GTFS is the master)
- 593 unmatched (old or removed stops; ignore, or review manually)

## Wards  (2026-12-12 17:53)
- 198 rows in, 198 wards out (dropped blanks, zero populations, merged duplicate names)
- Weights normalized to sum to 1. Census 2011 is outdated, so use them as RELATIVE demand only.
- Weight range: 0.00251 to 0.01129

## Stop weights  (2026-12-12 18:02)
- 779 pilot stops assigned to 111 wards by nearest ward centroid (approximate: wards are irregular shapes)
- w_ward = ward population share split evenly across pilot stops in the ward; w_ward_routes also multiplies by routes through the stop
- Both weight columns sum to 1 across the pilot network. Use as RELATIVE demand; scale to real daily riders in the simulator.
- Median distance to assigned ward centroid: 981 m (large values mean a shaky ward match)

## Snap  (2026-12-12 18:16)
- 851 OpenCity stops in Bengaluru bbox
- 258 matched to a GTFS stop within 50 m (GTFS is the master)
- 593 unmatched (old or removed stops; ignore, or review manually)

## Stop weights  (2026-12-12 18:16)
- 779 pilot stops; 230 lie more than 3000 m from any ward centroid and are marked outside_wards (given the median stop weight)
- Other 549 stops assigned to 108 wards by nearest ward centroid (approximate: wards are irregular shapes)
- w_ward = ward population share split evenly across pilot stops in the ward; w_ward_routes also multiplies by routes through the stop
- Both weight columns sum to 1 across the pilot network. Use as RELATIVE demand; scale to real daily riders in the simulator.
- Median distance to assigned ward centroid: 981 m (large values mean a shaky ward match)

## GTFS  (2026-12-12 18:28)
- Loaded: 10171 stops, 5005 routes, 67343 trips, 2126568 stop_times
- Dropped 1221 stops with missing or out-of-Bengaluru coordinates
- Merged 3531 duplicate stops (same name within 50 m)
- Dropped 33698 stop_times pointing to removed stops or unknown trips
- Removed 520 consecutive repeated stops inside trips
- Dropped 0 trips with decreasing arrival times
- Dropped 21 trips with fewer than 2 valid stops
- After cleaning: 4996 routes, 67274 trips, 2092329 stop_times
- Core filter: 2748 routes stay within 18.0 km of Majestic
- Hub 'kempegowda bus station': 3 routes chosen
- Hub 'shivajinagara': 3 routes chosen
- Hub 'kr market': 3 routes chosen
- Hub 'silk board': 3 routes chosen
- Hub 'banashankari': 3 routes chosen
- Hub 'basavanagudi': 3 routes chosen
- Hub 'bull temple': 1 routes chosen
- Hub 'national college': 3 routes chosen
- Hub 'kr pura': 3 routes chosen
- Hub 'tin factory': 3 routes chosen
- Hub 'jayanagara': 3 routes chosen
- Pilot by hubs: 24 routes in total
- Pilot network: 24 routes, 646 stops, 5449 trips
- Kept 49 shapes

## Snap  (2026-12-12 18:29)
- 851 OpenCity stops in Bengaluru bbox
- 206 matched to a GTFS stop within 50 m (GTFS is the master)
- 645 unmatched (old or removed stops; ignore, or review manually)

## Stop weights  (2026-12-12 18:30)
- 646 pilot stops; 0 lie more than 3000 m from any ward centroid and are marked outside_wards (given the median stop weight)
- Other 646 stops assigned to 129 wards by nearest ward centroid (approximate: wards are irregular shapes)
- w_ward = ward population share split evenly across pilot stops in the ward; w_ward_routes also multiplies by routes through the stop
- Both weight columns sum to 1 across the pilot network. Use as RELATIVE demand; scale to real daily riders in the simulator.
- Median distance to assigned ward centroid: 620 m (large values mean a shaky ward match)

## GTFS  (2026-12-12 22:32)
- Loaded: 10171 stops, 5005 routes, 67343 trips, 2126568 stop_times
- Dropped 1221 stops with missing or out-of-Bengaluru coordinates
- Merged 3531 duplicate stops (same name within 50 m)
- Dropped 33698 stop_times pointing to removed stops or unknown trips
- Removed 520 consecutive repeated stops inside trips
- Dropped 0 trips with decreasing arrival times
- Dropped 21 trips with fewer than 2 valid stops
- After cleaning: 4996 routes, 67274 trips, 2092329 stop_times
- Core filter: 2748 routes stay within 18.0 km of Majestic
- Hub 'kempegowda bus station': 3 routes chosen
- Hub 'shivajinagara': 3 routes chosen
- Hub 'kr market': 3 routes chosen
- Hub 'silk board': 3 routes chosen
- Hub 'banashankari': 3 routes chosen
- Hub 'basavanagudi': 3 routes chosen
- Hub 'bull temple': 1 routes chosen
- Hub 'national college': 3 routes chosen
- Hub 'kr pura': 3 routes chosen
- Hub 'tin factory': 3 routes chosen
- Hub 'jayanagara': 3 routes chosen
- Pilot by hubs: 24 routes in total
- Pilot network: 24 routes, 646 stops, 5449 trips
- Built 47 route_patterns (5441/5449 trips mapped), 1405 route_stops, 1366 distinct edges across all trips
- Kept 49 shapes

## Snap  (2026-12-12 22:32)
- 851 OpenCity stops in Bengaluru bbox
- 206 matched to a GTFS stop within 50 m (GTFS is the master)
- 645 unmatched (old or removed stops; ignore, or review manually)

## Wards  (2026-12-12 22:32)
- 198 rows in, 198 wards out (dropped blanks, zero populations, merged duplicate names)
- Weights normalized to sum to 1. Census 2011 is outdated, so use them as RELATIVE demand only.
- Weight range: 0.00251 to 0.01129

## Stop weights  (2026-12-12 22:32)
- 646 pilot stops; 0 lie more than 3000.0 m from any ward centroid and are marked outside_wards (given the median stop weight)
- Other 646 stops assigned to 129 wards by nearest ward centroid (approximate: wards are irregular shapes)
- w_ward = ward population share split evenly across pilot stops in the ward; w_ward_routes also multiplies by routes through the stop
- Both weight columns sum to 1 across the pilot network. Use as RELATIVE demand; scale to real daily riders in the simulator.
- Median distance to assigned ward centroid: 620 m (large values mean a shaky ward match)
