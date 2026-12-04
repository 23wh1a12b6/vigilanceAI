from __future__ import annotations

import json
import logging
import tempfile
from io import BytesIO
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import cv2
import numpy as np
from PIL import Image, UnidentifiedImageError
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from app.api.auth import Actor, require_roles
from app.config import get_settings
from app.schemas.detection import DetectionResponse, Thresholds, VideoFrameOutput
from app.services.database import DatabaseUnavailable, SupabaseAdmin
from app.services.detection_engine import evaluate_frame
from app.services.detection_records import get_detection_recorder
from app.services.intrusion_detection import zones_for_camera
from app.services.live_tracking import get_live_tracker
from app.services.loitering_detection import PersonTracker
from app.services.model_registry import ModelUnavailableError, get_model_registry
from app.utils.uploads import is_allowed_content_type, read_with_limit

logger = logging.getLogger("vigilanceai.detection")
router = APIRouter(tags=["detection"])
_ALLOWED_MODULES = {"weapon_detection", "intrusion", "loitering"}
_MAX_IMAGE_PIXELS = 25_000_000
_IMAGE_ROLES = ("administrator", "security_officer")
_VIDEO_SUFFIXES = {
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/quicktime": ".mov",
    "video/x-matroska": ".mkv",
}


def parse_modules(value: str) -> set[str]:
    try:
        raw = json.loads(value)
    except json.JSONDecodeError:
        raise HTTPException(status_code=422, detail="Modules must be a JSON array.") from None
    if not isinstance(raw, list) or not raw or len(raw) > len(_ALLOWED_MODULES):
        raise HTTPException(status_code=422, detail="Select one or more supported detection modules.")
    if any(not isinstance(item, str) or item not in _ALLOWED_MODULES for item in raw):
        raise HTTPException(status_code=422, detail="The request includes an unsupported detection module.")
    return set(raw)


def parse_thresholds(value: str) -> Thresholds:
    try:
        payload = json.loads(value)
        if not isinstance(payload, dict):
            raise ValueError
        defaults = get_settings()
        return Thresholds.model_validate({
            "weapon": defaults.default_weapon_confidence,
            "person": defaults.default_person_confidence,
            "loiter_seconds": defaults.default_loiter_seconds,
            **payload,
        })
    except (json.JSONDecodeError, ValueError, TypeError):
        raise HTTPException(status_code=422, detail="Thresholds must be a valid confidence and loitering configuration.") from None
    except Exception as error:
        if type(error).__name__ == "ValidationError":
            raise HTTPException(status_code=422, detail="Confidence thresholds must be 0.05–0.99 and loiter time 1–3600 seconds.") from None
        raise


async def get_camera_and_zones(camera_id: UUID | None, modules: set[str], db: SupabaseAdmin) -> tuple[dict | None, list[dict]]:
    camera = None
    zones: list[dict] = []
    if camera_id:
        rows = await db.select("cameras", {"select": "id,camera_id,name,location,source_type,status", "id": f"eq.{camera_id}", "limit": "1"})
        if not rows:
            raise HTTPException(status_code=404, detail="Camera not found.")
        camera = rows[0]
    needs_zones = "intrusion" in modules or "loitering" in modules
    if needs_zones:
        if not camera_id:
            raise HTTPException(status_code=422, detail="Select a registered camera before running zone-based detection.")
        rows = await db.select(
            "restricted_zones",
            {"select": "id,name,camera_id,description,configuration,is_active", "camera_id": f"eq.{camera_id}", "is_active": "eq.true", "limit": "200"},
        )
        zones = zones_for_camera(rows, 1, 1)
        if not zones:
            raise HTTPException(status_code=409, detail="This camera has no active polygon zones. Ask an administrator to configure a restricted zone.")
    return camera, zones


def ensure_models(modules: set[str]) -> None:
    registry = get_model_registry()
    if "weapon_detection" in modules:
        try:
            registry.require("weapon")
        except ModelUnavailableError as error:
            raise HTTPException(status_code=503, detail=f"Weapon detection model unavailable: {error}") from None
    if "intrusion" in modules or "loitering" in modules:
        try:
            registry.require("person")
        except ModelUnavailableError as error:
            raise HTTPException(status_code=503, detail=f"Person detection model unavailable: {error}") from None


