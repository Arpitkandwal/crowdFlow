"""Minimal cross-frame tracker: greedy nearest-centroid matching.

Not a full deep-association tracker (e.g. ByteTrack/DeepSORT) — a
deliberately simple, deterministic baseline sufficient for estimating
movement direction/speed in the MVP. Documented as a limitation.
"""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass

from app.schemas.detection import Detection


@dataclass
class _TrackedPoint:
    track_id: str
    x: float
    y: float
    last_seen_frame: int


def _centroid(detection: Detection) -> tuple[float, float]:
    box = detection.bounding_box
    return ((box.x1 + box.x2) / 2.0, (box.y1 + box.y2) / 2.0)


class CentroidTracker:
    def __init__(self, max_match_distance: float = 80.0, max_missed_frames: int = 5):
        self.max_match_distance = max_match_distance
        self.max_missed_frames = max_missed_frames
        self._tracks: dict[str, _TrackedPoint] = {}
        self._frame_index = 0
        self.id_switch_count = 0

    def update(self, detections: list[Detection]) -> list[Detection]:
        """Assigns track_id to each detection (returns new Detection copies
        — Detection is immutable). Detections that already carry a
        track_id are respected as-is (e.g. a detector with built-in
        tracking) and used to seed/update track state."""
        self._frame_index += 1
        centroids = [_centroid(d) for d in detections]

        candidate_track_ids = list(self._tracks.keys())
        assigned: dict[int, str] = {}
        used_tracks: set[str] = set()

        # Greedy nearest-neighbor matching, closest pairs first.
        pairs: list[tuple[float, int, str]] = []
        for det_idx, (cx, cy) in enumerate(centroids):
            if detections[det_idx].track_id:
                continue
            for track_id in candidate_track_ids:
                track = self._tracks[track_id]
                dist = math.hypot(cx - track.x, cy - track.y)
                if dist <= self.max_match_distance:
                    pairs.append((dist, det_idx, track_id))
        pairs.sort(key=lambda p: p[0])

        for dist, det_idx, track_id in pairs:
            if det_idx in assigned or track_id in used_tracks:
                continue
            assigned[det_idx] = track_id
            used_tracks.add(track_id)

        results: list[Detection] = []
        for det_idx, detection in enumerate(detections):
            cx, cy = centroids[det_idx]
            if detection.track_id:
                track_id = detection.track_id
            elif det_idx in assigned:
                track_id = assigned[det_idx]
            else:
                track_id = str(uuid.uuid4())
            self._tracks[track_id] = _TrackedPoint(track_id, cx, cy, self._frame_index)
            results.append(detection.model_copy(update={"track_id": track_id}))

        # Drop tracks not seen recently.
        stale = [
            tid
            for tid, t in self._tracks.items()
            if self._frame_index - t.last_seen_frame > self.max_missed_frames
        ]
        for tid in stale:
            del self._tracks[tid]

        return results
