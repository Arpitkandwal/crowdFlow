from __future__ import annotations

import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import routes_analysis, routes_health, routes_venue
from app.config import get_settings
from app.logging_config import configure_logging
from app.services.graph_service import VenueGraphError
from app.services.model_registry import ModelLoadError
from app.services.routing_service import RoutingError
from app.simulation.synthetic_crowd import SimulationError
from app.state import get_app_state

settings = get_settings()
configure_logging(settings.log_level)
logger = logging.getLogger("crowdflow.main")


@asynccontextmanager
async def lifespan(_: FastAPI):
    state = get_app_state()
    logger.info(
        "startup_complete",
        extra={
            "venue_id": state.venue_graph.document.venue_id,
            "model_provider": state.detector.model_info.provider,
            "model_is_real": state.detector.model_info.is_real,
        },
    )
    yield


app = FastAPI(
    title="CrowdFlow Decision Support System",
    description=(
        "Decision-support prototype for venue crowd-density risk, bottleneck prediction, "
        "and operator recommendations. This system does not autonomously control crowds, "
        "block emergency exits, or issue emergency commands without human approval."
    ),
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_request_id_and_log(request: Request, call_next):
    request_id = str(uuid.uuid4())
    logger.info("request_start", extra={"request_id": request_id, "path": request.url.path, "method": request.method})
    response = await call_next(request)
    logger.info(
        "request_end",
        extra={"request_id": request_id, "path": request.url.path, "status_code": response.status_code},
    )
    response.headers["X-Request-ID"] = request_id
    return response


@app.exception_handler(VenueGraphError)
async def venue_graph_error_handler(request: Request, exc: VenueGraphError) -> JSONResponse:
    logger.warning("venue_graph_error", extra={"path": request.url.path, "error": str(exc)})
    return JSONResponse(status_code=422, content={"error": "invalid_venue_graph", "detail": str(exc)})


@app.exception_handler(RoutingError)
async def routing_error_handler(request: Request, exc: RoutingError) -> JSONResponse:
    logger.warning("routing_error", extra={"path": request.url.path, "error": str(exc)})
    return JSONResponse(status_code=422, content={"error": "routing_error", "detail": str(exc)})


@app.exception_handler(SimulationError)
async def simulation_error_handler(request: Request, exc: SimulationError) -> JSONResponse:
    logger.warning("simulation_error", extra={"path": request.url.path, "error": str(exc)})
    return JSONResponse(status_code=422, content={"error": "simulation_error", "detail": str(exc)})


@app.exception_handler(ModelLoadError)
async def model_load_error_handler(request: Request, exc: ModelLoadError) -> JSONResponse:
    logger.error("model_load_error", extra={"path": request.url.path, "error": str(exc)})
    return JSONResponse(status_code=503, content={"error": "model_load_error", "detail": str(exc)})


app.include_router(routes_health.router)
app.include_router(routes_venue.router)
app.include_router(routes_analysis.router)
