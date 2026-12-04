from __future__ import annotations

from collections.abc import Sequence


def normalize_polygon(value: object) -> list[tuple[float, float]] | None:
    if not isinstance(value, list) or len(value) < 3 or len(value) > 64:
        return None
    points: list[tuple[float, float]] = []
    for point in value:
        if not isinstance(point, dict):
            return None
        try:
            x = float(point["x"])
            y = float(point["y"])
        except (KeyError, TypeError, ValueError):
            return None
        if not (0 <= x <= 1 and 0 <= y <= 1):
            return None
        points.append((x, y))
    return points if len(set(points)) >= 3 else None


def point_in_polygon(point: tuple[float, float], polygon: Sequence[tuple[float, float]]) -> bool:
    if len(polygon) < 3:
        return False
    x, y = point
    inside = False
    previous = polygon[-1]
    for current in polygon:
        x1, y1 = previous
        x2, y2 = current
        intersects = (y1 > y) != (y2 > y)
        if intersects:
            crossing_x = (x2 - x1) * (y - y1) / (y2 - y1) + x1
            if x < crossing_x:
                inside = not inside
        previous = current
    return inside


def zones_for_camera(rows: list[dict], width: int, height: int) -> list[dict]:
    if width <= 0 or height <= 0:
        return []
    result: list[dict] = []
    for row in rows:
        if row.get("is_active") is False:
            continue
        configuration = row.get("configuration") or {}
        polygon = normalize_polygon(configuration.get("polygon") if isinstance(configuration, dict) else None)
        if polygon:
            result.append({**row, "_polygon": polygon})
    return result
