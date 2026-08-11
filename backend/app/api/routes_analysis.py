from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

import numpy as np
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, WebSocket, WebSocketDisconnect

from app.domain.constants import ApprovalStatus, DataQuality
from app.domain.models import SimulationConfig
from app.schemas.detection import ZoneState
from app.schemas.recommendation import ApprovalDecision, OperatorAction
from app.schemas.routing import NoRouteAvailable, RouteRequest
from app.services import density_service
from app.services.graph_service import VenueGraphError
from app.services.recommendation_service import generate_recommendations
from app.services.routing_service import (
    NoRouteFoundError,
    compute_congestion_route,
    compute_emergency_route,
    to_no_route_response,
)
from app.simulation.synthetic_crowd import SimulationError, run_simulation
from app.state import AppState, get_app_state

logger = logging.getLogger("crowdflow.api")

router = APIRouter(prefix="/api/v1", tags=["analysis"])


async def _apply_zone_state_and_recommend(state: AppState, zone_state: ZoneState) -> list[OperatorAction]:
    state.upsert_zone_state(zone_state)

    alternate_route = None
    try:
        [alternate_route] = compute_congestion_route(
            state.venue_graph,
            zone_state.zone_id,
            _nearest_exit(state, zone_state.zone_id),
            edge_states=state.edge_runtime_states,
        )
    except (NoRouteFoundError, VenueGraphError):
        alternate_route = None

    actions = generate_recommendations(
        zone_state,
        alternate_route=alternate_route,
        min_confidence_for_action=state.settings.min_confidence_for_action,
    )
    for action in actions:
        state.operator_actions[action.id] = action

    await state.broadcast(
        "zone_state_update",
        {"zone_state": zone_state.model_dump(mode="json"), "actions": [a.model_dump(mode="json") for a in actions]},
    )
    return actions


def _nearest_exit(state: AppState, from_zone: str) -> str:
    exits = state.venue_graph.emergency_exits(open_only=True)
    if not exits:
        raise NoRouteFoundError(from_zone, None, "no open emergency exit configured for this venue")
    # Any deterministic choice works here — compute_congestion_route will
    # reject it cleanly via NoRouteFoundError if actually unreachable.
    return exits[0].id


@router.post("/analyze/frame")
async def analyze_frame(
    camera_id: str = Query(..., min_length=1),
    zone_id: Optional[str] = Query(
        default=None,
        description="Required if camera_id is not present in configs/camera_zone_map.json.",
    ),
    area_square_meters: Optional[float] = Query(default=None, gt=0),
    file: Optional[UploadFile] = File(default=None),
    state: AppState = Depends(get_app_state),
) -> dict:
    from app.config import get_camera_zone_map

    zone_id = zone_id or get_camera_zone_map().get(camera_id)
    if zone_id is None:
        raise HTTPException(
            status_code=400,
            detail=(
                f"camera_id '{camera_id}' is not in the configured camera-to-zone map "
                f"and no explicit zone_id was provided."
            ),
        )
    if zone_id not in state.venue_graph.nodes_by_id:
        raise HTTPException(status_code=400, detail=f"zone_id '{zone_id}' is not a known venue node")

    frame: Optional[np.ndarray] = None
    if file is not None:
        contents = await file.read()
        if not contents:
            raise HTTPException(status_code=400, detail="uploaded frame file was empty")
        try:
            import cv2

            arr = np.frombuffer(contents, dtype=np.uint8)
            frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        except ImportError:
            raise HTTPException(
                status_code=503,
                detail="OpenCV is not installed; install backend/requirements-ml.txt to analyze real frames.",
            )
        if frame is None:
            raise HTTPException(status_code=400, detail="uploaded file could not be decoded as an image")

    if frame is None and state.detector.model_info.is_real:
        raise HTTPException(
            status_code=400,
            detail="a real detector is configured; a frame file must be uploaded.",
        )

    detections = state.detector.detect(frame)
    if state.detector.last_inference_ms is not None:
        state.record_inference_latency(state.detector.last_inference_ms)
    tracked = state.tracker.update(detections)

    node = state.venue_graph.node(zone_id)
    area = area_square_meters or 30.0
    now = datetime.now(timezone.utc)
    observation_count = len(tracked)

    from app.domain.models import ZoneObservation

    observation = ZoneObservation(
        zone_id=zone_id,
        estimated_people=float(observation_count),
        area_square_meters=area,
        inflow_people_per_minute=0.0,
        outflow_people_per_minute=0.0,
        average_speed_mps=0.0,
        timestamp=now,
        is_missing=False,
        source=f"camera:{camera_id}",
    )
    zone_state = state.risk_engine.evaluate(observation, now=now)
    actions = await _apply_zone_state_and_recommend(state, zone_state)

    return {
        "camera_id": camera_id,
        "zone_id": zone_id,
        "detector": {
            "provider": state.detector.model_info.provider,
            "is_real": state.detector.model_info.is_real,
            "inference_ms": state.detector.last_inference_ms,
        },
        "detections": [d.model_dump(mode="json") for d in tracked],
        "zone_state": zone_state.model_dump(mode="json"),
        "recommendations": [a.model_dump(mode="json") for a in actions],
    }


