"""Perception-layer schemas: Detection and ZoneState."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.constants import DataQuality, RiskLevel


class BoundingBox(BaseModel):
    model_config = ConfigDict(extra="forbid")

    x1: float
    y1: float
    x2: float
    y2: float

    @field_validator("x2")
    @classmethod
    def _x2_after_x1(cls, x2: float, info) -> float:
        x1 = info.data.get("x1")
        if x1 is not None and x2 <= x1:
            raise ValueError("bounding_box.x2 must be greater than x1")
        return x2

    @field_validator("y2")
    @classmethod
    def _y2_after_y1(cls, y2: float, info) -> float:
        y1 = info.data.get("y1")
        if y1 is not None and y2 <= y1:
            raise ValueError("bounding_box.y2 must be greater than y1")
        return y2


class Detection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    track_id: Optional[str] = None
    class_name: str = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=1.0)
    bounding_box: BoundingBox
    timestamp: datetime
    camera_id: str = Field(min_length=1)
    zone_id: Optional[str] = None

    @field_validator("timestamp")
    @classmethod
    def _timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("timestamp must be timezone-aware")
        return value


class ZoneState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    zone_id: str = Field(min_length=1)
    estimated_people: float = Field(ge=0.0)
    area_square_meters: float = Field(gt=0.0)
    density_people_per_square_meter: float = Field(ge=0.0)
    inflow_people_per_minute: float = Field(ge=0.0)
    outflow_people_per_minute: float = Field(ge=0.0)
    average_speed_mps: float = Field(ge=0.0)
    dominant_direction: Optional[float] = Field(
        default=None, description="Angle in radians, or None if not estimable."
    )
    risk_level: RiskLevel
    confidence: float = Field(ge=0.0, le=1.0)
    timestamp: datetime
    data_quality: DataQuality
    contributing_factors: list[str] = Field(default_factory=list)
    recommended_verification: Optional[str] = None

    @field_validator("timestamp")
    @classmethod
    def _timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("timestamp must be timezone-aware")
        return value
