from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends

from app.state import AppState, get_app_state

router = APIRouter(tags=["health"])


@router.get("/health")
def health(state: AppState = Depends(get_app_state)) -> dict:
    return {
        "status": "ok",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "venue_id": state.venue_graph.document.venue_id,
        "model_provider": state.detector.model_info.provider,
        "model_is_real": state.detector.model_info.is_real,
    }
