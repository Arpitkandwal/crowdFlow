# CrowdFlow Decision Support System — Implementation Plan

## 1. Current Repository Findings

- Repository location: `/Users/apple/project`. Not previously a git repository — initialized fresh (`git init`) as the first action of this work.
- Prior contents: a single file, `ROLE.docx` (the source spec this plan implements). No existing code, no existing framework, no existing tests, no existing README.
- Conclusion: this is a greenfield build. There is no existing functionality to preserve or avoid overwriting, so the "do not overwrite existing functionality" constraint has no live consequences today, but will apply to everything built from this point forward across phases.
- Toolchain available in this environment: Python 3.12.9, Node v26.3.0 / npm 11.16.0, git 2.50.1. No GPU assumed; backend must run correctly on CPU-only.

## 2. Proposed Architecture

Backend: FastAPI service in `backend/app`, organized by layer (api / schemas / services / domain / simulation), following the structure specified in the project brief. Core pieces:

- **Domain schemas** (Pydantic v2): `VenueNode`, `VenueEdge`, `Detection`, `ZoneState`, `RouteRecommendation`, `OperatorAction`, plus request/response wrappers.
- **Venue graph** (`graph_service.py`, built on NetworkX `MultiDiGraph`): loads/validates venue JSON, exposes walkable-subgraph views (excluding closed/blocked/over-capacity edges), disconnected-graph detection.
- **Routing** (`routing_service.py`): Dijkstra baseline + A* using a configurable multi-factor edge-cost function (distance, density, capacity penalty, queue delay, risk penalty, closure penalty — closed/blocked edges excluded outright, not just penalized). Separate entry points for normal congestion routing vs. emergency evacuation routing (the latter restricted to `is_emergency_route` edges and open, verified emergency exits only — never auto-selected without operator context).
- **Simulation** (`simulation/synthetic_crowd.py`): deterministic (seeded) synthetic crowd generator producing per-tick zone states and edge loads, used both for the demo and for reproducible tests, independent of any real camera/model.
- **Perception** (`detector_service.py`, `tracking_service.py`): `PeopleDetector` interface with three adapters — `MockDetector` (tests), `SyntheticDetector` (demo/no-camera fallback), `UltralyticsYoloDetector` (real adapter, lazy-loaded, never auto-downloaded). A thin centroid tracker for cross-frame association. Detections are mapped to venue zones via a configurable camera→zone mapping.
- **Density / flow / risk** (`density_service.py`, `flow_service.py`, `risk_service.py`): transparent, configurable threshold-based risk engine (not ML) with hysteresis/smoothing, returning risk level + contributing factors + confidence + data quality + recommended verification step.
- **Recommendations** (`recommendation_service.py`): converts `ZoneState` + routing output into `OperatorAction`s with explanations; always defaults to `no_action` / `request_manual_verification` under low confidence or stale data rather than emitting an unsupported directive. All actions start `approval_status=pending`; nothing is "active" until an operator approves it via the API.
- **API** (`routes_health.py`, `routes_venue.py`, `routes_analysis.py`): the endpoints listed in the brief, plus a WebSocket channel for live zone-state/recommendation pushes (SSE documented as fallback, not built in the MVP unless time allows).
- **Config** (`config.py` + `configs/thresholds.yaml` + `configs/example_venue.json`): all venue-specific and risk-model thresholds are external configuration, not hard-coded; model settings come from environment variables (`MODEL_PROVIDER`, `MODEL_NAME`, `MODEL_REVISION`, `HF_TOKEN`, `DEVICE`, confidence/image-size thresholds).

Frontend: Vite + React + TypeScript dashboard in `frontend/src`, using Leaflet-free custom SVG venue map (simpler, zero extra CDN dependency for an offline-capable MVP — documented as a deviation with rationale) showing zones colored by risk, routes, recommendation cards with approve/reject controls, and explicit "Detected / Predicted / Recommended / Operator approved / Stale data / Simulation only" labels.

## 3. Files To Create Or Modify

All new (greenfield). Following the structure given in the brief under `backend/`, `frontend/`, `configs/`, `data/`, `models/`, `docs/`, `scripts/`. No existing files are modified except `ROLE.docx`, which is left untouched.

## 4. Assumptions

- No real venue footage, camera hardware, or GPU is available in this environment. All perception is exercised through the mock/synthetic detector paths; the Ultralytics YOLO adapter is implemented for real use but not exercised against a downloaded checkpoint here (per "do not download very large models automatically without asking or documenting the requirement" — this is documented in `docs/model-card.md` as a manual opt-in step).
- "Directed and bidirectional" edges are modeled as: a bidirectional `VenueEdge` is expanded into two directed edges internally in the graph, keeping the schema's edge list as the source of truth.
- Multi-camera identity fusion (deduplicating people seen by two cameras) is out of scope for the MVP; each camera's contribution is labeled as an independent estimate, per the brief's explicit fallback allowance.
- "Emergency evacuation routing" in this MVP means: a separate routing function restricted to open, `is_emergency_route` edges and nodes verified `is_open`/not blocked, always flagged `requires_operator_approval=True` and never auto-dispatched — full integration with a real emergency-management system is out of scope and called out in `docs/limitations.md`.
- Frontend map uses inline SVG rather than Leaflet to avoid a tile-server/CDN dependency for a local demo; this is a deliberate, documented substitution of "another suitable 2D map library" as explicitly permitted by the brief.

## 5. Risks

- Scope is very large (perception, graph routing, simulation, risk engine, API, WebSocket, dashboard, tests, docs) — mitigated by strict phase ordering matching the brief and running/fixing tests at the end of each phase before moving on.
- Safety-sensitive logic (emergency routing, exit blocking, stale-data handling) is the highest-consequence code in the system — mitigated by dedicated tests for closed/blocked-edge exclusion, no-route behavior, and stale-data behavior, and by never letting routing code silently fall back to an unsafe default.
- YOLO/PyTorch/Ultralytics are heavy dependencies; installing them in this environment may be slow or fail offline — mitigated by making them optional imports behind the detector interface so the rest of the system (tests, routing, simulation, API) works without them installed.

## 6. Test Strategy

- `pytest` + FastAPI `TestClient`, deterministic fixed-seed synthetic data for anything involving randomness.
- Cover the 20 minimum tests from the brief (schema validation, invalid-graph rejection, closed/blocked exclusion, Dijkstra correctness, A*/Dijkstra consistency, density/inflow/outflow, risk thresholds + hysteresis, stale-data behavior, no-route behavior, low-confidence behavior, recommendation generation, approval/rejection flow, mock detector behavior, API error handling, simulation determinism, secret non-exposure, end-to-end simulated scenario), plus randomized/property-style tests for disconnected graphs, all-routes-closed, and extreme density.
- Run `pytest` at the end of every phase; do not proceed to the next phase with failing tests.

## 7. First Implementation Milestone

Phase 1: finalize this plan, write `docs/architecture.md`, add `backend/app/config.py`, `configs/thresholds.yaml`, `configs/example_venue.json`, implement the domain schemas (`VenueNode`, `VenueEdge`, `Detection`, `ZoneState`, `RouteRecommendation`, `OperatorAction`), implement venue graph loading + validation (`graph_service.py`) with `test_graph.py` passing, covering: valid load, invalid edge references, invalid coordinates, non-positive lengths/capacities, duplicate IDs, disconnected-graph detection, closed/blocked exclusion.
