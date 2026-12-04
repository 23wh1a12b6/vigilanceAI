from __future__ import annotations

import logging
from datetime import UTC, datetime
from uuid import uuid4

from app.services.database import DatabaseUnavailable, SupabaseAdmin, new_alert_id
from app.services.detection_rules import AlertCooldown, severity_for_category

logger = logging.getLogger("vigilanceai.events")


class DetectionRecorder:
    def __init__(self, cooldown_seconds: int) -> None:
        self.cooldown = AlertCooldown(cooldown_seconds)

    async def persist(
        self,
        db: SupabaseAdmin,
        detections: list[dict],
        *,
        camera_id: str | None,
        camera_location: str | None,
        evidence_jpeg: bytes | None,
        source_label: str,
    ) -> tuple[list[dict], int]:
        if not detections:
            return [], 0

        alert_ids: list[str | None] = []
        cooldown_keys: list[str] = []
        for detection in detections:
            tracking_key = detection.get("tracking_id") or detection.get("zone_name") or "frame"
            cooldown_key = ":".join((camera_id or source_label, detection["category"], str(tracking_key)))
            cooldown_keys.append(cooldown_key)
            alert_ids.append(new_alert_id() if self.cooldown.allow(cooldown_key) else None)

        evidence_reference = None
        if any(alert_ids) and evidence_jpeg:
            try:
                evidence_reference = await db.store_private_evidence(evidence_jpeg, camera_id)
            except DatabaseUnavailable:
                logger.warning("Private evidence upload unavailable; alert metadata will record no evidence reference")

        event_rows: list[dict] = []
        alert_rows: list[dict] = []
        event_ids: list[str] = []
        for detection, alert_id in zip(detections, alert_ids, strict=True):
            event_id = str(uuid4())
            event_ids.append(event_id)
            metadata = {
                "detection_type": detection["detection_type"],
                "model_name": detection["model_name"],
                "bbox": detection["bbox"],
                "zone_name": detection.get("zone_name"),
                "tracking_id": detection.get("tracking_id"),
                "source_label": source_label,
                "linked_alert_id": alert_id,
                "evidence_reference": evidence_reference if alert_id else None,
                "processing_status": "alert_pending" if alert_id else "recorded_duplicate_suppressed",
                "identity_status": "no_identity_result",
                "time_seconds": detection.get("time_seconds"),
            }
            event_rows.append({
                "id": event_id,
                "camera_id": camera_id,
                "category": detection["category"],
                "confidence": round(float(detection["confidence"]), 4),
                "detected_at": detection["timestamp"],
                "source": "ai",
                "is_demo": False,
                "metadata": metadata,
            })
            if alert_id:
                title = self._title(detection)
                alert_rows.append({
                    "alert_id": alert_id,
                    "title": title,
                    "category": detection["category"],
                    "severity": severity_for_category(detection["category"]),
                    "status": "open",
                    "camera_id": camera_id,
                    "location": camera_location or source_label,
                    "detected_at": detection["timestamp"],
                    "is_demo": False,
                })

        await db.insert_many("detection_events", event_rows)
        alerts_created = 0
        alert_error = False
        if alert_rows:
            try:
                await db.insert_many("alerts", alert_rows)
                alerts_created = len(alert_rows)
            except DatabaseUnavailable:
                alert_error = True
                for cooldown_key, alert_id in zip(cooldown_keys, alert_ids, strict=True):
                    if alert_id:
                        self.cooldown.forget(cooldown_key)
                logger.exception("Detection events were saved but alert rows could not be written")

        output: list[dict] = []
        for index, (detection, alert_id) in enumerate(zip(detections, alert_ids, strict=True)):
            metadata_status = "human_review_pending" if alert_id and not alert_error else "alert_write_failed" if alert_id else "recorded_duplicate_suppressed"
            metadata = {
                "detection_type": detection["detection_type"],
                "model_name": detection["model_name"],
                "bbox": detection["bbox"],
                "zone_name": detection.get("zone_name"),
                "tracking_id": detection.get("tracking_id"),
                "source_label": source_label,
                "linked_alert_id": alert_id,
                "evidence_reference": evidence_reference if alert_id and not alert_error else None,
                "processing_status": metadata_status,
                "identity_status": "no_identity_result",
                "time_seconds": detection.get("time_seconds"),
            }
            if alert_id:
                try:
                    await db.patch("detection_events", {"id": f"eq.{event_ids[index]}"}, {"metadata": metadata})
                except DatabaseUnavailable:
                    logger.warning("Could not update alert processing status for detection event %s", event_ids[index])
            output.append({
                **detection,
                "camera_id": camera_id,
                "alert_id": alert_id if not alert_error else None,
                "evidence_reference": evidence_reference if alert_id and not alert_error else None,
                "processing_status": metadata_status,
            })
        return output, alerts_created

    @staticmethod
    def _title(detection: dict) -> str:
        if detection["detection_type"] == "weapon":
            label = detection["category"].partition(":")[2].replace("_", " ")
            return f"Potential {label} detected"
        if detection["detection_type"] == "intrusion":
            return f"Restricted-zone intrusion: {detection.get('zone_name') or 'zone'}"
        return f"Potential loitering: {detection.get('zone_name') or 'zone'}"


_recorder: DetectionRecorder | None = None


def get_detection_recorder(cooldown_seconds: int) -> DetectionRecorder:
    global _recorder
    if _recorder is None:
        _recorder = DetectionRecorder(cooldown_seconds)
    return _recorder
