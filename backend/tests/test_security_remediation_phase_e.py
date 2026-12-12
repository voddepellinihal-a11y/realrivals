"""Regression tests for the additional audit findings (Phase E)."""
import importlib.util
import pathlib
import unittest
from unittest.mock import patch

from app.core.config import Settings

ROOT = pathlib.Path(__file__).resolve().parents[2]


class EphemeralJwtSecret(unittest.TestCase):
    def test_dev_secret_is_not_a_published_constant(self):
        with patch.dict("os.environ", {"ENVIRONMENT": "development", "JWT_SECRET_KEY": ""}, clear=True):
            first = Settings()
            second = Settings()
        self.assertGreaterEqual(len(first.JWT_SECRET_KEY), 32)
        self.assertNotEqual(first.JWT_SECRET_KEY, second.JWT_SECRET_KEY)
        self.assertNotIn("dev-only-insecure", first.JWT_SECRET_KEY)

    def test_production_still_requires_a_real_secret(self):
        with patch.dict("os.environ", {"ENVIRONMENT": "production", "JWT_SECRET_KEY": ""}, clear=True):
            with self.assertRaises(ValueError):
                Settings()


class MigrationSafety(unittest.TestCase):
    def test_0016_downgrade_refuses_to_delete_xp_history(self):
        path = ROOT / "backend" / "alembic" / "versions" / "0016_widen_xp_source_id.py"
        spec = importlib.util.spec_from_file_location("rev0016", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with self.assertRaises(RuntimeError):
            module.downgrade()


class DeploymentConfig(unittest.TestCase):
    def test_docker_maps_the_nginx_port(self):
        compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn('"5173:80"', compose)
        self.assertNotIn('"5173:5173"', compose)

    def test_vite_proxy_is_configured(self):
        config = (ROOT / "frontend" / "vite.config.ts").read_text(encoding="utf-8")
        self.assertIn("proxy", config)
        self.assertIn("127.0.0.1:8000", config)

    def test_verify_script_reports_skipped_checks(self):
        script = (ROOT / "backend" / "tests" / "verify_render_runtime.py").read_text(encoding="utf-8")
        self.assertIn("[SKIP]", script)


if __name__ == "__main__":
    unittest.main()