def decode_image(content: bytes):
    try:
        with Image.open(BytesIO(content)) as image:
            if image.format not in {"JPEG", "PNG", "WEBP"}:
                raise HTTPException(status_code=415, detail="Use a JPEG, PNG, or WebP image.")
            width, height = image.size
            if width * height > _MAX_IMAGE_PIXELS:
                raise HTTPException(status_code=413, detail="Image dimensions exceed the safe processing limit.")
    except Image.DecompressionBombError:
        raise HTTPException(status_code=413, detail="Image dimensions exceed the safe processing limit.") from None
    except (UnidentifiedImageError, OSError, ValueError):
        raise HTTPException(status_code=415, detail="The uploaded file is not a readable image.") from None
    frame = cv2.imdecode(np.frombuffer(content, dtype=np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        raise HTTPException(status_code=415, detail="The uploaded file is not a readable image.")
    height, width = frame.shape[:2]
    if width * height > _MAX_IMAGE_PIXELS:
        raise HTTPException(status_code=413, detail="Image dimensions exceed the safe processing limit.")
    return frame


async def read_upload(file: UploadFile, kind: str) -> bytes:
    settings = get_settings()
    if not is_allowed_content_type(file.content_type, kind):
        await file.close()
        raise HTTPException(status_code=415, detail=f"Use a supported {kind} file format.")
    try:
        content = await file.read(settings.max_upload_bytes + 1)
        return read_with_limit(content, settings.max_upload_bytes)
    except ValueError as error:
        raise HTTPException(status_code=413 if "limit" in str(error) else 400, detail=str(error)) from None
    finally:
        await file.close()


async def process_image_frame(
    frame,
    *,
    modules: set[str],
    zones: list[dict],
    thresholds: Thresholds,
    camera: dict | None,
    source_label: str,
    timestamp: datetime,
    tracker: PersonTracker | None = None,
    time_seconds: float | None = None,
) -> tuple[list[dict], int, int]:
    height, width = frame.shape[:2]
    detections = await run_in_threadpool(
        evaluate_frame,
        frame,
        modules=modules,
        zones=zones,
        thresholds=thresholds,
        registry=get_model_registry(),
        timestamp=timestamp,
        tracker=tracker,
        time_seconds=time_seconds,
    )
    camera_id = str(camera["id"]) if camera else None
    for detection in detections:
        detection["camera_id"] = camera_id
    return detections, width, height


async def persist_frame(db: SupabaseAdmin, frame, detections: list[dict], camera: dict | None, source_label: str) -> tuple[list[dict], int, list[str]]:
    warnings: list[str] = []
    evidence_jpeg = None
    if detections:
        encoded, buffer = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 82])
        if encoded:
            evidence_jpeg = buffer.tobytes()
    try:
        output, alert_count = await get_detection_recorder(get_settings().alert_cooldown_seconds).persist(
            db,
            detections,
            camera_id=str(camera["id"]) if camera else None,
            camera_location=camera.get("location") if camera else None,
            evidence_jpeg=evidence_jpeg,
            source_label=source_label,
        )
        if any(event.get("processing_status") == "alert_write_failed" for event in output):
            warnings.append("Detection was recorded, but an alert could not be created. Review the detection event and check database connectivity.")
        if any(event.get("alert_id") and not event.get("evidence_reference") for event in output):
            warnings.append("No private evidence file was retained. Configure an existing private Supabase Storage bucket to attach evidence.")
        return output, alert_count, warnings
    except DatabaseUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from None


@router.post("/detect/image", response_model=DetectionResponse)
async def detect_image(
    file: UploadFile = File(...),
    camera_id: UUID | None = Form(default=None),
    modules: str = Form(default='["weapon_detection"]'),
    thresholds: str = Form(default="{}"),
    actor: Actor = Depends(require_roles(*_IMAGE_ROLES)),
) -> DetectionResponse:
    selected_modules = parse_modules(modules)
    parsed_thresholds = parse_thresholds(thresholds)
    ensure_models(selected_modules)
    db = SupabaseAdmin()
    try:
        camera, zones = await get_camera_and_zones(camera_id, selected_modules, db)
        if camera and camera.get("source_type") != "browser":
            raise HTTPException(status_code=422, detail="Browser image inference can only be linked to a browser-source camera. RTSP/IP ingestion is not configured.")
    except (DatabaseUnavailable, HTTPException) as error:
        if isinstance(error, HTTPException):
            raise
        raise HTTPException(status_code=503, detail=str(error)) from None

    content = await read_upload(file, "image")
    frame = await run_in_threadpool(decode_image, content)
    now = datetime.now(UTC)
    source_label = "Browser camera" if camera is None else str(camera.get("name") or "Registered camera")
    height, width = frame.shape[:2]
    tracker = None
    live_seconds = None
    if ("intrusion" in selected_modules or "loitering" in selected_modules) and camera is not None:
        tracker, live_seconds = get_live_tracker(actor.user_id, str(camera["id"]), width, height)
    detections, width, height = await process_image_frame(
        frame,
        modules=selected_modules,
        zones=zones,
        thresholds=parsed_thresholds,
        camera=camera,
        source_label=source_label,
        timestamp=now,
        tracker=tracker,
        time_seconds=live_seconds,
    )
    events, alerts_created, warnings = await persist_frame(db, frame, detections, camera, source_label)
    frame_result = VideoFrameOutput(time_seconds=0, width=width, height=height, detections=events)
    return DetectionResponse(
        status="processed",
        source="image",
        camera_id=str(camera_id) if camera_id else None,
        width=width,
        height=height,
        frames_processed=1,
        events=events,
        frames=[frame_result],
        alerts_created=alerts_created,
        warnings=warnings,
    )


