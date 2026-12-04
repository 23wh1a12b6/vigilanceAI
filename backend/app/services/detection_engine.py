from __future__ import annotations

from datetime import UTC, datetime

from app.schemas.detection import Thresholds
from app.services.intrusion_detection import point_in_polygon
from app.services.loitering_detection import PersonTracker
from app.services.model_registry import ModelRegistry


def _box(coordinates: list[float]) -> dict[str, float]:
    x1, y1, x2, y2 = coordinates
    return {"x1": x1, "y1": y1, "x2": x2, "y2": y2}


def evaluate_frame(
    frame,
    *,
    modules: set[str],
    zones: list[dict],
    thresholds: Thresholds,
    registry: ModelRegistry,
    timestamp: datetime,
    time_seconds: float | None = None,
    tracker: PersonTracker | None = None,
) -> list[dict]:
    height, width = frame.shape[:2]
    detections: list[dict] = []

    if "weapon_detection" in modules:
        for item in registry.infer("weapon", frame, thresholds.weapon):
            detections.append({
                "category": f"weapon:{item['category']}",
                "detection_type": "weapon",
                "confidence": item["confidence"],
                "bbox": _box(item["bbox"]),
                "timestamp": timestamp.isoformat(),
                "camera_id": None,
                "model_name": "weapon_detection",
                "zone_name": None,
                "tracking_id": None,
                "time_seconds": time_seconds,
            })

    if "intrusion" not in modules and "loitering" not in modules:
        return detections

    people = registry.infer("person", frame, thresholds.person)
    if tracker is None:
        if "intrusion" in modules:
            for person in people:
                x1, y1, x2, y2 = person["bbox"]
                center = ((x1 + x2) / (2 * max(1, width)), (y1 + y2) / (2 * max(1, height)))
                for zone in zones:
                    if point_in_polygon(center, zone["_polygon"]):
                        detections.append({
                            "category": "restricted_zone_intrusion",
                            "detection_type": "intrusion",
                            "confidence": person["confidence"],
                            "bbox": _box(person["bbox"]),
                            "timestamp": timestamp.isoformat(),
                            "camera_id": None,
                            "model_name": "person_detection",
                            "zone_name": str(zone.get("name", "Restricted zone")),
                            "tracking_id": None,
                            "time_seconds": time_seconds,
                        })
        return detections

    tracked_events = tracker.update(people, zones, time_seconds or 0, thresholds.loiter_seconds)
    for item in tracked_events:
        if item["detection_type"] == "intrusion" and "intrusion" not in modules:
            continue
        if item["detection_type"] == "loitering" and "loitering" not in modules:
            continue
        detections.append({
            "category": item["category"],
            "detection_type": item["detection_type"],
            "confidence": item["confidence"],
            "bbox": _box(item["bbox"]),
            "timestamp": timestamp.isoformat(),
            "camera_id": None,
            "model_name": "person_detection",
            "zone_name": item["zone_name"],
            "tracking_id": item["tracking_id"],
            "time_seconds": time_seconds,
        })
    return detections
