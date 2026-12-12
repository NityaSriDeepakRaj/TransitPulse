# TransitPulse Real-Time Event Contract (`contracts/events.md`)

WebSocket event schemas and channel routing between the **Simulator**, **Backend**, and the **User**, **Driver**, and **Admin** applications.

---

## 1. WebSocket Endpoints & Auth

All WebSocket connections authenticate via query parameter `?token=<JWT>` or `Authorization: Bearer <JWT>` header during the HTTP upgrade handshake.

| Endpoint | Allowed Roles | Direction | Purpose |
| --- | --- | --- | --- |
| `/ws/ingest/simulator` | `simulator`, `admin` | Simulator → Backend (and Ack ←) | High-frequency telemetry, tickets, sensor counts, and anomaly ground-truth labels |
| `/ws/user` | `user`, `admin` | Bidirectional (Subscribe / Updates) | Live bus positions, stop CPI/wait snapshots, and queue request status |
| `/ws/driver` | `driver`, `admin` | Bidirectional (Subscribe / Alerts) | Assigned bus/route updates, stop boarding queues, dispatch reassignment orders |
| `/ws/admin` | `admin` | Bidirectional (Subscribe / Control) | Network-wide crowd snapshots, dispatch recommendations, admin decisions, anomalies |

---

## 2. Standard Event Envelope

Every message on any TransitPulse WebSocket uses the following JSON envelope:

```json
{
  "event_id": "550e8400-e29b-41d4-a716-446655440000",
  "event_type": "stop.crowd.updated",
  "version": "1.0",
  "ts": "2026-12-12T13:15:00.000Z",
  "source": "backend",
  "payload": {}
}
```

| Field | Type | Description |
| --- | --- | --- |
| `event_id` | `UUID` string | Unique idempotency identifier for the event |
| `event_type` | string | Dot-delimited event name (listed in Section 4) |
| `version` | string | Contract version (`"1.0"`) |
| `ts` | ISO-8601 UTC timestamp | Event creation/observation timestamp |
| `source` | enum | `simulator` \| `backend` \| `user_app` \| `driver_app` \| `admin_app` |
| `payload` | object | Event-specific payload matching schema below |

---

## 3. Subscription & Control Messages

Clients (`/ws/user`, `/ws/driver`, `/ws/admin`) send control frames to filter which topics they receive:

### `client.subscribe` / `client.unsubscribe`
```json
{
  "event_id": "11111111-1111-4111-8111-111111111111",
  "event_type": "client.subscribe",
  "version": "1.0",
  "ts": "2026-12-12T13:15:00.000Z",
  "source": "user_app",
  "payload": {
    "channels": ["stop:01x746ou", "route:BMTC:547f8d325735"]
  }
}
```

### Channel Naming Rules
| Channel Pattern | Allowed Roles | Events Delivered |
| --- | --- | --- |
| `stop:{stop_id}` | `user`, `driver`, `admin` | `stop.crowd.updated`, `bus.position.updated` (approaching), `queue.request.updated` (aggregate) |
| `route:{route_id}` | `user`, `driver`, `admin` | `bus.position.updated`, `stop.crowd.updated` (stops on route), `anomaly.detected` |
| `request:{request_id}` | `user` (owner), `admin` | `queue.request.updated` (personal rank, priority score, status) |
| `driver:{driver_id}` | `driver` (owner), `admin` | `driver.assignment.updated`, `dispatch.decided` |
| `bus:{bus_id}` | `driver` (assigned), `admin` | `bus.position.updated`, `sensor.count.recorded`, `dispatch.decided`, `driver.assignment.updated`, `anomaly.detected` |
| `network:all` | `admin` | All `stop.crowd.updated`, `bus.position.updated`, `dispatch.recommended`, `dispatch.decided`, `driver.assignment.updated`, `anomaly.detected`, `anomaly.resolved` |

### Heartbeat & Errors
- `system.ping` / `system.pong`: empty `payload: {}`, sent every 30s to keep connections alive.
- `system.error`:
  ```json
  {
    "code": "UNAUTHORIZED_CHANNEL",
    "message": "Driver cannot subscribe to unassigned bus:BUS-999",
    "ref_event_id": "11111111-1111-4111-8111-111111111111"
  }
  ```

---

## 4. Domain Event Payloads

### 4.1 `bus.position.updated`
**Flow:** Simulator → Backend → `route:{route_id}`, `bus:{bus_id}`, `stop:{next_stop_id}`, `network:all`  
**Maps to DB:** `bus_positions`

