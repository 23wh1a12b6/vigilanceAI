from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Callable

import httpx
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import get_settings

logger = logging.getLogger("vigilanceai.auth")
bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Actor:
    user_id: str
    role: str


async def get_actor(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> Actor:
    settings = get_settings()
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="A Supabase access token is required.")
    configuration_error = settings.supabase_configuration_error
    if configuration_error:
        raise HTTPException(status_code=503, detail=configuration_error)

    headers = {
        "apikey": settings.supabase_publishable_key,
        "Authorization": f"Bearer {credentials.credentials}",
    }
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            user_response = await client.get(f"{settings.supabase_url}/auth/v1/user", headers=headers)
            if user_response.status_code in {401, 403}:
                raise HTTPException(status_code=401, detail="The Supabase session is invalid or expired.")
            user_response.raise_for_status()
            user = user_response.json()
            user_id = str(user.get("id", ""))
            if not user_id:
                raise HTTPException(status_code=401, detail="The Supabase session did not identify a user.")

            profile_response = await client.get(
                f"{settings.supabase_url}/rest/v1/profiles",
                params={"select": "role", "id": f"eq.{user_id}", "limit": "1"},
                headers={
                    "apikey": settings.supabase_service_role_key,
                    "Authorization": f"Bearer {settings.supabase_service_role_key}",
                },
            )
            profile_response.raise_for_status()
            profiles = profile_response.json()
    except HTTPException:
        raise
    except httpx.HTTPError as error:
        logger.warning("Supabase session/profile validation failed (%s)", type(error).__name__)
        raise HTTPException(status_code=503, detail="Could not verify the Supabase session.") from None

    role = profiles[0].get("role") if profiles else None
    if role not in {"administrator", "security_officer", "viewer"}:
        raise HTTPException(status_code=403, detail="This account does not have an active workspace role.")
    return Actor(user_id=user_id, role=role)


def require_roles(*allowed: str) -> Callable:
    async def dependency(actor: Actor = Depends(get_actor)) -> Actor:
        if actor.role not in allowed:
            raise HTTPException(status_code=403, detail="Your workspace role cannot perform this operation.")
        return actor

    return dependency
