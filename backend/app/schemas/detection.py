from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator


DetectionModule = Literal["weapon_detection", "intrusion", "loitering"]


class Point(BaseModel):
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)


class ZoneCreate(BaseModel):
    camera_id: UUID
    name: str = Field(min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=500)
    polygon: list[Point] = Field(min_length=3, max_length=64)

    @field_validator("name")
    @classmethod
    def trim_name(cls, value: str) -> str:
        result = value.strip()
        if not result:
            raise ValueError("Zone name cannot be blank")
        return result

    @field_validator("description")
    @classmethod
    def trim_description(cls, value: str | None) -> str | None:
        return value.strip() if value and value.strip() else None

    @model_validator(mode="after")
    def require_distinct_points(self) -> "ZoneCreate":
        if len({(point.x, point.y) for point in self.polygon}) < 3:
            raise ValueError("A zone polygon must contain at least three distinct points")
        return self


class Thresholds(BaseModel):
    weapon: float = Field(default=0.65, ge=0.05, le=0.99)
    person: float = Field(default=0.6, ge=0.05, le=0.99)
    loiter_seconds: int = Field(default=20, ge=1, le=3600)


class BoundingBox(BaseModel):
    x1: float
    y1: float
    x2: float
    y2: float


class DetectionOutput(BaseModel):
    category: str
    detection_type: str
    confidence: float = Field(ge=0, le=1)
    bbox: BoundingBox
    timestamp: str
    camera_id: str | None
    model_name: str
    zone_name: str | None = None
    tracking_id: str | None = None
    time_seconds: float | None = None
    alert_id: str | None = None
    evidence_reference: dict[str, str] | None = None
    processing_status: str | None = None


class VideoFrameOutput(BaseModel):
    time_seconds: float
    width: int
    height: int
    detections: list[DetectionOutput]


class DetectionResponse(BaseModel):
    status: Literal["processed"]
    source: Literal["image", "video"]
    camera_id: str | None
    width: int
    height: int
    frames_processed: int
    events: list[DetectionOutput]
    frames: list[VideoFrameOutput] = Field(default_factory=list)
    alerts_created: int
    warnings: list[str] = Field(default_factory=list)


class ModelStatus(BaseModel):
    purpose: str
    status: Literal["loading", "ready", "unavailable", "disabled", "error"]
    model_name: str | None = None
    model_loaded: bool
    supported_classes: list[str] = Field(default_factory=list)
    confidence_threshold: float | None = None
    last_successful_inference: str | None = None
    last_successful_inference_test: str | None = None
    model_source: str | None = None
    model_version: str | None = None
    model_license: str | None = None
    model_page_license: str | None = None
    model_artifact_license: str | None = None
    model_path: str | None = None
    model_architecture: str | None = None
    input_size: list[int] | None = None
    output_shape: list[int] | None = None
    output_format: str | None = None
    validation_results: list[str] = Field(default_factory=list)
    error: str | None = None


class HealthResponse(BaseModel):
    status: Literal["online"]
    version: str
    checked_at: str
    supabase_configured: bool
    supabase_configuration_error: str | None
    evidence_storage_configured: bool
    models: dict[str, ModelStatus]


class StaffVerificationRequest(BaseModel):
    badge_id: str | None = Field(default=None, max_length=128)


class StaffVerificationResponse(BaseModel):
    status: Literal[
        "verified_authorized_staff",
        "unverified_identity",
        "no_identity_result",
        "verification_unavailable",
    ]
    explanation: str
