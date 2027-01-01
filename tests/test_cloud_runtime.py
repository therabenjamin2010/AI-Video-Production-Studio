import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from production.cloud_runtime import initialize_persistent_storage, inspect_provider_readiness


class CloudRuntimeSafetyTests(unittest.TestCase):
    def test_provider_readiness_never_contacts_provider(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            result = inspect_provider_readiness(Path(tmp))
        self.assertFalse(result["remote_api_contacted"])
        self.assertFalse(result["provisioning_enabled"])
        self.assertFalse(result["paid_compute_enabled"])

    def test_provider_credential_is_only_detected_not_exposed(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"RUNPOD_API_KEY": "secret-value"}, clear=True):
            result = inspect_provider_readiness(Path(tmp))
        self.assertTrue(result["credentials_configured"])
        self.assertNotIn("secret-value", str(result))

    def test_initialization_requires_explicit_confirmation(self):
        with self.assertRaises(ValueError):
            initialize_persistent_storage(Path("."), confirm=False)

    def test_initialization_refuses_unmounted_fallback(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"STUDIO_STORAGE_ROOT": tmp}, clear=True):
            with self.assertRaisesRegex(ValueError, "mounted volume"):
                initialize_persistent_storage(Path(tmp), confirm=True)

    def test_initialization_requires_configured_absolute_root(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, "not configured"):
                initialize_persistent_storage(Path("."), confirm=True)


if __name__ == "__main__":
    unittest.main()
