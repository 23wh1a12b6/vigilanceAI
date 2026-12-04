from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from app.api.auth import Actor, get_actor, require_roles
from app.schemas.detection import ZoneCreate
from app.services.database import DatabaseUnavailable, SupabaseAdmin

router = APIRouter(tags=["restricted zones"])


@router.get("/zones")
async def list_zones(camera_id: UUID | None = None, actor: Actor = Depends(require_roles("administrator", "security_officer"))) -> list[dict]:
    del actor
    params = {"select": "*", "order": "created_at.desc", "limit": "500"}
    if camera_id:
        params["camera_id"] = f"eq.{camera_id}"
    try:
        return await SupabaseAdmin().select("restricted_zones", params)
    except DatabaseUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from None


@router.post("/zones", status_code=201)
async def create_zone(
    payload: ZoneCreate,
    actor: Actor = Depends(require_roles("administrator")),
) -> dict:
    db = SupabaseAdmin()
    try:
        cameras = await db.select("cameras", {"select": "id", "id": f"eq.{payload.camera_id}", "limit": "1"})
        if not cameras:
            raise HTTPException(status_code=404, detail="Camera not found.")
        result = await db.insert_many("restricted_zones", [{
            "camera_id": str(payload.camera_id),
            "name": payload.name,
            "description": payload.description,
            "configuration": {"polygon": [point.model_dump() for point in payload.polygon]},
            "is_active": True,
            "created_by": actor.user_id,
        }])
        return result[0]
    except HTTPException:
        raise
    except DatabaseUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from None


@router.delete("/zones/{zone_id}", status_code=204)
async def delete_zone(zone_id: UUID, actor: Actor = Depends(require_roles("administrator"))) -> None:
    del actor
    db = SupabaseAdmin()
    try:
        existing = await db.select("restricted_zones", {"select": "id", "id": f"eq.{zone_id}", "limit": "1"})
        if not existing:
            raise HTTPException(status_code=404, detail="Restricted zone not found.")
        await db.delete("restricted_zones", {"id": f"eq.{zone_id}"})
    except HTTPException:
        raise
    except DatabaseUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
