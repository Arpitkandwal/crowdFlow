from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.schemas.venue import VenueEdge, VenueGraphDocument, VenueNode
from app.services.graph_service import VenueGraph, VenueGraphError
from app.state import AppState, get_app_state

logger = logging.getLogger("crowdflow.api")

router = APIRouter(prefix="/api/v1", tags=["venue"])


@router.get("/venue")
def get_venue(state: AppState = Depends(get_app_state)) -> VenueGraphDocument:
    return state.venue_graph.document


@router.post("/venue/validate")
def validate_venue(document: dict) -> dict:
    try:
        graph = VenueGraph.from_dict(document)
    except VenueGraphError as exc:
        raise HTTPException(status_code=422, detail={"valid": False, "reason": str(exc)}) from exc
    return {
        "valid": True,
        "venue_id": graph.document.venue_id,
        "node_count": len(graph.document.nodes),
        "edge_count": len(graph.document.edges),
        "emergency_exit_count": len(graph.emergency_exits(open_only=False)),
    }


class ManualOverrideRequest(BaseModel):
    """A manual operator control — e.g. marking a real closure/blockage
    that ground staff just reported, or reopening a route once it's been
    physically cleared. Every override is attributed to an operator_id and
    logged; this is the mechanism, not autonomous system behavior."""

    model_config = ConfigDict(extra="forbid")

    target_type: Literal["node", "edge"]
    target_id: str = Field(min_length=1)
    is_open: Optional[bool] = None
    is_blocked: Optional[bool] = Field(
        default=None, description="Edge-only. Ignored for target_type='node'."
    )
    operator_id: str = Field(min_length=1)
    note: Optional[str] = None


@router.post("/venue/override")
def override_venue_element(
    request: ManualOverrideRequest, state: AppState = Depends(get_app_state)
) -> dict:
    """Applies a manual override to the live in-memory venue graph (does
    not rewrite configs/example_venue.json). Immediately affects routing
    on the next call, since routing_service always re-derives the walkable
    subgraph from current node/edge state rather than caching it."""
    if request.target_type == "node":
        try:
            node: VenueNode = state.venue_graph.node(request.target_id)
        except VenueGraphError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        if request.is_open is not None:
            node.is_open = request.is_open
        result = node.model_dump(mode="json")
    else:
        try:
            edge: VenueEdge = state.venue_graph.edge(request.target_id)
        except VenueGraphError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        if request.is_open is not None:
            edge.is_open = request.is_open
        if request.is_blocked is not None:
            edge.is_blocked = request.is_blocked
        result = edge.model_dump(mode="json")

    logger.info(
        "manual_override",
        extra={
            "operator_id": request.operator_id,
            "target_type": request.target_type,
            "target_id": request.target_id,
            "is_open": request.is_open,
            "is_blocked": request.is_blocked,
            "note": request.note,
            "applied_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    return {"applied": True, "target_type": request.target_type, "target": result}
