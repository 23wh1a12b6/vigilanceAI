from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv


_BACKEND_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(_BACKEND_ROOT / ".env", override=False)


def _number(name: str, default: float, minimum: float, maximum: float) -> float:
    try:
        value = float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default
    return min(max(value, minimum), maximum)


def _integer(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default
    return min(max(value, minimum), maximum)


@dataclass(frozen=True)
class Settings:
    supabase_url: str
    supabase_publishable_key: str
    supabase_service_role_key: str
    evidence_bucket: str
    allowed_origins: tuple[str, ...]
    weapon_model_path: str
    person_model_path: str
    max_upload_bytes: int
    max_video_seconds: int
    video_sample_fps: float
    max_video_frames: int
    default_weapon_confidence: float
    default_person_confidence: float
    default_loiter_seconds: int
    alert_cooldown_seconds: int
    log_level: str
    models_dir: str

    @property
    def supabase_configuration_error(self) -> str | None:
        if not self.supabase_url:
            return "SUPABASE_URL is not configured."
        try:
            parsed_url = urlsplit(self.supabase_url)
            parsed_url.port
        except ValueError:
            return "SUPABASE_URL must be a valid HTTP(S) URL."
        if (
            parsed_url.scheme not in {"http", "https"}
            or not parsed_url.hostname
            or parsed_url.username is not None
            or parsed_url.password is not None
            or any(character.isspace() for character in self.supabase_url)
        ):
            return "SUPABASE_URL must be a valid HTTP(S) URL."
        if not self.supabase_publishable_key:
            return (
                "A Supabase publishable/anon key is not configured. Set "
                "SUPABASE_PUBLISHABLE_KEY, SUPABASE_ANON_KEY, or SUPABASE_KEY."
            )
        if self.supabase_publishable_key.startswith("sb_secret_"):
            return "The Supabase API key is a secret key, not a publishable/anon key."
        if not self.supabase_service_role_key:
            return "SUPABASE_SERVICE_ROLE_KEY is not configured."
        return None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    origins = tuple(
        origin.strip().rstrip("/")
        for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")
        if origin.strip()
    )
    models_dir = Path(os.getenv("MODELS_DIR", "models").strip() or "models").expanduser()
    if not models_dir.is_absolute():
        models_dir = _BACKEND_ROOT / models_dir
    weapon_model_path = os.getenv("WEAPON_MODEL_PATH", "").strip()
    if not weapon_model_path:
        local_weapon_model = models_dir / "weapon" / "best.pt"
        if local_weapon_model.is_file():
            weapon_model_path = str(local_weapon_model)
    supabase_service_role_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    supabase_publishable_key = (
        os.getenv("SUPABASE_PUBLISHABLE_KEY")
        or os.getenv("SUPABASE_ANON_KEY")
        or os.getenv("SUPABASE_KEY")
        or ""
    ).strip()
    if supabase_publishable_key == supabase_service_role_key:
        supabase_publishable_key = ""
    return Settings(
        supabase_url=os.getenv("SUPABASE_URL", "").strip().rstrip("/"),
        supabase_publishable_key=supabase_publishable_key,
        supabase_service_role_key=supabase_service_role_key,
        evidence_bucket=os.getenv("SUPABASE_EVIDENCE_BUCKET", "").strip(),
        allowed_origins=origins,
        weapon_model_path=weapon_model_path,
        person_model_path=os.getenv("PERSON_MODEL_PATH", "").strip(),
        max_upload_bytes=_integer("MAX_UPLOAD_BYTES", 52_428_800, 1_048_576, 209_715_200),
        max_video_seconds=_integer("MAX_VIDEO_SECONDS", 120, 1, 900),
        video_sample_fps=_number("VIDEO_SAMPLE_FPS", 2.0, 0.25, 10.0),
        max_video_frames=_integer("MAX_VIDEO_FRAMES", 480, 1, 1800),
        default_weapon_confidence=_number("WEAPON_CONFIDENCE_THRESHOLD", 0.65, 0.05, 0.99),
        default_person_confidence=_number("PERSON_CONFIDENCE_THRESHOLD", 0.6, 0.05, 0.99),
        default_loiter_seconds=_integer("LOITERING_SECONDS", 20, 1, 3600),
        alert_cooldown_seconds=_integer("ALERT_COOLDOWN_SECONDS", 60, 1, 86_400),
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        models_dir=str(models_dir),
    )
