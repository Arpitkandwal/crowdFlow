# CrowdFlow Decision Support System

A decision-support prototype for venue crowd-density risk, bottleneck prediction, and
operator recommendations (staff deployment, alternate routes, inflow control, advisory
messages). **It does not autonomously control crowds, block emergency exits, or issue
emergency commands.** Every action requires explicit human approval — see
[docs/limitations.md](docs/limitations.md) and the safety notes throughout this README.

For the full requirements this implements and the phase-by-phase build plan, see
[docs/implementation-plan.md](docs/implementation-plan.md). For what's real vs. simulated,
see [Real vs. Simulated](#real-vs-simulated) below.

## Repository layout

```
backend/    FastAPI service: venue graph, routing, simulation, risk, perception, API
frontend/   React + TypeScript operator dashboard (Vite)
configs/    Venue definition, risk thresholds, camera-to-zone mapping
data/       Sample data conventions (see data/README.md)
models/     Where real model weights would live (see models/README.md) — none are committed
docs/       Architecture, API, model card, limitations, deployment
scripts/    CLI demo runner and venue validator
```

## Setup

Requirements: Python 3.11+ (developed on 3.12), Node 18+ (developed on Node 26), npm.

### Backend

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
# Optional — only needed for the real Ultralytics YOLO detector adapter:
# pip install -r backend/requirements-ml.txt
```

### Frontend

```bash
cd frontend
npm install
```

## Environment variables

All read via `backend/app/config.py` (pydantic-settings), optionally from a `.env` file in
`backend/`. None are required for the default (synthetic) demo mode.

| Variable | Default | Notes |
|---|---|---|
| `MODEL_PROVIDER` | `synthetic` | `synthetic` \| `mock` \| `ultralytics`. See [Hugging Face / model config](#configuring-a-model) below. |
| `MODEL_NAME` | `yolov8n` | Local weights path or Ultralytics model alias. Only used when `MODEL_PROVIDER=ultralytics`. |
| `MODEL_REVISION` | `main` | Recorded in logs/metadata; see docs/model-card.md. |
| `HF_TOKEN` | unset | Optional. Never logged, never sent to the frontend. |
| `DEVICE` | `auto` | `auto` \| `cpu` \| `cuda`. |
| `CONFIDENCE_THRESHOLD` | `0.4` | Detector confidence filter. |
| `IMAGE_SIZE` | `640` | Detector inference image size. |
| `STALE_DATA_SECONDS` | `15.0` | A zone reading older than this is marked `stale`. |
| `MIN_CONFIDENCE_FOR_ACTION` | `0.55` | Below this, recommendations downgrade to manual verification. |
| `VENUE_CONFIG_PATH` | `configs/example_venue.json` | |
| `THRESHOLDS_CONFIG_PATH` | `configs/thresholds.yaml` | Risk-model thresholds — venue-specific, must be reviewed by venue-safety staff. |
| `CAMERA_ZONE_MAP_PATH` | `configs/camera_zone_map.json` | |
| `LOG_LEVEL` | `INFO` | |
| `LOG_FRAMES_ENABLED` | `false` | Raw video frames are never logged unless explicitly enabled. |

## Running the backend

```bash
source .venv/bin/activate
cd backend
uvicorn app.main:app --reload --port 8000
```

- Health check: `curl http://localhost:8000/health`
- Interactive API docs: `http://localhost:8000/docs`
- WebSocket live updates: `ws://localhost:8000/api/v1/ws/updates` (note: nested under `/api/v1`)

## Running the frontend

```bash
cd frontend
npm run dev
```

Open `http://localhost:5173`. The Vite dev server proxies `/api/*` (including the WebSocket
upgrade) to `http://127.0.0.1:8000`, so run the backend first.

## Running the CLI demo (no frontend/server needed)

```bash
source .venv/bin/activate
python3 scripts/run_demo.py
```

Loads the example venue, runs a seeded synthetic crowd simulation, evaluates risk, generates
recommendations, and computes a route — printing per-stage timing. See
[Performance](#performance) for representative numbers.

## Validating a venue file

```bash
python3 scripts/validate_venue.py configs/example_venue.json
```

## Running tests

```bash
# Backend (105 tests)
cd backend
source ../.venv/bin/activate
python -m pytest tests/ -v

# Frontend (13 tests)
cd frontend
npm test
```

## Performance

Representative numbers from `scripts/run_demo.py` on this development machine (Apple
Silicon, CPU-only, `MODEL_PROVIDER=synthetic`) — a 12-node/12-edge venue, 180-second/5-second-
tick simulation (36 ticks × 12 zones = 432 observations), all in-process, no network hop:

| Stage | Latency |
|---|---|
| Load + validate venue graph | ~0.6 ms |
| Run synthetic crowd simulation (36 ticks) | ~9.3 ms |
| Evaluate risk for 12 zones across all ticks | ~1.0 ms |
| Generate recommendations for one zone | ~0.04 ms |
| Compute a congestion route (Dijkstra) | ~0.35 ms |

The API layer adds FastAPI/Starlette request overhead on top of these (typically
sub-millisecond to low-single-digit milliseconds locally) plus JSON serialization of the
response. `GET /api/v1/metrics` reports live `inference_latency_ms` (avg/p95 over the last
500 detector calls) once real detections have run. Memory usage was not separately profiled in
this environment (no `psutil`/memory-profiler dependency was added, to keep the dependency
list minimal) — `AppState` holds the full simulation's `zone_observations`/`edge_loads`
history in `last_simulation_result`, which grows with simulation duration and tick
resolution; for very long/high-resolution simulations this is worth watching.

These numbers describe the deterministic services (graph, routing, simulation, risk) with the
synthetic detector — they are **not** representative of real YOLO inference latency, which
depends entirely on hardware, checkpoint size, and image resolution and was not measured here
since no real checkpoint was exercised (see `docs/model-card.md`).

## Configuring a venue

Venues are JSON documents matching `VenueGraphDocument` (see `backend/app/schemas/venue.py`
and `configs/example_venue.json`). Validate any candidate file with
`scripts/validate_venue.py` before pointing `VENUE_CONFIG_PATH` at it. Requirements enforced
at load time: every edge references existing nodes, all lengths/capacities/coordinates are
valid, no duplicate IDs, at least one emergency exit is declared, and the graph is fully
connected.

## Configuring a model

By default (`MODEL_PROVIDER=synthetic`) no model is loaded — detections are seeded-random and
clearly labeled non-real (`ModelInfo.is_real=False`, surfaced in the API and UI). To use a
real YOLO detector:

1. `pip install -r backend/requirements-ml.txt`
2. Set `MODEL_PROVIDER=ultralytics` and `MODEL_NAME` to either a local `.pt` weights path
   (nothing downloaded) or an Ultralytics alias like `yolov8n.pt` (Ultralytics fetches that
   specific small checkpoint itself on first use — no other automatic downloads happen).
3. See [docs/model-card.md](docs/model-card.md) for the exact model identity, license, and
   intended use to record before deploying against real footage.

A failed real-model load is a hard error (503), never a silent fallback to mock/synthetic —
see `app/services/model_registry.py`.

## Real vs. Simulated

| Component | Status |
|---|---|
| Venue graph, validation, Dijkstra/A* routing, edge cost model | Real, deterministic |
| Deterministic crowd simulator | Real (seeded, reproducible), but the crowd data itself is synthetic |
| Risk engine (thresholds, hysteresis) | Real, transparent, configurable |
| Recommendation engine | Real, rule-based |
| Mock / synthetic detectors | Real code, fabricated detections — always labeled non-real |
| Ultralytics YOLO adapter | Real adapter, not exercised against a downloaded checkpoint in this repo (see model-card) |
| Multi-camera identity fusion | Not implemented — each camera's count is an independent estimate |
| Directional flow estimation (vector/angle) | Not implemented for node-zones — see limitations |
| Frontend dashboard | Real, live via WebSocket, verified end-to-end with a real browser against a real backend |

## Known limitations

See [docs/limitations.md](docs/limitations.md) for the full list (simulation model
simplifications, tracker simplicity, area estimates, etc.).
