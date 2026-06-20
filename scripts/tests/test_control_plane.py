from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = ROOT / "projects" / "distributed-runtime" / "control_plane"
sys.path.insert(0, str(PACKAGE_ROOT))

from app.config import Settings
from app.jobs import ACTION_BY_ID, JobManager
from app.store import ControlStore
from app.workspace import ScenarioError, save_editor_scenario, validate_editor_scenario


class ControlPlaneTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        (self.root / "projects/distributed-runtime/scenarios").mkdir(parents=True)
        (self.root / "projects/distributed-runtime/scenarios/fixtures").mkdir()
        (self.root / "scripts").mkdir()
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
        self.store = ControlStore(self.settings.database_path)

    def tearDown(self) -> None:
        self.store.close()
        self.temporary.cleanup()

    def test_action_catalog_excludes_arbitrary_commands(self) -> None:
        self.assertIn("run-smoke", ACTION_BY_ID)
        self.assertNotIn("shell", ACTION_BY_ID)

    def test_editor_validation_enforces_workspace_limits(self) -> None:
        payload = validate_editor_scenario(
            self.settings,
            {
                "name": "my-smoke",
                "source": "synthetic",
                "seed": 7,
                "workers": 4,
                "task_timeout_ms": 10000,
                "rows": 96,
                "inner": 96,
                "cols": 96,
                "delay_ms": 0,
                "jitter_ms": 0,
                "loss_percent": 0,
                "rate_mbit": 0,
            },
        )
        path, yaml_text = save_editor_scenario(self.settings, payload)
        self.assertTrue(path.is_file())
        self.assertIn("synthetic", yaml_text)
        with self.assertRaises(ScenarioError):
            validate_editor_scenario(self.settings, {**payload, "workers": 9, "source": "synthetic"})

    def test_store_persists_job_events(self) -> None:
        job = self.store.create_job(action="doctor", parameters={}, requested_by="local-owner")
        self.store.add_event(job["id"], "job.started", {"action": "doctor"})
        events = self.store.events_for_job(job["id"])
        self.assertEqual(events[0]["kind"], "job.queued")
        self.assertEqual(events[1]["kind"], "job.started")

    def test_destructive_job_requires_exact_confirmation(self) -> None:
        manager = JobManager(self.settings, self.store)
        try:
            with self.assertRaises(Exception):
                manager.create("clean-reports", {"confirmation": "wrong"}, "local-owner")
        finally:
            manager.close()


if __name__ == "__main__":
    unittest.main()
