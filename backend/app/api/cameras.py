from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.api.auth import Actor, get_actor
from app.services.database import DatabaseUnavailable, SupabaseAdmin

router = APIRouter(tags=["cameras"])


@router.get("/cameras")
async def list_cameras(actor: Actor = Depends(get_actor)) -> list[dict]:
    del actor
    try:
        return await SupabaseAdmin().select("cameras", {"select": "*", "order": "created_at.desc", "limit": "200"})
    except DatabaseUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
