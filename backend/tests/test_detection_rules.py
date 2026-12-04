import unittest
from uuid import uuid4

from fastapi import HTTPException

from app.api.detection import get_camera_and_zones
from app.services.detection_rules import AlertCooldown, canonical_weapon_label, severity_for_category
from app.services.intrusion_detection import normalize_polygon, point_in_polygon
from app.services.loitering_detection import PersonTracker
from app.services.live_tracking import LiveTrackerRegistry
from app.utils.uploads import is_allowed_content_type, read_with_limit


class FakeClock:
    def __init__(self) -> None:
        self.value = 100.0

    def __call__(self) -> float:
        return self.value


class DetectionRulesTests(unittest.TestCase):
    def test_weapon_labels_are_explicitly_allowlisted(self) -> None:
        self.assertEqual(canonical_weapon_label("Pistol"), "pistol")
        self.assertEqual(canonical_weapon_label("knife"), "knife")
        self.assertIsNone(canonical_weapon_label("person"))
        self.assertIsNone(canonical_weapon_label("backpack"))

    def test_alert_severity_is_review_oriented(self) -> None:
        self.assertEqual(severity_for_category("weapon:gun"), "critical")
        self.assertEqual(severity_for_category("restricted_zone_intrusion"), "high")
        self.assertEqual(severity_for_category("loitering"), "medium")

    def test_cooldown_blocks_duplicates_and_expires(self) -> None:
        clock = FakeClock()
        cooldown = AlertCooldown(seconds=10, clock=clock)
        self.assertTrue(cooldown.allow("cam-1:weapon:gun"))
        self.assertFalse(cooldown.allow("cam-1:weapon:gun"))
        cooldown.forget("cam-1:weapon:gun")
        self.assertTrue(cooldown.allow("cam-1:weapon:gun"))
        self.assertFalse(cooldown.allow("cam-1:weapon:gun"))
        clock.value += 11
        self.assertTrue(cooldown.allow("cam-1:weapon:gun"))

    def test_polygon_validation_and_point_inclusion(self) -> None:
        polygon = normalize_polygon([
            {"x": 0.1, "y": 0.1},
            {"x": 0.9, "y": 0.1},
            {"x": 0.9, "y": 0.9},
            {"x": 0.1, "y": 0.9},
        ])
        self.assertIsNotNone(polygon)
        self.assertTrue(point_in_polygon((0.5, 0.5), polygon or []))
        self.assertFalse(point_in_polygon((0.95, 0.5), polygon or []))
        self.assertIsNone(normalize_polygon([{"x": 0.1, "y": 0.1}] * 3))

    def test_tracking_emits_intrusion_then_loitering_without_identity(self) -> None:
        polygon = normalize_polygon([
            {"x": 0.1, "y": 0.1},
            {"x": 0.9, "y": 0.1},
            {"x": 0.9, "y": 0.9},
            {"x": 0.1, "y": 0.9},
        ])
        zones = [{"id": "zone-1", "name": "Loading area", "_polygon": polygon}]
        person = {"bbox": [20, 20, 40, 40], "confidence": 0.91}
        tracker = PersonTracker(100, 100, stale_after_seconds=60)
        first = tracker.update([person], zones, 0, 20)
        second = tracker.update([person], zones, 20, 20)
        self.assertEqual([item["detection_type"] for item in first], ["intrusion"])
        self.assertEqual([item["detection_type"] for item in second], ["loitering"])
        self.assertTrue(first[0]["tracking_id"])

    def test_live_tracking_is_scoped_and_expires(self) -> None:
        clock = FakeClock()
        registry = LiveTrackerRegistry(clock=clock, session_ttl_seconds=30)
        first, first_seconds = registry.get("user-1", "camera-1", 640, 480)
        clock.value += 3
        second, second_seconds = registry.get("user-1", "camera-1", 640, 480)
        other_user, _ = registry.get("user-2", "camera-1", 640, 480)
        self.assertIs(first, second)
        self.assertEqual(first_seconds, 0)
        self.assertEqual(second_seconds, 3)
        self.assertIsNot(first, other_user)
        clock.value += 31
        expired, _ = registry.get("user-1", "camera-1", 640, 480)
        self.assertIsNot(first, expired)

    def test_upload_validation_rejects_unsupported_or_oversized_data(self) -> None:
        self.assertTrue(is_allowed_content_type("image/jpeg; charset=binary", "image"))
        self.assertFalse(is_allowed_content_type("text/html", "image"))
        self.assertFalse(is_allowed_content_type("image/jpeg", "video"))
        with self.assertRaises(ValueError):
            read_with_limit(b"12345", 4)


class BrowserInferenceCameraRequirementsTests(unittest.IsolatedAsyncioTestCase):
    async def test_weapon_inference_accepts_browser_frames_without_inventory_camera(self) -> None:
        class NoQueryDatabase:
            async def select(self, *_: object) -> list[dict]:
                raise AssertionError("Weapon-only browser inference should not query camera inventory.")

        camera, zones = await get_camera_and_zones(
            None,
            {"weapon_detection"},
            NoQueryDatabase(),  # type: ignore[arg-type]
        )

        self.assertIsNone(camera)
        self.assertEqual(zones, [])

    async def test_zone_inference_requires_registered_camera(self) -> None:
        class NoQueryDatabase:
            async def select(self, *_: object) -> list[dict]:
                raise AssertionError("Missing camera should be rejected before database access.")

        with self.assertRaises(HTTPException) as raised:
            await get_camera_and_zones(
                None,
                {"intrusion"},
                NoQueryDatabase(),  # type: ignore[arg-type]
            )

        self.assertEqual(raised.exception.status_code, 422)
        self.assertIn("registered camera", raised.exception.detail)

    async def test_zone_inference_requires_active_polygon_zone(self) -> None:
        class CameraWithoutZones:
            async def select(self, table: str, *_: object) -> list[dict]:
                if table == "cameras":
                    return [{"id": str(camera_id), "source_type": "browser"}]
                return []

        camera_id = uuid4()
        with self.assertRaises(HTTPException) as raised:
            await get_camera_and_zones(
                camera_id,
                {"loitering"},
                CameraWithoutZones(),  # type: ignore[arg-type]
            )

        self.assertEqual(raised.exception.status_code, 409)
        self.assertIn("active polygon zones", raised.exception.detail)


if __name__ == "__main__":
    unittest.main()
