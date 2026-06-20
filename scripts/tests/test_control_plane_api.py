from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = ROOT / "projects" / "distributed-runtime" / "control_plane"
sys.path.insert(0, str(PACKAGE_ROOT))

try:
    from fastapi.testclient import TestClient
    from app.config import Settings
    from app.main import create_app

    FASTAPI_AVAILABLE = True
except ModuleNotFoundError:
    FASTAPI_AVAILABLE = False


@unittest.skipUnless(FASTAPI_AVAILABLE, "FastAPI control-plane dependencies are not installed")
class ControlPlaneApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        (self.root / "projects/distributed-runtime/scenarios").mkdir(parents=True)
        (self.root / "projects/distributed-runtime/scenarios/fixtures").mkdir()
        (self.root / "skills/example").mkdir(parents=True)
        (self.root / "skills/example/SKILL.md").write_text("---\nname: example\ndescription: example testing skill description is deliberately long\n---\n", encoding="utf-8")
        (self.root / "workspace.yaml").write_text("workspace:\n  name: test\nactive_goals: []\nagent_roster: {}\n", encoding="utf-8")
        self.settings = Settings(
            root=self.root,
            environment="development",
            public_url=None,
            github_client_id=None,
            github_client_secret=None,
            session_secret=None,
            allowed_github_logins=frozenset(),
            database_path=self.root / ".tools/control-plane/control.sqlite3",
            state_dir=self.root / ".tools/control-plane",
            retention_days=90,
            max_workers=8,
            max_dimension=1024,
            max_timeout_ms=600000,
        )
        self.client = TestClient(create_app(self.root, self.settings))
        self.client.__enter__()

    def tearDown(self) -> None:
        self.client.__exit__(None, None, None)
        self.temporary.cleanup()

    def login(self) -> str:
        response = self.client.get("/api/v1/auth/login", follow_redirects=False)
        self.assertEqual(response.status_code, 307)
        session = self.client.get("/api/v1/session").json()
        self.assertTrue(session["authenticated"])
        return session["csrf"]

    def test_mutations_require_login_and_csrf(self) -> None:
        self.assertEqual(self.client.post("/api/v1/jobs", json={"action": "doctor"}).status_code, 401)
        csrf = self.login()
        self.assertEqual(self.client.post("/api/v1/jobs", json={"action": "doctor"}).status_code, 403)
        response = self.client.post("/api/v1/jobs", headers={"x-drt-csrf": csrf}, json={"action": "unknown"})
        self.assertEqual(response.status_code, 422)

    def test_compiled_single_page_client_is_served(self) -> None:
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Neural Systems Co-Design Lab", response.text)

    def test_scenarios_are_validated_and_saved_under_workspace(self) -> None:
        csrf = self.login()
        payload = {
            "name": "editor-smoke",
            "source": "synthetic",
            "seed": 10,
            "workers": 4,
            "task_timeout_ms": 10000,
            "rows": 96,
            "inner": 96,
            "cols": 96,
            "delay_ms": 0,
            "jitter_ms": 0,
            "loss_percent": 0,
            "rate_mbit": 0,
        }
        response = self.client.post("/api/v1/scenarios", headers={"x-drt-csrf": csrf}, json=payload)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["path"].startswith("projects/distributed-runtime/scenarios/custom/"))
        self.assertIn("schema_version: 1", body["yaml"])


if __name__ == "__main__":
    unittest.main()
