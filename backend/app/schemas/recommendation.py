"""Operator-facing recommendation schema: OperatorAction."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from app.domain.constants import ActionType, ApprovalStatus, Priority


class OperatorAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    action_type: ActionType
    target_zone_id: Optional[str] = None
    target_node_id: Optional[str] = None
    target_edge_id: Optional[str] = None
    priority: Priority
    reason: str = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=1.0)
    approval_status: ApprovalStatus = ApprovalStatus.PENDING
    created_at: datetime
    approved_by: Optional[str] = None
    approval_note: Optional[str] = None
    decided_at: Optional[datetime] = None

    # Explainability fields required by the brief: what was detected, why
    # the action is suggested, what data supports it, expected effect, and
    # what the operator should verify before approving.
    detected_summary: str = Field(min_length=1)
    supporting_data: list[str] = Field(default_factory=list)
    expected_effect: str = Field(min_length=1)
    operator_should_verify: str = Field(min_length=1)


class ApprovalDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operator_id: str = Field(min_length=1)
    note: Optional[str] = None
