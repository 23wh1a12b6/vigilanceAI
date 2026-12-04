from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.auth import Actor, require_roles
from app.schemas.detection import StaffVerificationRequest, StaffVerificationResponse
from app.services.staff_verification import verify_staff_badge

router = APIRouter(tags=["staff verification"])


@router.post("/staff/verify-badge", response_model=StaffVerificationResponse)
async def verify_badge(
    payload: StaffVerificationRequest,
    actor: Actor = Depends(require_roles("administrator", "security_officer")),
) -> StaffVerificationResponse:
    del actor
    return await verify_staff_badge(payload.badge_id)