```json
{
  "bus_id": "BUS-500D-01",
  "route_id": "BMTC:547f8d325735",
  "trip_id": "XmKjlyRh:DE3Gku7p",
  "lat": 12.91779,
  "lon": 77.57278,
  "speed_kmh": 24.5,
  "heading_deg": 90.0,
  "next_stop_id": "01x746ou",
  "stop_sequence": 4,
  "onboard_count": 38,
  "capacity": 50,
  "eta_next_stop_sec": 145
}
```

### 4.2 `sensor.count.recorded`
**Flow:** Simulator / Driver App → Backend → `bus:{bus_id}`, `network:all`  
**Maps to DB:** `sensor_counts`

```json
{
  "sensor_event_id": "a1b2c3d4-e5f6-47a8-9b0c-1d2e3f4a5b6c",
  "bus_id": "BUS-500D-01",
  "stop_id": "01x746ou",
  "route_id": "BMTC:547f8d325735",
  "trip_id": "XmKjlyRh:DE3Gku7p",
  "boarded": 12,
  "alighted": 5,
  "ts": "2026-12-12T13:15:10.000Z"
}
```

### 4.3 `ticket.issued`
**Flow:** Simulator → Backend → `network:all` (admin stream, aggregated)  
**Maps to DB:** `tickets`

```json
{
  "ticket_id": "b2c3d4e5-f6a7-48b9-8c0d-2e3f4a5b6c7d",
  "origin_stop": "01x746ou",
  "destination_stop": "05LRXBvn",
  "bus_id": "BUS-500D-01",
  "route_id": "BMTC:547f8d325735",
  "trip_id": "XmKjlyRh:DE3Gku7p",
  "passenger_id": "c3d4e5f6-a7b8-49c0-9d1e-3f4a5b6c7d8e",
  "issued_at": "2026-12-12T13:15:12.000Z",
  "source": "pass_tap"
}
```
*(Valid `source` values: `"ticket"`, `"pass_tap"`.)*

### 4.4 `stop.crowd.updated`
**Flow:** Backend → `stop:{stop_id}`, `route:{route_id}`, `network:all`  
**Maps to DB:** `crowd_snapshots`

```json
{
  "stop_id": "01x746ou",
  "ts": "2026-12-12T13:15:15.000Z",
  "waiting": 28,
  "unserved": 4,
  "growth_rate": 1.2,
  "cpi": 67.4,
  "wait_p95": 780.0,
  "avg_wait": 412.5,
  "max_wait": 920.0,
  "wait_gini": 0.24,
  "priority_breakdown": {
    "general": 19,
    "senior": 4,
    "disabled": 1,
    "student": 4
  }
}
```

### 4.4b `route.cpi.updated`
**Flow:** Backend CPI updater → `network:all` (Admin App)

```json
{
  "ts": "2026-12-12T13:15:15.000Z",
  "routes": [
    {
      "route_id": "BMTC:547f8d325735",
      "route_short_name": "500-D",
      "avg_cpi": 54.2,
      "max_cpi": 78.9,
      "total_waiting": 112,
      "total_unserved": 14,
      "active_buses": 6
    }
  ]
}
```

### 4.5 `queue.request.created` / `queue.request.updated`
**Flow:** Backend → `request:{request_id}`, `stop:{stop_id}` (counts only for non-owners)  
**Maps to DB:** `queue_requests`

```json
{
  "request_id": "d4e5f6a7-b8c9-40d1-ae2f-4a5b6c7d8e9f",
  "passenger_id": "c3d4e5f6-a7b8-49c0-9d1e-3f4a5b6c7d8e",
  "stop_id": "01x746ou",
  "route_id": "BMTC:547f8d325735",
  "destination_stop_id": "05LRXBvn",
  "priority_class": "senior",
  "status": "bypassed",
  "bypass_count": 1,
  "priority_score": 4.25,
  "queue_rank": 3,
  "created_at": "2026-12-12T13:09:00.000Z",
  "served_at": null,
  "served_by_bus_id": null
}
```
*(Valid `priority_class`: `"general"`, `"senior"`, `"disabled"`, `"student"`. Valid `status`: `"waiting"`, `"boarding"`, `"bypassed"`, `"abandoned"`, `"served"`, `"cancelled"`, `"expired"`.)*

### 4.6 `dispatch.recommended`
**Flow:** Backend → `network:all` (Admin App)  
**Maps to DB:** `dispatch_recommendations`

