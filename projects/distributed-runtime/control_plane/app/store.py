"""Durable, intentionally small SQLite storage layer for control-plane state."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any


def now() -> str:
    return datetime.now(UTC).isoformat()


class ControlStore:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path, check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            self.connection.execute("PRAGMA journal_mode=WAL")
            self.connection.execute("PRAGMA foreign_keys=ON")
            self.connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    action TEXT NOT NULL,
                    parameters_json TEXT NOT NULL,
                    scenario_snapshot TEXT,
                    requested_by TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    started_at TEXT,
                    completed_at TEXT,
                    exit_code INTEGER,
                    report_path TEXT,
                    event_path TEXT,
                    project_name TEXT,
                    error TEXT
                );
                CREATE TABLE IF NOT EXISTS job_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
                    created_at TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    action TEXT NOT NULL,
                    target TEXT NOT NULL,
                    detail_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS scenarios (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    path TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL,
                    created_by TEXT NOT NULL,
                    yaml_text TEXT NOT NULL
                );
                """
            )
            self.connection.commit()

    def close(self) -> None:
        with self.lock:
            self.connection.close()

    def create_job(
        self,
        *,
        action: str,
        parameters: dict[str, Any],
        requested_by: str,
        scenario_snapshot: str | None = None,
        report_path: str | None = None,
        event_path: str | None = None,
        project_name: str | None = None,
    ) -> dict[str, Any]:
        job_id = uuid.uuid4().hex
        created_at = now()
        row = {
            "id": job_id,
            "action": action,
            "parameters": parameters,
            "scenario_snapshot": scenario_snapshot,
            "requested_by": requested_by,
            "status": "queued",
            "created_at": created_at,
            "started_at": None,
            "completed_at": None,
            "exit_code": None,
            "report_path": report_path,
            "event_path": event_path,
            "project_name": project_name,
            "error": None,
        }
        with self.lock:
            self.connection.execute(
                """
                INSERT INTO jobs (id, action, parameters_json, scenario_snapshot, requested_by, status, created_at,
                    report_path, event_path, project_name)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (job_id, action, json.dumps(parameters, sort_keys=True), scenario_snapshot, requested_by, "queued", created_at,
                 report_path, event_path, project_name),
            )
            self.connection.commit()
        self.add_event(job_id, "job.queued", {"action": action})
        return row

    def update_job(self, job_id: str, **fields: Any) -> None:
        allowed = {"status", "started_at", "completed_at", "exit_code", "report_path", "event_path", "project_name", "error"}
        values = {key: value for key, value in fields.items() if key in allowed}
        if not values:
            return
        assignments = ", ".join(f"{key} = ?" for key in values)
        with self.lock:
            self.connection.execute(f"UPDATE jobs SET {assignments} WHERE id = ?", (*values.values(), job_id))
            self.connection.commit()

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self.lock:
            record = self.connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return self._job(record) if record else None

    def list_jobs(self, limit: int = 40) -> list[dict[str, Any]]:
        with self.lock:
            records = self.connection.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [self._job(record) for record in records]

    def active_job(self) -> dict[str, Any] | None:
        with self.lock:
            record = self.connection.execute(
                "SELECT * FROM jobs WHERE status IN ('queued', 'running', 'cancelling') ORDER BY created_at ASC LIMIT 1"
            ).fetchone()
        return self._job(record) if record else None

    def add_event(self, job_id: str, kind: str, payload: dict[str, Any]) -> None:
        with self.lock:
            self.connection.execute(
                "INSERT INTO job_events (job_id, created_at, kind, payload_json) VALUES (?, ?, ?, ?)",
                (job_id, now(), kind, json.dumps(payload, sort_keys=True)),
            )
            self.connection.commit()

    def events_after(self, event_id: int, limit: int = 250) -> list[dict[str, Any]]:
        with self.lock:
            records = self.connection.execute(
                "SELECT * FROM job_events WHERE id > ? ORDER BY id ASC LIMIT ?", (event_id, limit)
            ).fetchall()
        return [
            {"id": record["id"], "job_id": record["job_id"], "created_at": record["created_at"],
             "kind": record["kind"], "payload": json.loads(record["payload_json"])}
            for record in records
        ]

    def events_for_job(self, job_id: str, limit: int = 600) -> list[dict[str, Any]]:
        with self.lock:
            records = self.connection.execute(
                "SELECT * FROM job_events WHERE job_id = ? ORDER BY id ASC LIMIT ?", (job_id, limit)
            ).fetchall()
        return [
            {"id": record["id"], "created_at": record["created_at"], "kind": record["kind"],
             "payload": json.loads(record["payload_json"])}
            for record in records
        ]

    def audit(self, actor: str, action: str, target: str, detail: dict[str, Any]) -> None:
        with self.lock:
            self.connection.execute(
                "INSERT INTO audit_events (created_at, actor, action, target, detail_json) VALUES (?, ?, ?, ?, ?)",
                (now(), actor, action, target, json.dumps(detail, sort_keys=True)),
            )
            self.connection.commit()

    def add_scenario(self, name: str, path: Path, created_by: str, yaml_text: str) -> dict[str, Any]:
        scenario = {"id": uuid.uuid4().hex, "name": name, "path": str(path), "created_at": now(), "created_by": created_by, "yaml_text": yaml_text}
        with self.lock:
            self.connection.execute(
                "INSERT INTO scenarios (id, name, path, created_at, created_by, yaml_text) VALUES (?, ?, ?, ?, ?, ?)",
                (scenario["id"], scenario["name"], scenario["path"], scenario["created_at"], scenario["created_by"], scenario["yaml_text"]),
            )
            self.connection.commit()
        return scenario

    def prune(self, retention_days: int) -> None:
        cutoff = (datetime.now(UTC) - timedelta(days=retention_days)).isoformat()
        with self.lock:
            self.connection.execute("DELETE FROM job_events WHERE created_at < ?", (cutoff,))
            self.connection.execute("DELETE FROM audit_events WHERE created_at < ?", (cutoff,))
            self.connection.execute("DELETE FROM jobs WHERE completed_at IS NOT NULL AND completed_at < ?", (cutoff,))
            self.connection.commit()

    @staticmethod
    def _job(record: sqlite3.Row) -> dict[str, Any]:
        result = dict(record)
        result["parameters"] = json.loads(result.pop("parameters_json"))
        return result
