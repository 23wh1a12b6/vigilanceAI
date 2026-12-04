from __future__ import annotations

import logging
from datetime import UTC, datetime
from urllib.parse import quote

import httpx

from app.config import get_settings

logger = logging.getLogger("vigilanceai.database")


class DatabaseUnavailable(Exception):
    pass


class SupabaseAdmin:
    def __init__(self) -> None:
        settings = get_settings()
        self.url = settings.supabase_url
        self.key = settings.supabase_service_role_key
        if not self.url or not self.key:
            raise DatabaseUnavailable("Supabase service access is not configured.")

    def _headers(self, prefer: str | None = None) -> dict[str, str]:
        headers = {
            "apikey": self.key,
            "Authorization": f"Bearer {self.key}",
            "Accept": "application/json",
        }
        if prefer:
            headers["Prefer"] = prefer
        return headers

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        json_body: object | None = None,
        content: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> object:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.request(
                    method,
                    f"{self.url}{path}",
                    params=params,
                    json=json_body,
                    content=content,
                    headers={**self._headers(), **(headers or {})},
                )
            if response.is_error:
                logger.warning("Supabase request failed method=%s path=%s status=%s", method, path, response.status_code)
                raise DatabaseUnavailable("A secure database operation could not be completed.")
            if response.status_code == 204 or not response.content:
                return []
            return response.json()
        except httpx.HTTPError as error:
            logger.warning("Supabase request unavailable method=%s path=%s (%s)", method, path, type(error).__name__)
            raise DatabaseUnavailable("The database service is unavailable.") from None

    async def select(self, table: str, params: dict[str, str]) -> list[dict]:
        result = await self._request("GET", f"/rest/v1/{table}", params=params)
        if not isinstance(result, list):
            raise DatabaseUnavailable("The database returned an invalid response.")
        return result

    async def insert_many(self, table: str, rows: list[dict]) -> list[dict]:
        if not rows:
            return []
        result = await self._request(
            "POST",
            f"/rest/v1/{table}",
            json_body=rows,
            headers={"Prefer": "return=representation"},
        )
        if not isinstance(result, list):
            raise DatabaseUnavailable("The database returned an invalid insert response.")
        return result

    async def patch(self, table: str, params: dict[str, str], values: dict) -> list[dict]:
        result = await self._request(
            "PATCH",
            f"/rest/v1/{table}",
            params=params,
            json_body=values,
            headers={"Prefer": "return=representation"},
        )
        return result if isinstance(result, list) else []

    async def delete(self, table: str, params: dict[str, str]) -> None:
        await self._request("DELETE", f"/rest/v1/{table}", params=params)

    async def store_private_evidence(self, content: bytes, camera_id: str | None) -> dict[str, str] | None:
        settings = get_settings()
        if not settings.evidence_bucket:
            return None
        timestamp = datetime.now(UTC).strftime("%Y/%m/%d")
        source = camera_id or "unassigned"
        object_path = f"detections/{timestamp}/{source}/{datetime.now(UTC).strftime('%H%M%S')}-{__import__('uuid').uuid4().hex}.jpg"
        bucket = quote(settings.evidence_bucket, safe="")
        path = quote(object_path, safe="/")
        result = await self._request(
            "POST",
            f"/storage/v1/object/{bucket}/{path}",
            content=content,
            headers={"Content-Type": "image/jpeg", "x-upsert": "false"},
        )
        if result is None:
            return None
        return {"bucket": settings.evidence_bucket, "path": object_path}

    async def sign_private_evidence(self, reference: dict[str, str], expires_seconds: int = 300) -> str | None:
        settings = get_settings()
        bucket = quote(reference.get("bucket", ""), safe="")
        object_path = quote(reference.get("path", ""), safe="/")
        if not bucket or not object_path:
            return None
        result = await self._request(
            "POST",
            f"/storage/v1/object/sign/{bucket}/{object_path}",
            json_body={"expiresIn": min(max(expires_seconds, 60), 900)},
        )
        if not isinstance(result, dict) or not result.get("signedURL"):
            return None
        signed_url = str(result["signedURL"])
        return signed_url if signed_url.startswith("http") else f"{settings.supabase_url}/storage/v1{signed_url}"


def new_alert_id() -> str:
    from uuid import uuid4

    return f"AI-{uuid4().hex[:16].upper()}"
