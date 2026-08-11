# API Reference

Base URL: `http://localhost:8000`. Interactive OpenAPI docs at `/docs`. All venue-scoped
endpoints operate on the single venue loaded at startup from `VENUE_CONFIG_PATH`.

## Health

### `GET /health`

```json
{"status": "ok", "timestamp": "...", "venue_id": "demo-arena-01", "model_provider": "synthetic", "model_is_real": false}
```

## Venue

### `GET /api/v1/venue`

Returns the currently loaded `VenueGraphDocument` (nodes + edges), reflecting any manual
overrides applied since startup.

### `POST /api/v1/venue/validate`

Body: a venue JSON document. Does **not** load it into the running app — just checks it.
Returns `200 {"valid": true, ...counts}` or `422 {"valid": false, "reason": "..."}`.

### `POST /api/v1/venue/override`

A manual operator control — marks a node/edge open/closed/blocked in the live in-memory
graph. Every call is attributed and logged (`manual_override` log event).

```json
{
  "target_type": "edge",
  "target_id": "e-junction-concession1",
  "is_blocked": true,
  "operator_id": "ops-lead",
  "note": "spill at concession stand"
}
```

`target_type` is `"node"` or `"edge"`. `is_open` and (edge-only) `is_blocked` are both
optional — set whichever you want to change. Returns `404` for an unknown target.

## Analysis

### `POST /api/v1/analyze/frame`

Query params: `camera_id` (required), `zone_id` (required unless `camera_id` is in
`configs/camera_zone_map.json`), `area_square_meters` (optional, defaults to 30). Optional
multipart file field `file` — a real detector (`MODEL_PROVIDER=ultralytics`) requires it;
mock/synthetic detectors ignore it. Runs detection → tracking → a single-camera
`ZoneObservation` → risk evaluation → recommendation generation, updates app state, and
broadcasts over the WebSocket.

### `POST /api/v1/analyze/simulated`

Body: a `SimulationConfig` (see `backend/app/domain/models.py` or the OpenAPI schema) — 
`sources`, `destinations`, `duration_seconds`, `tick_seconds`, `seed`, and optional
`closed_edge_ids` / `density_noise_std` / `sensor_delay_ticks` / `missing_data_probability`.
Runs the full simulated pipeline described in [architecture.md](architecture.md) and returns
a result summary, final zone states, and generated recommendations.

```json
{
  "sources": [{"node_id": "gate-a", "arrival_rate_per_minute": 300}],
  "destinations": [{"node_id": "exit-main", "weight": 1.0}],
  "duration_seconds": 180,
  "tick_seconds": 5,
  "seed": 42
}
```

## Zones

### `GET /api/v1/zones`

List of the latest `ZoneState` for every zone with at least one observation so far (empty
list before any analysis has run).

### `GET /api/v1/zones/{zone_id}`

`404` if the zone id isn't a known venue node, or if no observation exists for it yet.

## Routing

### `POST /api/v1/routes/recommend`

```json
{"origin_node_id": "gate-a", "destination_node_id": "exit-main", "algorithm": "dijkstra", "top_k": 1}
```

For emergency evacuation routing, set `"route_kind": "emergency_evacuation"` and omit
`destination_node_id` to auto-select the nearest verified-open emergency exit.

Response is always `200` — a missing route is a normal, expected outcome, not a server error:

```json
{"available": true, "routes": [ { "route_node_ids": [...], "confidence": 0.75, "explanation": "...", ... } ]}
```
```json
{"available": false, "routes": [], "no_route": {"reason": "...", "recommend_manual_intervention": true}}
```

## Recommendations

### `GET /api/v1/recommendations?approval_status=pending`

`approval_status` filter is optional (`pending` | `approved` | `rejected` | `expired`).

### `POST /api/v1/recommendations/{id}/approve` / `POST /api/v1/recommendations/{id}/reject`

Body: `{"operator_id": "op-1", "note": "optional"}`. `404` for an unknown id. Broadcasts
`recommendation_approved` / `recommendation_rejected` over the WebSocket.

## Metrics

### `GET /api/v1/metrics`

Model identity, inference latency (avg/p95 over the last 500 samples), zone/recommendation
counts, stale-zone percentage, connected WebSocket client count.

## Live updates: `WebSocket /api/v1/ws/updates`

**Note the path is nested under `/api/v1`**, not `/ws/updates`. On connect, sends an
`event_type: "snapshot"` with the current zone states, then pushes an envelope on every
zone update, simulation completion, and approval/rejection:

```json
{
  "event_type": "zone_state_update",
  "timestamp": "...",
  "venue_id": "demo-arena-01",
  "data_quality": "good",
  "model_version": "synthetic:synthetic-rng-detector",
  "payload": { "zone_state": {...}, "actions": [...] }
}
```

Client → server messages are ignored (the connection is kept alive by any inbound text
frame, e.g. a ping); the server never expects commands over this channel.

## Error format

Domain errors (`VenueGraphError`, `RoutingError`, `SimulationError`) are caught globally and
returned as `422 {"error": "<type>", "detail": "<message>"}`. A failed real-model load is
`503 {"error": "model_load_error", "detail": "..."}`. Standard FastAPI validation errors
(malformed request bodies) return the default `422` shape with a `detail` array.
