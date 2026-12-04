from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from app.config import get_settings


class SupabaseConfigurationTests(unittest.TestCase):
    def tearDown(self) -> None:
        get_settings.cache_clear()

    def test_legacy_supabase_key_is_accepted_as_publishable_key(self) -> None:
        get_settings.cache_clear()
        with patch.dict(
            os.environ,
            {
                "SUPABASE_URL": "https://project.example",
                "SUPABASE_KEY": "publishable-key",
                "SUPABASE_SERVICE_ROLE_KEY": "service-role-key",
            },
            clear=True,
        ):
            settings = get_settings()

        self.assertEqual(settings.supabase_publishable_key, "publishable-key")
        self.assertEqual(settings.supabase_service_role_key, "service-role-key")

    def test_service_role_key_is_not_accepted_as_publishable_key(self) -> None:
        get_settings.cache_clear()
        with patch.dict(
            os.environ,
            {
                "SUPABASE_URL": "https://project.example",
                "SUPABASE_KEY": "same-key",
                "SUPABASE_SERVICE_ROLE_KEY": "same-key",
            },
            clear=True,
        ):
            settings = get_settings()

        self.assertEqual(settings.supabase_publishable_key, "")
        self.assertEqual(settings.supabase_service_role_key, "same-key")
        self.assertIn("publishable/anon key", settings.supabase_configuration_error or "")

    def test_missing_service_role_key_has_a_specific_configuration_error(self) -> None:
        get_settings.cache_clear()
        with patch.dict(
            os.environ,
            {
                "SUPABASE_URL": "https://project.example",
                "SUPABASE_KEY": "publishable-key",
            },
            clear=True,
        ):
            settings = get_settings()

        self.assertEqual(
            settings.supabase_configuration_error,
            "SUPABASE_SERVICE_ROLE_KEY is not configured.",
        )

    def test_malformed_supabase_url_is_rejected(self) -> None:
        get_settings.cache_clear()
        with patch.dict(
            os.environ,
            {
                "SUPABASE_URL": "not-a-url",
                "SUPABASE_KEY": "publishable-key",
                "SUPABASE_SERVICE_ROLE_KEY": "service-role-key",
            },
            clear=True,
        ):
            settings = get_settings()

        self.assertEqual(
            settings.supabase_configuration_error,
            "SUPABASE_URL must be a valid HTTP(S) URL.",
        )

    def test_complete_supabase_settings_are_valid(self) -> None:
        get_settings.cache_clear()
        with patch.dict(
            os.environ,
            {
                "SUPABASE_URL": "https://project.example",
                "SUPABASE_PUBLISHABLE_KEY": "publishable-key",
                "SUPABASE_KEY": "legacy-key",
                "SUPABASE_SERVICE_ROLE_KEY": "service-role-key",
            },
            clear=True,
        ):
            settings = get_settings()

        self.assertEqual(settings.supabase_publishable_key, "publishable-key")
        self.assertIsNone(settings.supabase_configuration_error)
