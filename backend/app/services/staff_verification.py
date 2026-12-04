from __future__ import annotations

from app.schemas.detection import StaffVerificationResponse


async def verify_staff_badge(badge_id: str | None) -> StaffVerificationResponse:
    if not badge_id or not badge_id.strip():
        return StaffVerificationResponse(status="no_identity_result", explanation="No badge credential was presented.")
    return StaffVerificationResponse(
        status="verification_unavailable",
        explanation="The existing staff registry has staff IDs but no secret badge credential or verification device. No identity was inferred.",
    )