@router.post("/analyze/simulated")
async def analyze_simulated(config: SimulationConfig, state: AppState = Depends(get_app_state)) -> dict:
    try:
        result = run_simulation(state.venue_graph, config)
    except SimulationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    state.last_simulation_result = result

    if not result.zone_observations:
        return {"result_summary": _simulation_summary(result), "zone_states": [], "recommendations": []}

    ticks = sorted({o.timestamp for o in result.zone_observations})
    by_zone: dict[str, list] = {}
    for obs in result.zone_observations:
        by_zone.setdefault(obs.zone_id, []).append(obs)

    final_states: dict[str, ZoneState] = {}
    for zone_id, observations in by_zone.items():
        observations.sort(key=lambda o: o.timestamp)
        zone_state = None
        for obs in observations:
            zone_state = state.risk_engine.evaluate(obs, now=obs.timestamp)
        if zone_state is not None:
            final_states[zone_id] = zone_state
            state.zone_states[zone_id] = zone_state

    state.set_edge_states_from_simulation(result)

    all_actions: list[OperatorAction] = []
    for zone_state in final_states.values():
        alternate_route = None
        try:
            [alternate_route] = compute_congestion_route(
                state.venue_graph,
                zone_state.zone_id,
                _nearest_exit(state, zone_state.zone_id),
                edge_states=state.edge_runtime_states,
            )
        except (NoRouteFoundError, VenueGraphError):
            alternate_route = None
        actions = generate_recommendations(
            zone_state,
            alternate_route=alternate_route,
            min_confidence_for_action=state.settings.min_confidence_for_action,
        )
        for action in actions:
            state.operator_actions[action.id] = action
        all_actions.extend(actions)

    await state.broadcast(
        "simulation_complete",
        {"result_summary": _simulation_summary(result), "actions": [a.model_dump(mode="json") for a in all_actions]},
    )

    return {
        "result_summary": _simulation_summary(result),
        "zone_states": [s.model_dump(mode="json") for s in final_states.values()],
        "recommendations": [a.model_dump(mode="json") for a in all_actions],
    }


def _simulation_summary(result) -> dict:
    return {
        "venue_id": result.venue_id,
        "total_spawned": result.total_spawned,
        "total_completed": result.total_completed,
        "expected_travel_time_seconds": result.expected_travel_time_seconds,
        "bottleneck_event_count": len(result.bottleneck_events),
        "tick_count": len(set(o.timestamp for o in result.zone_observations)) if result.zone_observations else 0,
    }


@router.get("/zones")
def list_zones(state: AppState = Depends(get_app_state)) -> list[ZoneState]:
    return list(state.zone_states.values())


@router.get("/zones/{zone_id}")
def get_zone(zone_id: str, state: AppState = Depends(get_app_state)) -> ZoneState:
    if zone_id not in state.venue_graph.nodes_by_id:
        raise HTTPException(status_code=404, detail=f"unknown zone_id '{zone_id}'")
    if zone_id not in state.zone_states:
        raise HTTPException(status_code=404, detail=f"no observations yet for zone '{zone_id}'")
    return state.zone_states[zone_id]


@router.post("/routes/recommend")
def recommend_route(request: RouteRequest, state: AppState = Depends(get_app_state)) -> dict:
    try:
        if request.route_kind.value == "emergency_evacuation":
            route = compute_emergency_route(
                state.venue_graph,
                request.origin_node_id,
                destination=request.destination_node_id,
                algorithm=request.algorithm,
                edge_states=state.edge_runtime_states,
            )
            return {"available": True, "routes": [route.model_dump(mode="json")]}

        if not request.destination_node_id:
            raise HTTPException(
                status_code=400, detail="destination_node_id is required for congestion routing"
            )
        routes = compute_congestion_route(
            state.venue_graph,
            request.origin_node_id,
            request.destination_node_id,
            algorithm=request.algorithm,
            edge_states=state.edge_runtime_states,
            top_k=request.top_k,
        )
        return {"available": True, "routes": [r.model_dump(mode="json") for r in routes]}
    except NoRouteFoundError as exc:
        no_route: NoRouteAvailable = to_no_route_response(exc)
        return {"available": False, "routes": [], "no_route": no_route.model_dump(mode="json")}


