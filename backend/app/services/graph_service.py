"""Venue graph loading, validation, and NetworkX conversion.

This module is the single source of truth for "is this venue graph safe to
route on right now". Nothing downstream (routing_service) should build its
own view of walkability — it must go through VenueGraph.walkable_subgraph().
"""

from __future__ import annotations

import json
from pathlib import Path

import networkx as nx

from app.schemas.venue import VenueEdge, VenueGraphDocument, VenueNode


class VenueGraphError(ValueError):
    """Raised for structurally invalid or unsafe-to-route venue graphs."""


class VenueGraph:
    def __init__(self, document: VenueGraphDocument):
        self.document = document
        self.nodes_by_id: dict[str, VenueNode] = {n.id: n for n in document.nodes}
        self.edges_by_id: dict[str, VenueEdge] = {e.id: e for e in document.edges}
        self._full_graph = self._build_full_graph()
        self._validate_connectivity()

    # ---- construction -----------------------------------------------

    @classmethod
    def from_json_file(cls, path: str | Path) -> "VenueGraph":
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        return cls.from_dict(raw)

    @classmethod
    def from_dict(cls, raw: dict) -> "VenueGraph":
        try:
            document = VenueGraphDocument(**raw)
        except Exception as exc:  # pydantic ValidationError or similar
            raise VenueGraphError(f"invalid venue document: {exc}") from exc
        return cls(document)

    def _build_full_graph(self) -> nx.MultiDiGraph:
        """Every edge, including closed/blocked ones — used for
        visualization and admin views, never directly for routing."""
        g = nx.MultiDiGraph()
        for node in self.document.nodes:
            g.add_node(node.id, data=node)
        for edge in self.document.edges:
            g.add_edge(edge.from_node, edge.to_node, key=edge.id, data=edge)
            if edge.is_bidirectional:
                g.add_edge(edge.to_node, edge.from_node, key=f"{edge.id}::reverse", data=edge)
        return g

    def _validate_connectivity(self) -> None:
        undirected = self._full_graph.to_undirected()
        if not nx.is_connected(undirected):
            components = list(nx.connected_components(undirected))
            raise VenueGraphError(
                f"venue graph is disconnected: {len(components)} components "
                f"found (sizes {[len(c) for c in components]}); every node must "
                f"be reachable for route planning to be meaningful"
            )

    # ---- accessors -----------------------------------------------------

    def node(self, node_id: str) -> VenueNode:
        try:
            return self.nodes_by_id[node_id]
        except KeyError as exc:
            raise VenueGraphError(f"unknown node id '{node_id}'") from exc

    def edge(self, edge_id: str) -> VenueEdge:
        try:
            return self.edges_by_id[edge_id]
        except KeyError as exc:
            raise VenueGraphError(f"unknown edge id '{edge_id}'") from exc

    def emergency_exits(self, open_only: bool = True) -> list[VenueNode]:
        exits = [n for n in self.document.nodes if n.is_emergency_exit]
        if open_only:
            exits = [n for n in exits if n.is_open]
        return exits

    def full_graph(self) -> nx.MultiDiGraph:
        return self._full_graph

    def walkable_subgraph(self, *, emergency_only: bool = False) -> nx.MultiDiGraph:
        """A view containing only edges that are currently safe to route
        through: open, not blocked, and (for emergency routing) flagged as
        an emergency route with an open, non-blocked destination node.

        Never returns an edge into a node that is closed — this is the
        enforcement point for "never recommend routing people toward an
        unverified or blocked exit"."""
        g = nx.MultiDiGraph()
        for node in self.document.nodes:
            g.add_node(node.id, data=node)

        for edge in self.document.edges:
            if not edge.is_walkable:
                continue
            if emergency_only and not edge.is_emergency_route:
                continue

            from_node = self.nodes_by_id[edge.from_node]
            to_node = self.nodes_by_id[edge.to_node]
            if not (from_node.is_open and to_node.is_open):
                continue

            g.add_edge(edge.from_node, edge.to_node, key=edge.id, data=edge)
            if edge.is_bidirectional:
                g.add_edge(edge.to_node, edge.from_node, key=f"{edge.id}::reverse", data=edge)
        return g

    def is_disconnected_for(self, subgraph: nx.MultiDiGraph, origin: str, destination: str) -> bool:
        if origin not in subgraph or destination not in subgraph:
            return True
        return not nx.has_path(subgraph, origin, destination)
