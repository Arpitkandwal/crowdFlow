# Architecture

## Overview

```
                          ┌─────────────────────────┐
   video / image  ──────▶ │   Perception pipeline   │
   or simulation          │ detector → tracker →     │
                          │ zone mapping → density/   │
                          │ flow → risk (hysteresis)  │
                          └────────────┬─────────────┘
                                       │ ZoneState
                                       ▼
   venue.json  ───▶ VenueGraph ──▶ routing_service ──▶ RouteRecommendation
   (nodes/edges)      (NetworkX)   (Dijkstra/A*,           │
                                    multi-factor cost)      │
                                       │                    │
                                       ▼                    ▼
                              recommendation_service ──▶ OperatorAction
                                (rule-based, confidence-gated,   (pending until
                                 always explainable)              approved)
                                       │
                                       ▼
                          FastAPI routes + WebSocket ──▶ React dashboard
```

## Backend layers (`backend/app/`)

- **`domain/`** — enums (`constants.py`) and cross-cutting runtime models (`models.py`:
  `EdgeRuntimeState`, `ZoneObservation`, simulation config/result types) that aren't API
  request/response schemas but are shared by multiple services.
- **`schemas/`** — Pydantic request/response models matching the brief's core data model:
  `venue.py` (`VenueNode`, `VenueEdge`, `VenueGraphDocument`), `detection.py` (`Detection`,
  `ZoneState`), `routing.py` (`RouteRecommendation`, `NoRouteAvailable`), `recommendation.py`
  (`OperatorAction`).
- **`services/`** — the actual logic, one concern per file:
  - `graph_service.py` — loads/validates a venue document, builds a NetworkX `MultiDiGraph`,
    and is the *only* place that decides what's currently walkable (open, unblocked,
    non-closed endpoints). Routing and simulation both go through
    `VenueGraph.walkable_subgraph()` rather than each re-deriving walkability.
  - `routing_service.py` — the multi-factor edge cost function, Dijkstra/A* wrappers, top-k
    alternatives, and two *separate* entry points: `compute_congestion_route` and
    `compute_emergency_route` (restricted to `is_emergency_route` edges and verified-open
    emergency exits). They never share a call path.
  - `density_service.py` / `flow_service.py` / `risk_service.py` — turn a raw
    `ZoneObservation` into density, flow signals, and finally a hysteresis-smoothed
    `ZoneState` with risk level, confidence, data quality, and contributing factors.
    Threshold values come from `configs/thresholds.yaml`, not hard-coded constants.
  - `recommendation_service.py` — the decision table from `ZoneState` (+ optional alternate
    route) to `OperatorAction`(s), always explainable and confidence-gated.
  - `detector_service.py` / `tracking_service.py` / `model_registry.py` — the perception
    layer (see [model-card.md](model-card.md)).
- **`simulation/synthetic_crowd.py`** — deterministic, seeded crowd simulator (see inline
  docstring for the exact flow-capacity model). Independent of the perception layer; used for
  both the demo and reproducible tests.
- **`api/`** — three routers matching the brief's suggested split: `routes_health.py`,
  `routes_venue.py` (venue CRUD + validation + manual override), `routes_analysis.py`
  (frame/simulated analysis, zones, routing, recommendations, metrics, WebSocket).
- **`state.py`** — an in-process `AppState` singleton holding the loaded venue graph, latest
  zone/edge readings, the operator-action store, the active detector, and connected WebSocket
  clients. This is an in-memory MVP store — see [limitations.md](limitations.md).

## Data flow: simulated analysis (the primary demo path)

1. `POST /api/v1/analyze/simulated` runs `synthetic_crowd.run_simulation`, producing
   per-tick `ZoneObservation`s and `EdgeLoadSample`s for every node-zone.
2. Each zone's observations are fed **in tick order** through one shared `RiskEngine`
   instance (so hysteresis works across the full run), producing a final `ZoneState` per zone.
3. Edge congestion (`EdgeRuntimeState`) is derived from the simulation's own edge loads on the
   final tick — exact, not approximated.
4. For each zone's final state, `routing_service.compute_congestion_route` is tried toward the
   nearest verified-open emergency exit to see whether a viable alternate route exists.
5. `recommendation_service.generate_recommendations` turns (zone state, alternate route) into
   one or more `OperatorAction`s, stored pending approval.
6. The result is broadcast over the WebSocket channel and returned to the caller.

## Data flow: real/mock frame analysis

`POST /api/v1/analyze/frame` → `PeopleDetector.detect()` → `CentroidTracker.update()` (assigns
`track_id`s) → detection count for the requested zone becomes a single-camera
`ZoneObservation` → same `RiskEngine.evaluate` → same recommendation path. Camera→zone mapping
comes from `configs/camera_zone_map.json`, or an explicit `zone_id` query parameter.

## Frontend (`frontend/src/`)

- `services/api.ts` — thin fetch wrapper over the REST API.
- `hooks/useLiveUpdates.ts` — WebSocket connection with auto-reconnect; exposes a connection
  status the UI must show (never silently presents stale data as live).
- `components/` — `VenueMap` (inline SVG, risk-colored nodes, route highlighting),
  `ZonePanel`, `RecommendationCard` (approve/reject with required operator ID + explicit
  "Detected" / "Recommended" / "Operator approved" labeling), `RoutePanel`,
  `SimulationControls` (labeled "Simulation only"), `ManualOverridePanel`, `EventLog`.
- `pages/Dashboard.tsx` — composes all of the above and owns the top-level state.

## Why NetworkX + a hand-rolled cost function instead of a routing library

The venue graph is small (tens to low hundreds of nodes for a real venue), so NetworkX's
Dijkstra/A*/`shortest_simple_paths` (for top-k) are more than fast enough, and using them
directly (rather than a specialized routing engine built for road networks) keeps the
multi-factor, live-data-driven cost function easy to read, test, and explain to a
venue-safety reviewer — see the edge cost docstring in `routing_service.py`.
