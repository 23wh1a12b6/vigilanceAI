from __future__ import annotations

import hashlib
import logging
import os
import tempfile
import threading
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

logger = logging.getLogger("vigilanceai.models")

MODEL_FILENAME = "gun-knife-yolo11n.onnx"
MODEL_SOURCE_URL = "https://www.camthink.ai/developer-center/models/gun-knife-yolo11n/"
MODEL_DOWNLOAD_URL = "https://model.camthink.ai/models/gun-knife-yolo11n/download?file_id=394"
MODEL_VERSION = "CamThink gun-knife-yolo11n ONNX (SHA-256 pinned; no upstream release tag)"
MODEL_PAGE_LICENSE = "MIT (CamThink model page; requires written confirmation for this exact artifact)"
MODEL_ARTIFACT_LICENSE = "AGPL-3.0 (embedded Ultralytics ONNX metadata)"
MODEL_LICENSE = "CONFLICT: model page declares MIT; this ONNX file declares AGPL-3.0; automatic use is disabled pending rights review."
MODEL_SHA256 = "7fc9808caaa06da2da6d64816ffbedc76319a0474f6ff70aa2c9a020a12a05be"
MODEL_SIZE_BYTES = 10_604_875
MODEL_INPUT_SIZE = (640, 640)
MODEL_OUTPUT_SHAPE = (1, 6, 8400)
MODEL_CLASSES = {0: "gun", 1: "knife"}
MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024
PERSON_MODEL_FILENAME = "yolo11n.pt"
PERSON_MODEL_DOWNLOAD_URL = "https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n.pt"
PERSON_MODEL_SOURCE_URL = "https://github.com/ultralytics/assets/releases/tag/v8.3.0"
PERSON_MODEL_VERSION = "YOLO11n COCO (Ultralytics assets v8.3.0)"
PERSON_MODEL_LICENSE = "AGPL-3.0"
PERSON_MODEL_SHA256 = "0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1"
PERSON_MODEL_SIZE_BYTES = 5_613_764
MAX_PERSON_MODEL_DOWNLOAD_BYTES = 8 * 1024 * 1024
_DOWNLOAD_LOCK = threading.Lock()


class ModelDownloadError(Exception):
    pass


def model_file_is_valid(path: Path) -> bool:
    return _pinned_model_file_is_valid(path, MODEL_SIZE_BYTES, MODEL_SHA256)


def person_model_file_is_valid(path: Path) -> bool:
    return _pinned_model_file_is_valid(path, PERSON_MODEL_SIZE_BYTES, PERSON_MODEL_SHA256)


def _pinned_model_file_is_valid(path: Path, expected_size: int, expected_sha256: str) -> bool:
    if path.is_symlink() or not path.is_file():
        return False
    try:
        if path.stat().st_size != expected_size:
            return False
        digest = hashlib.sha256()
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(128 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest() == expected_sha256
    except OSError:
        return False


def ensure_weapon_model(path: Path) -> Path:
    """Download the pinned ONNX graph once, without deserializing executable checkpoints."""
    return _ensure_pinned_model(
        path,
        filename=MODEL_FILENAME,
        download_url=MODEL_DOWNLOAD_URL,
        expected_size=MODEL_SIZE_BYTES,
        expected_sha256=MODEL_SHA256,
        max_download_bytes=MAX_DOWNLOAD_BYTES,
        existing_file_error="The existing weapon model failed integrity verification; it was not replaced.",
    )


def ensure_person_model(path: Path) -> Path:
    """Cache the pinned official person checkpoint without replacing an existing invalid file."""
    return _ensure_pinned_model(
        path,
        filename=PERSON_MODEL_FILENAME,
        download_url=PERSON_MODEL_DOWNLOAD_URL,
        expected_size=PERSON_MODEL_SIZE_BYTES,
        expected_sha256=PERSON_MODEL_SHA256,
        max_download_bytes=MAX_PERSON_MODEL_DOWNLOAD_BYTES,
        existing_file_error="The existing person model failed integrity verification; it was not replaced.",
    )


def _ensure_pinned_model(
    path: Path,
    *,
    filename: str,
    download_url: str,
    expected_size: int,
    expected_sha256: str,
    max_download_bytes: int,
    existing_file_error: str,
) -> Path:
    with _DOWNLOAD_LOCK:
        if (path.exists() or path.is_symlink()) and not _pinned_model_file_is_valid(path, expected_size, expected_sha256):
            raise ModelDownloadError(existing_file_error)
        if _pinned_model_file_is_valid(path, expected_size, expected_sha256):
            return path

        try:
            path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise ModelDownloadError("Could not create the configured models directory.") from error

        temporary_path: Path | None = None
        digest = hashlib.sha256()
        downloaded = 0
        try:
            request = Request(
                download_url,
                headers={
                    "Accept": "application/octet-stream",
                    "User-Agent": "VigilanceAI-model-setup/1.0",
                },
            )
            with urlopen(request, timeout=45) as response:
                if getattr(response, "status", 200) != 200:
                    raise ModelDownloadError("The official model source returned an unsuccessful response.")
                content_length = response.headers.get("Content-Length")
                if content_length and int(content_length) > max_download_bytes:
                    raise ModelDownloadError("The model download exceeds the configured size limit.")

                with tempfile.NamedTemporaryFile(
                    mode="wb",
                    prefix=f".{path.name}.",
                    suffix=".download",
                    dir=path.parent,
                    delete=False,
                ) as temporary:
                    temporary_path = Path(temporary.name)
                    while chunk := response.read(128 * 1024):
                        downloaded += len(chunk)
                        if downloaded > max_download_bytes or downloaded > expected_size:
                            raise ModelDownloadError("The model download exceeds its verified size.")
                        digest.update(chunk)
                        temporary.write(chunk)
                    temporary.flush()
                    os.fsync(temporary.fileno())

            if downloaded != expected_size:
                raise ModelDownloadError("The model download is incomplete or has an unexpected size.")
            if digest.hexdigest() != expected_sha256:
                raise ModelDownloadError("The downloaded model failed SHA-256 verification.")

            os.replace(temporary_path, path)
            temporary_path = None
            logger.info("Downloaded and checksum-verified %s", filename)
            return path
        except ModelDownloadError:
            raise
        except (OSError, URLError, TimeoutError, ValueError) as error:
            logger.warning("Automatic model download failed (%s)", type(error).__name__)
            raise ModelDownloadError(
                f"Could not download the verified {filename} model. Check backend network access or configure the model path."
            ) from None
        finally:
            if temporary_path is not None:
                try:
                    temporary_path.unlink(missing_ok=True)
                except OSError:
                    logger.warning("Could not remove an incomplete model download")
