from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.api.auth import Actor, get_actor, require_roles


class SupabaseSessionValidationTests(unittest.IsolatedAsyncioTestCase):
    async def _get_actor_for_status(self, status_code: int, body: dict) -> int:
        class StubClient:
            def __init__(self, **_: object) -> None:
                pass

            async def __aenter__(self) -> StubClient:
                return self

            async def __aexit__(self, *_: object) -> None:
                return None

            async def get(self, url: str, **_: object) -> httpx.Response:
                request = httpx.Request("GET", url)
                return httpx.Response(status_code, json=body, request=request)

        settings = SimpleNamespace(
            supabase_url="https://project.example",
            supabase_publishable_key="publishable-key",
            supabase_service_role_key="service-role-key",
            supabase_configuration_error=None,
        )
        credentials = HTTPAuthorizationCredentials(
            scheme="Bearer",
            credentials="test-invalid-token",
        )
        with (
            patch("app.api.auth.get_settings", return_value=settings),
            patch("app.api.auth.httpx.AsyncClient", StubClient),
        ):
            try:
                await get_actor(credentials)
            except HTTPException as error:
                return error.status_code
        self.fail("Expected Supabase session validation to reject the request.")

    async def test_invalid_supabase_token_is_unauthorized(self) -> None:
        status_code = await self._get_actor_for_status(403, {"error_code": "bad_jwt"})

        self.assertEqual(status_code, 401)

    async def test_supabase_server_error_remains_service_unavailable(self) -> None:
        status_code = await self._get_actor_for_status(500, {"message": "upstream failure"})

        self.assertEqual(status_code, 503)

    async def test_admin_role_gate_allows_administrator(self) -> None:
        dependency = require_roles("administrator")

        actor = await dependency(Actor(user_id="admin-1", role="administrator"))

        self.assertEqual(actor.role, "administrator")

    async def test_admin_role_gate_rejects_viewer(self) -> None:
        dependency = require_roles("administrator")

        with self.assertRaises(HTTPException) as raised:
            await dependency(Actor(user_id="viewer-1", role="viewer"))

        self.assertEqual(raised.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()
