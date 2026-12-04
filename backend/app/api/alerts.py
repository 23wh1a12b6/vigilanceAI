from __future__ import annotations

import re
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.auth import Actor, get_actor, require_roles
from app.services.database import DatabaseUnavailable, SupabaseAdmin

router = APIRouter(tags=["alerts"])


@router.get("/alerts")
async def list_alerts(
    camera_id: UUID | None = Query(default=None),
    status: str | None = Query(default=None, pattern="^(open|investigating|resolved)$"),
    limit: int = Query(default=50, ge=1, le=200),
    actor: Actor = Depends(get_actor),
) -> list[dict]:
    del actor
    params = {"select": "*", "order": "detected_at.desc", "limit": str(limit)}
    if camera_id:
        params["camera_id"] = f"eq.{camera_id}"
    if status:
        params["status"] = f"eq.{status}"
    try:
        return await SupabaseAdmin().select("alerts", params)
    except DatabaseUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from None


@router.get("/alerts/{alert_id}")
async def get_alert(alert_id: str, actor: Actor = Depends(require_roles("administrator", "security_officer"))) -> dict:
    del actor
    if len(alert_id) > 64 or not re.fullmatch(r"[A-Za-z0-9_-]+", alert_id):
        raise HTTPException(status_code=404, detail="Alert not found.")
    db = SupabaseAdmin()
    try:
        rows = await db.select("alerts", {"select": "*", "alert_id": f"eq.{alert_id}", "limit": "1"})
        if not rows:
            raise HTTPException(status_code=404, detail="Alert not found.")
        events = await db.select(
            "detection_events",
            {"select": "id,camera_id,category,confidence,detected_at,source,metadata", "metadata->>linked_alert_id": f"eq.{alert_id}", "limit": "20"},

        )
        for event in events:
            metadata = event.get("metadata") or {}
            evidence = metadata.get("evidence_reference")
            metadata["evidence_url"] = await db.sign_private_evidence(evidence) if isinstance(evidence, dict) else None
            event["metadata"] = metadata
        return {"alert": rows[0], "detection_events": events}
    except HTTPException:
        raise
    except DatabaseUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
