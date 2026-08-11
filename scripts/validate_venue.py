#!/usr/bin/env python3
"""CLI venue validator: checks a venue JSON file against the schema and
graph-integrity rules (unknown node references, non-positive lengths,
disconnected graph, missing emergency exit, etc.) without starting the API.

Usage:
    python scripts/validate_venue.py configs/example_venue.json
Exit code 0 if valid, 1 if invalid (with the reason printed to stderr).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.services.graph_service import VenueGraph, VenueGraphError  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("venue_json", type=Path, help="Path to a venue JSON file")
    args = parser.parse_args()

    if not args.venue_json.exists():
        print(f"error: file not found: {args.venue_json}", file=sys.stderr)
        return 1

    try:
        raw = json.loads(args.venue_json.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"error: invalid JSON: {exc}", file=sys.stderr)
        return 1

    try:
        graph = VenueGraph.from_dict(raw)
    except VenueGraphError as exc:
        print(f"invalid: {exc}", file=sys.stderr)
        return 1

    print(f"valid: venue_id={graph.document.venue_id!r} "
          f"nodes={len(graph.document.nodes)} edges={len(graph.document.edges)} "
          f"emergency_exits={len(graph.emergency_exits(open_only=False))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
