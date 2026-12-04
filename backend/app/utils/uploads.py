from __future__ import annotations


IMAGE_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp"}
VIDEO_CONTENT_TYPES = {"video/mp4", "video/webm", "video/quicktime", "video/x-matroska"}


def is_allowed_content_type(content_type: str | None, kind: str) -> bool:
    if kind == "image":
        return (content_type or "").split(";", 1)[0].strip().lower() in IMAGE_CONTENT_TYPES
    if kind == "video":
        return (content_type or "").split(";", 1)[0].strip().lower() in VIDEO_CONTENT_TYPES
    return False


def read_with_limit(content: bytes, maximum_bytes: int) -> bytes:
    if len(content) > maximum_bytes:
        raise ValueError("Upload exceeds the configured file-size limit")
    if not content:
        raise ValueError("Upload is empty")
    return content