@router.post("/detect/video", response_model=DetectionResponse)
async def detect_video(
    file: UploadFile = File(...),
    camera_id: UUID | None = Form(default=None),
    modules: str = Form(default='["weapon_detection"]'),
    thresholds: str = Form(default="{}"),
    actor: Actor = Depends(require_roles(*_IMAGE_ROLES)),
) -> DetectionResponse:
    del actor
    selected_modules = parse_modules(modules)
    parsed_thresholds = parse_thresholds(thresholds)
    ensure_models(selected_modules)
    settings = get_settings()
    db = SupabaseAdmin()
    try:
        camera, zones = await get_camera_and_zones(camera_id, selected_modules, db)
    except DatabaseUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from None

    content_type = (file.content_type or "").split(";", 1)[0].strip().lower()
    content = await read_upload(file, "video")
    source_label = "Uploaded video" if camera is None else str(camera.get("name") or "Registered camera")
    temporary_path: str | None = None
    capture = None
    try:
        with tempfile.NamedTemporaryFile(prefix="vigilance-", suffix=_VIDEO_SUFFIXES[content_type], delete=False) as temporary:
            temporary.write(content)
            temporary_path = temporary.name

        capture = await run_in_threadpool(cv2.VideoCapture, temporary_path)
        if not capture.isOpened():
            capture.release()
            raise HTTPException(status_code=415, detail="The video could not be decoded. Use a compatible MP4, WebM, or MOV clip.")
        fps = float(capture.get(cv2.CAP_PROP_FPS))
        total_frames = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        video_width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
        video_height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
        if fps <= 0 or total_frames <= 0:
            capture.release()
            raise HTTPException(status_code=415, detail="The video does not provide a readable frame rate or duration.")
        if video_width <= 0 or video_height <= 0 or video_width * video_height > _MAX_IMAGE_PIXELS:
            capture.release()
            raise HTTPException(status_code=413, detail="Video dimensions exceed the safe processing limit.")
        duration = total_frames / fps
        if duration > settings.max_video_seconds:
            capture.release()
            raise HTTPException(status_code=413, detail=f"Video duration exceeds the {settings.max_video_seconds}-second processing limit.")
        stride = max(1, round(fps / settings.video_sample_fps))
        estimated_samples = (total_frames + stride - 1) // stride
        if estimated_samples > settings.max_video_frames:
            capture.release()
            raise HTTPException(status_code=413, detail="The video would exceed the configured frame-sampling limit.")

        tracker: PersonTracker | None = None
        frames: list[VideoFrameOutput] = []
        all_events: list[dict] = []
        all_warnings: list[str] = []
        alerts_created = 0
        frame_index = 0
        sampled_count = 0
        base_time = datetime.now(UTC)
        while True:
            ok, frame = await run_in_threadpool(capture.read)
            if not ok:
                break
            if frame_index % stride == 0:
                sampled_count += 1
                if sampled_count > settings.max_video_frames:
                    break
                height, width = frame.shape[:2]
                if width * height > _MAX_IMAGE_PIXELS:
                    capture.release()
                    raise HTTPException(status_code=413, detail="Video frame dimensions exceed the safe processing limit.")
                seconds = frame_index / fps
                if tracker is None and ("intrusion" in selected_modules or "loitering" in selected_modules):
                    tracker = PersonTracker(width, height)
                timestamp = base_time + timedelta(seconds=seconds)
                detections = await run_in_threadpool(
                    evaluate_frame,
                    frame,
                    modules=selected_modules,
                    zones=zones,
                    thresholds=parsed_thresholds,
                    registry=get_model_registry(),
                    timestamp=timestamp,
                    time_seconds=seconds,
                    tracker=tracker,
                )
                camera_uuid = str(camera["id"]) if camera else None
                for detection in detections:
                    detection["camera_id"] = camera_uuid
                persisted, new_alerts, warnings = await persist_frame(db, frame, detections, camera, source_label)
                alerts_created += new_alerts
                all_warnings.extend(warnings)
                all_events.extend(persisted)
                frames.append(VideoFrameOutput(time_seconds=seconds, width=width, height=height, detections=persisted))
            frame_index += 1
        capture.release()
        if sampled_count == 0:
            raise HTTPException(status_code=415, detail="No video frames could be processed.")
        return DetectionResponse(
            status="processed",
            source="video",
            camera_id=str(camera_id) if camera_id else None,
            width=frames[0].width,
            height=frames[0].height,
            frames_processed=sampled_count,
            events=all_events,
            frames=frames,
            alerts_created=alerts_created,
            warnings=sorted(set(all_warnings)),
        )
    finally:
        if capture is not None:
            capture.release()
        if temporary_path:
            Path(temporary_path).unlink(missing_ok=True)
