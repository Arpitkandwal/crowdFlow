"""Venue graph schemas: VenueNode, VenueEdge, and the VenueGraph container.

These are pure data/validation models. Graph algorithms (NetworkX
conversion, pathfinding, disconnected-component detection) live in
app.services.graph_service — this module only enforces that a venue
document is well-formed before anything downstream trusts it.
"""

from __future__ import annotations

import math
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.domain.constants import NodeType


class VenueNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    type: NodeType
    x: float
    y: float
    capacity_per_minute: float = Field(gt=0)
    is_emergency_exit: bool = False
    is_open: bool = True
    metadata: Optional[dict] = None

    @field_validator("x", "y")
    @classmethod
    def _finite_coordinate(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("coordinate must be a finite number")
        return value

    @model_validator(mode="after")
    def _exit_type_consistency(self) -> "VenueNode":
        if self.is_emergency_exit and self.type != NodeType.EXIT:
            raise ValueError(
                f"node '{self.id}' is marked is_emergency_exit=True but has "
                f"type={self.type.value!r}; emergency exits must have type 'exit'"
            )
        return self


class VenueEdge(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    from_node: str = Field(min_length=1)
    to_node: str = Field(min_length=1)
    length_meters: float = Field(gt=0)
    width_meters: float = Field(gt=0)
    maximum_people: int = Field(gt=0)
    walking_speed_mps: float = Field(gt=0)
    is_open: bool = True
    is_bidirectional: bool = True
    is_emergency_route: bool = False
    is_blocked: bool = False
    metadata: Optional[dict] = None

    @model_validator(mode="after")
    def _no_self_loop(self) -> "VenueEdge":
        if self.from_node == self.to_node:
            raise ValueError(f"edge '{self.id}' connects node '{self.from_node}' to itself")
        return self

    @property
    def is_walkable(self) -> bool:
        """An edge can be used for routing right now only if it is open,
        not administratively blocked, and has not already hit hard capacity.
        Capacity itself is checked dynamically against live zone/edge load
        by the routing service — this property only reflects static state."""
        return self.is_open and not self.is_blocked


class VenueGraphDocument(BaseModel):
    """Raw venue JSON as loaded from disk/API, before graph construction."""

    model_config = ConfigDict(extra="forbid")

    venue_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    nodes: list[VenueNode] = Field(min_length=1)
    edges: list[VenueEdge] = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_graph_integrity(self) -> "VenueGraphDocument":
        node_ids = [n.id for n in self.nodes]
        if len(node_ids) != len(set(node_ids)):
            duplicates = {n for n in node_ids if node_ids.count(n) > 1}
            raise ValueError(f"duplicate node id(s): {sorted(duplicates)}")

        edge_ids = [e.id for e in self.edges]
        if len(edge_ids) != len(set(edge_ids)):
            duplicates = {e for e in edge_ids if edge_ids.count(e) > 1}
            raise ValueError(f"duplicate edge id(s): {sorted(duplicates)}")

        node_id_set = set(node_ids)
        for edge in self.edges:
            if edge.from_node not in node_id_set:
                raise ValueError(
                    f"edge '{edge.id}' references unknown from_node '{edge.from_node}'"
                )
            if edge.to_node not in node_id_set:
                raise ValueError(
                    f"edge '{edge.id}' references unknown to_node '{edge.to_node}'"
                )

        if not any(n.is_emergency_exit for n in self.nodes):
            raise ValueError(
                "venue graph has no node marked is_emergency_exit=True; "
                "at least one emergency exit must be declared"
            )

        return self