@router.get("/recommendations")
def list_recommendations(
    approval_status: Optional[ApprovalStatus] = None, state: AppState = Depends(get_app_state)
) -> list[OperatorAction]:
    actions = list(state.operator_actions.values())
    if approval_status is not None:
        actions = [a for a in actions if a.approval_status == approval_status]
    return sorted(actions, key=lambda a: a.created_at, reverse=True)


@router.post("/recommendations/{action_id}/approve")
async def approve_recommendation(
    action_id: str, decision: ApprovalDecision, state: AppState = Depends(get_app_state)
) -> OperatorAction:
    action = _require_action(state, action_id)
    updated = action.model_copy(
        update={
            "approval_status": ApprovalStatus.APPROVED,
            "approved_by": decision.operator_id,
            "approval_note": decision.note,
            "decided_at": datetime.now(timezone.utc),
        }
    )
    state.operator_actions[action_id] = updated
    await state.broadcast("recommendation_approved", {"action": updated.model_dump(mode="json")})
    return updated


@router.post("/recommendations/{action_id}/reject")
async def reject_recommendation(
    action_id: str, decision: ApprovalDecision, state: AppState = Depends(get_app_state)
) -> OperatorAction:
    action = _require_action(state, action_id)
    updated = action.model_copy(
        update={
            "approval_status": ApprovalStatus.REJECTED,
            "approved_by": decision.operator_id,
            "approval_note": decision.note,
            "decided_at": datetime.now(timezone.utc),
        }
    )
    state.operator_actions[action_id] = updated
    await state.broadcast("recommendation_rejected", {"action": updated.model_dump(mode="json")})
    return updated


def _require_action(state: AppState, action_id: str) -> OperatorAction:
    action = state.operator_actions.get(action_id)
    if action is None:
        raise HTTPException(status_code=404, detail=f"unknown recommendation id '{action_id}'")
    return action


@router.get("/metrics")
def metrics(state: AppState = Depends(get_app_state)) -> dict:
    latencies = sorted(state.inference_latencies_ms)
    p95 = latencies[int(len(latencies) * 0.95)] if latencies else None
    avg = sum(latencies) / len(latencies) if latencies else None
    stale_zones = [z for z in state.zone_states.values() if z.data_quality == DataQuality.STALE]
    return {
        "venue_id": state.venue_graph.document.venue_id,
        "model": {
            "provider": state.detector.model_info.provider,
            "model_name": state.detector.model_info.model_name,
            "revision": state.detector.model_info.revision,
            "is_real": state.detector.model_info.is_real,
        },
        "inference_latency_ms": {"avg": avg, "p95": p95, "sample_count": len(latencies)},
        "zone_count_tracked": len(state.zone_states),
        "stale_zone_percentage": (len(stale_zones) / len(state.zone_states) * 100.0) if state.zone_states else 0.0,
        "recommendation_count": len(state.operator_actions),
        "pending_recommendation_count": sum(
            1 for a in state.operator_actions.values() if a.approval_status == ApprovalStatus.PENDING
        ),
        "connected_clients": len(state.websocket_clients),
    }


@router.websocket("/ws/updates")
async def websocket_updates(websocket: WebSocket) -> None:
    state = get_app_state()
    await websocket.accept()
    state.websocket_clients.append(websocket)
    try:
        await websocket.send_json(
            {
                "event_type": "snapshot",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "venue_id": state.venue_graph.document.venue_id,
                "data_quality": "good" if state.zone_states else "unavailable",
                "model_version": f"{state.detector.model_info.provider}:{state.detector.model_info.model_name}",
                "payload": {
                    "zone_states": [z.model_dump(mode="json") for z in state.zone_states.values()],
                },
            }
        )
        while True:
            await websocket.receive_text()  # keep the connection alive; client pings/no-op
    except WebSocketDisconnect:
        pass
    finally:
        if websocket in state.websocket_clients:
            state.websocket_clients.remove(websocket)
