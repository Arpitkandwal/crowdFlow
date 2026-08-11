# Known Limitations

This is a prototype decision-support tool, not a certified emergency-management system. It
must never be treated as guaranteeing safety, and every limitation below is a reason a human
operator's judgment must remain in the loop.

## Perception

- **No real model exercised.** The default and only model tested in this environment is the
  synthetic/mock detector. The Ultralytics YOLO adapter is implemented and unit-testable but
  was not run against real footage or a downloaded checkpoint here — see
  [model-card.md](model-card.md).
- **Single-class detection only.** Only "person" is detected by the real adapter; venue
  objects (barriers, signage) mentioned in the brief's objective are not detected.
- **No multi-camera identity fusion.** Overlapping camera coverage will double-count people
  visible to two cameras. Each camera's contribution is an independent estimate — this is
  called out explicitly rather than silently fixed, per the brief's fallback allowance.
- **Tracker is a minimal greedy nearest-centroid matcher**, not a learned re-identification
  model. It will mis-associate identities under occlusion, fast motion, or crossing paths,
  and does not recover an identity after a long gap (`max_missed_frames`).
- **No face recognition, no identity storage** — by design, per the privacy requirements.

## Crowd state estimation

- **Zone = graph node**, not a polygon. Zone area comes from `metadata.area_square_meters` if
  provided, else a rough per-node-type default (`domain/constants.py`) — real deployments
  must supply measured areas.
- **No directional flow estimation.** `ZoneState.dominant_direction` is always `null` for the
  node-zone model — a vector/angle would require trajectory data from multi-frame tracking
  across a spatial zone, which this MVP doesn't build. Documented as unimplemented rather
  than approximated with something misleading.
- **Edge congestion from the perception path is approximated**, not measured. When zone data
  comes from `/analyze/frame` (rather than the simulator), `AppState._refresh_edge_states_from_zones`
  estimates an edge's live load from the risk/confidence of the nodes at either end, with an
  explicit confidence penalty for the approximation. Only the simulator's own edge loads
  (`/analyze/simulated`) are exact.

## Crowd simulation

- **Continuous flow-capacity approximation, not a per-agent simulation.** People move as
  divisible "batches" through node-throughput and edge-capacity/flow caps, which is why
  `total_completed` can be a fractional number of people (see `SimulationResult` docstring).
  This is a deliberate simplification for tractability and determinism, not a bug.
- **Static route choice at spawn time.** Each spawned batch follows the shortest-distance path
  computed once at the start of the run — the simulator does not model people dynamically
  rerouting mid-journey in response to congestion. A real deployment closing the loop between
  `recommendation_service`'s output and actual crowd behavior is out of scope.
- **Pedestrian flow-cap constant** (`PEDESTRIAN_FLOW_PER_METER_WIDTH_PER_SECOND = 1.33`) is a
  widely-cited planning figure, not a validated capacity-engineering measurement for any
  specific venue.

## Risk engine

- **Thresholds are demo defaults**, not safety-certified values (`configs/thresholds.yaml`
  says this explicitly). They must be reviewed and set by a qualified venue-safety
  professional per venue before any non-demo use.
- **Hysteresis is tick-count-based**, not time-based — under variable tick rates, "N
  consecutive ticks" means different real time. Configurable via
  `thresholds.hysteresis.ticks_required_to_*`.
- **Rule-based, not ML.** This is intentional per the brief (a transparent baseline is
  required before any ML risk model) but means it will not learn venue-specific patterns over
  time on its own.

## Routing

- **No physical width/flow constraint solved jointly across the whole graph** — routing
  optimizes each request's path cost independently; it does not solve a network-flow
  equilibrium (i.e., it won't account for many simultaneous route requests all being told to
  use the same "better" alternate route and creating a new bottleneck there).
- **Emergency evacuation routing requires the venue data to correctly flag `is_emergency_route`
  edges and `is_emergency_exit` / `is_open` nodes.** The system trusts this configuration; it
  has no independent way to verify a real-world exit is actually clear.

## System / operational

- **In-memory state only.** `AppState` is a single-process Python singleton — restarting the
  backend loses all zone history, recommendations, and manual overrides. No database is used
  in this MVP.
- **No authentication/authorization** on the API or dashboard in this prototype — approvals
  are attributed to a free-text `operator_id` with no identity verification. A real
  deployment needs a real auth layer before any of this is operationally meaningful.
- **WebSocket broadcast has no backpressure/fan-out limits** — fine for a demo, not load-tested
  for many concurrent operator dashboards.
- **No persistence of the "who approved what" audit trail** beyond the in-memory
  `OperatorAction` record — a real deployment needs durable, tamper-evident audit logging.
