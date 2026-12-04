from __future__ import annotations

from dataclasses import dataclass, field
from math import hypot
from uuid import uuid4

from app.services.intrusion_detection import point_in_polygon


@dataclass
class Track:
    tracking_id: str
    center: tuple[float, float]
    last_seen: float
    zone_started: dict[str, float] = field(default_factory=dict)
    zone_inside: set[str] = field(default_factory=set)
    intrusion_emitted: set[str] = field(default_factory=set)
    loitering_emitted: set[str] = field(default_factory=set)


class PersonTracker:
    """Short-lived, clip-local association IDs. These are not personal identities."""

    def __init__(self, frame_width: int, frame_height: int, stale_after_seconds: float = 2.5) -> None:
        self.run_id = uuid4().hex[:8]
        self.frame_width = max(1, frame_width)
        self.frame_height = max(1, frame_height)
        self.max_distance = max(48.0, hypot(frame_width, frame_height) * 0.12)
        self.stale_after_seconds = stale_after_seconds
        self.next_id = 1
        self.tracks: dict[str, Track] = {}

    def update(self, people: list[dict], zones: list[dict], time_seconds: float, loiter_seconds: int) -> list[dict]:
        active = [track for track in self.tracks.values() if time_seconds - track.last_seen <= self.stale_after_seconds]
        unmatched = {track.tracking_id for track in active}
        output: list[dict] = []

        for person in people:
            x1, y1, x2, y2 = person["bbox"]
            center = ((x1 + x2) / 2, (y1 + y2) / 2)
            closest: Track | None = None
            closest_distance = self.max_distance
            for track in active:
                if track.tracking_id not in unmatched:
                    continue
                distance = hypot(center[0] - track.center[0], center[1] - track.center[1])
                if distance < closest_distance:
                    closest, closest_distance = track, distance
            if closest is None:
                tracking_id = f"{self.run_id}-{self.next_id}"
                self.next_id += 1
                closest = Track(tracking_id=tracking_id, center=center, last_seen=time_seconds)
                self.tracks[tracking_id] = closest
            else:
                unmatched.discard(closest.tracking_id)
                closest.center = center
                closest.last_seen = time_seconds
            track = closest
            normalized_center = (center[0] / self.frame_width, center[1] / self.frame_height)
            current_zones: set[str] = set()
            for zone in zones:
                zone_key = str(zone.get("id") or zone.get("name"))
                if point_in_polygon(normalized_center, zone["_polygon"]):
                    current_zones.add(zone_key)
                    track.zone_started.setdefault(zone_key, time_seconds)
                    zone_name = str(zone.get("name", "Restricted zone"))
                    if zone_key not in track.intrusion_emitted:
                        track.intrusion_emitted.add(zone_key)
                        output.append({**person, "tracking_id": track.tracking_id, "detection_type": "intrusion", "category": "restricted_zone_intrusion", "zone_name": zone_name})
                    duration = time_seconds - track.zone_started[zone_key]
                    if duration >= loiter_seconds and zone_key not in track.loitering_emitted:
                        track.loitering_emitted.add(zone_key)
                        output.append({**person, "tracking_id": track.tracking_id, "detection_type": "loitering", "category": "loitering", "zone_name": zone_name})
            for zone_key in track.zone_inside - current_zones:
                track.zone_started.pop(zone_key, None)
                track.intrusion_emitted.discard(zone_key)
                track.loitering_emitted.discard(zone_key)
            track.zone_inside = current_zones

        for track_id in unmatched:
            track = self.tracks.get(track_id)
            if track is None:
                continue
            for zone_key in track.zone_inside:
                track.zone_started.pop(zone_key, None)
                track.intrusion_emitted.discard(zone_key)
                track.loitering_emitted.discard(zone_key)
            track.zone_inside.clear()

        cutoff = time_seconds - self.stale_after_seconds
        self.tracks = {key: track for key, track in self.tracks.items() if track.last_seen >= cutoff}
        return output