```json
{
  "recommendation_id": "e5f6a7b8-c9d0-41e2-bf3a-5b6c7d8e9f0a",
  "route_id": "BMTC:547f8d325735",
  "from_route_id": "BMTC:1f673338423b",
  "depot_id": null,
  "bus_id": "BUS-500A-04",
  "score": 81.4,
  "score_breakdown": {
    "target_cpi_norm": 0.88,
    "headway_gap_norm": 0.76,
    "eta_proximity_norm": 0.70,
    "donor_slack_norm": 0.85
  },
  "expected_impact": {
    "expected_cpi_delta": -19.0,
    "expected_crowd_reduction_pct": 25.5,
    "expected_wait_reduction_sec": 240.0,
    "passengers_relieved": 40
  },
  "status": "pending",
  "created_at": "2026-12-12T13:15:20.000Z",
  "expires_at": "2026-12-12T13:20:20.000Z"
}
```

### 4.7 `dispatch.decided`
**Flow:** Backend → `driver:{driver_id}`, `bus:{bus_id}` (Driver App), `network:all` (Admin App), and `/ws/ingest/simulator` (so Simulator executes reassignment)  
**Maps to DB:** `admin_decisions` + `dispatch_recommendations` (also closes old `driver_assignments.valid_to` and emits `driver.assignment.updated` when approved/overridden/manual)

```json
{
  "decision_id": "f6a7b8c9-d0e1-42f3-ca4b-6c7d8e9f0a1b",
  "recommendation_id": "e5f6a7b8-c9d0-41e2-bf3a-5b6c7d8e9f0a",
  "admin_id": "admin-01",
  "action": "approve",
  "reason": "High CPI on 500-D Silk Board corridor",
  "bus_id": "BUS-500A-04",
  "target_route_id": "BMTC:547f8d325735",
  "from_route_id": "BMTC:1f673338423b",
  "override_payload": null,
  "decided_at": "2026-12-12T13:15:45.000Z"
}
```
*(Valid `action`: `"approve"`, `"reject"`, `"override"`, `"manual_dispatch"`.)*

### 4.8 `anomaly.detected` & `anomaly.resolved`
**Flow:** Backend detector → `network:all` (Admin App), `bus:{bus_id}` (Driver App, if bus-scoped)  
**Maps to DB:** `anomalies` (detector output ONLY; never contains ground-truth labels)

```json
{
  "anomaly_id": "a7b8c9d0-e1f2-43a4-db5c-7d8e9f0a1b2c",
  "type": "bus_bunching",
  "bus_id": "BUS-500D-02",
  "route_id": "BMTC:547f8d325735",
  "stop_id": "01x746ou",
  "severity": "high",
  "detected_at": "2026-12-12T13:16:00.000Z",
  "resolved_at": null,
  "details": {
    "leading_bus_id": "BUS-500D-01",
    "headway_sec": 45,
    "scheduled_headway_sec": 600
  }
}
```
*(Valid `type`: `"bus_bunching"`, `"ghost_bus"`, `"sudden_surge"`, `"sensor_ticket_mismatch"`, `"missing_tickets"`, `"slow_ticketing"`, `"over_travel"`, `"sensor_fault"`, `"off_route"`, `"extended_dwell"`, `"other"`. Valid `severity`: `"low"`, `"medium"`, `"high"`, `"critical"`.)*

### 4.8b `anomaly.ground_truth.injected` (Evaluation-Only)
**Flow:** Simulator → `anomaly_ground_truth` table / `<run>_ground_truth.jsonl` (offline evaluation ONLY)  
**Isolation rule:** Backend services and anomaly detectors MUST NEVER subscribe to or read `anomaly_ground_truth` or `anomaly.ground_truth.injected` events.

### 4.9 `driver.assignment.updated`
**Flow:** Backend → `driver:{driver_id}`, `bus:{bus_id}` (Driver App), `network:all` (Admin App)  
**Maps to DB:** `driver_assignments` (emitted when an assignment is created or rotated after an admin dispatch decision)

```json
{
  "assignment_id": "11223344-5566-4778-899a-bcdef0123456",
  "driver_id": "drv-04",
  "bus_id": "BUS-500A-04",
  "route_id": "BMTC:547f8d325735",
  "trip_id": "XmKjlyRh:DE3Gku7p",
  "valid_from": "2026-12-12T13:15:45.000Z",
  "valid_to": null,
  "reason": "dispatch_approved"
}
```
*(Valid `reason`: `"scheduled"`, `"dispatch_approved"`, `"manual_dispatch"`, `"shift_change"`.)*
