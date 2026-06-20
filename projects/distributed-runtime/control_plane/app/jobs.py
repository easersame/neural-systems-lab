"""Serial, allowlisted execution of the existing drt command line."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .config import Settings
from .store import ControlStore, now
from .workspace import ScenarioError, scenario_path, snapshot


class ActionError(ValueError):
    pass


@dataclass(frozen=True)
class ActionSpec:
    id: str
    label: str
    description: str
    destructive: bool = False
    needs_scenario: bool = False


ACTIONS = (
    ActionSpec("doctor", "Run doctor", "Inspect managed tools, build readiness, Docker, and netem."),
    ActionSpec("setup", "Setup managed tools", "Install or refresh workspace-managed tools.", True),
    ActionSpec("build-local", "Build local runtime", "Configure and build the C++ runtime."),
    ActionSpec("build-docker", "Build Docker image", "Build the coordinator and worker container image."),
    ActionSpec("run-iris", "Run Iris", "Run the Julia-backed local correctness workload."),
    ActionSpec("run-smoke", "Run smoke", "Run the deterministic local synthetic smoke workload."),
    ActionSpec("run-scale", "Run scale", "Run the deterministic local synthetic scale workload."),
    ActionSpec("run-scenario", "Run saved scenario", "Run a validated workspace scenario locally.", needs_scenario=True),
    ActionSpec("fixture-check", "Check Julia fixture", "Verify the committed Iris fixture is current."),
    ActionSpec("fixture-refresh", "Refresh Julia fixture", "Regenerate the committed Iris matrix fixture.", True),
    ActionSpec("test-quick", "Run quick verification", "Run Julia, CTest, local scenarios, and replay checks."),
    ActionSpec("test-full", "Run full verification", "Run quick verification plus Docker baseline and impairment checks."),
    ActionSpec("simulate-baseline", "Simulate baseline", "Launch an ephemeral Docker baseline cluster."),
    ActionSpec("simulate-impaired", "Simulate impaired", "Launch an ephemeral netem Docker cluster."),
    ActionSpec("clean-build", "Clean build", "Remove the generated runtime build directory.", True),
    ActionSpec("clean-reports", "Clean reports", "Remove generated runtime reports.", True),
    ActionSpec("clean-cache", "Clean cache", "Remove generated runtime caches.", True),
)
ACTION_BY_ID = {action.id: action for action in ACTIONS}


class JobManager:
    def __init__(self, settings: Settings, store: ControlStore) -> None:
        self.settings = settings
        self.store = store
        self._queue: deque[str] = deque()
        self._condition = threading.Condition()
        self._running_processes: dict[str, subprocess.Popen[str]] = {}
        self._stopping = False
        self.settings.jobs_dir.mkdir(parents=True, exist_ok=True)
        self._worker = threading.Thread(target=self._worker_loop, name="drt-control-jobs", daemon=True)
        self._worker.start()

    def close(self) -> None:
        with self._condition:
            self._stopping = True
            self._condition.notify_all()
        self._worker.join(timeout=5)

    def create(self, action_id: str, parameters: dict[str, Any], actor: str) -> dict[str, Any]:
        action = ACTION_BY_ID.get(action_id)
        if not action:
            raise ActionError("unknown action")
        self._validate_request(action, parameters)
        scenario_snapshot = None
        scenario_name = action_id.replace("run-", "")
        if action.needs_scenario:
            path = scenario_path(self.settings, str(parameters["scenario_id"]))
            scenario_snapshot = snapshot(path)
            scenario_name = path.stem
        elif action_id in {"run-iris", "run-smoke", "run-scale"}:
            scenario_name = action_id.removeprefix("run-")
        elif action_id.startswith("simulate-"):
            scenario_name = "smoke" if action_id.endswith("baseline") else "impaired"

        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        mode = "docker" if action_id.startswith("simulate-") else "local"
        report_path = None
        event_path = None
        project_name = None
        if action_id.startswith("run-") or action_id.startswith("simulate-"):
            report_path = str(self.settings.reports_dir / f"{stamp}-{scenario_name}-{mode}.json")
            event_path = str(self.settings.reports_dir / f"{stamp}-{scenario_name}-{mode}.events.ndjson")
        if action_id.startswith("simulate-"):
            project_name = "drt-job-" + stamp.lower()

        job = self.store.create_job(
            action=action_id,
            parameters=parameters,
            requested_by=actor,
            scenario_snapshot=scenario_snapshot,
            report_path=report_path,
            event_path=event_path,
            project_name=project_name,
        )
        self.store.audit(actor, "job.create", job["id"], {"action": action_id, "parameters": parameters})
        with self._condition:
            self._queue.append(job["id"])
            self._condition.notify()
        return self.store.get_job(job["id"]) or job

    def cancel(self, job_id: str, actor: str) -> dict[str, Any]:
        job = self.store.get_job(job_id)
        if not job:
            raise ActionError("job not found")
        if job["status"] in {"succeeded", "failed", "cancelled"}:
            raise ActionError("job is already complete")
        self.store.update_job(job_id, status="cancelling")
        self.store.add_event(job_id, "job.cancelling", {"actor": actor})
        self.store.audit(actor, "job.cancel", job_id, {})
        with self._condition:
            try:
                self._queue.remove(job_id)
            except ValueError:
                pass
            self._condition.notify_all()
        process = self._running_processes.get(job_id)
        if process:
            self._terminate_process(process)
        self._teardown_compose(job)
        if not process:
            self.store.update_job(job_id, status="cancelled", completed_at=now())
            self.store.add_event(job_id, "job.cancelled", {"before_start": True})
        return self.store.get_job(job_id) or job

    def _validate_request(self, action: ActionSpec, parameters: dict[str, Any]) -> None:
        if action.destructive and parameters.get("confirmation") != action.id:
            raise ActionError("destructive action requires an exact confirmation")
        if action.needs_scenario:
            scenario_id = parameters.get("scenario_id")
            if not isinstance(scenario_id, str):
                raise ActionError("saved scenario is required")
        if set(parameters) - {"confirmation", "scenario_id"}:
            raise ActionError("unsupported action parameters")

    def _worker_loop(self) -> None:
        while not self._stopping:
            with self._condition:
                while not self._queue and not self._stopping:
                    self._condition.wait(timeout=1)
                if self._stopping:
                    return
                job_id = self._queue.popleft()
            job = self.store.get_job(job_id)
            if job and job["status"] == "queued":
                self._execute(job)

    def _execute(self, job: dict[str, Any]) -> None:
        job_id = job["id"]
        action = ACTION_BY_ID[job["action"]]
        job_dir = self.settings.jobs_dir / job_id
        job_dir.mkdir(parents=True, exist_ok=True)
        output_path = job_dir / "output.log"
        command = self._command(job)
        self.store.update_job(job_id, status="running", started_at=now())
        self.store.add_event(job_id, "job.started", {"action": action.id, "command": command})
        stop_tailer = threading.Event()
        tailer = threading.Thread(target=self._tail_runtime_events, args=(job, stop_tailer), daemon=True)
        tailer.start()
        monitor = threading.Thread(target=self._monitor_containers, args=(job, stop_tailer), daemon=True)
        monitor.start()
        telemetry_stopped = False
        try:
            kwargs: dict[str, Any] = {
                "cwd": self.settings.root,
                "stdout": subprocess.PIPE,
                "stderr": subprocess.STDOUT,
                "text": True,
                "bufsize": 1,
            }
            if os.name == "nt":
                kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
            else:
                kwargs["start_new_session"] = True
            process = subprocess.Popen(command, **kwargs)
            self._running_processes[job_id] = process
            with output_path.open("w", encoding="utf-8") as output:
                assert process.stdout is not None
                for line in process.stdout:
                    output.write(line)
                    output.flush()
                    self.store.add_event(job_id, "job.log", {"line": line.rstrip()})
            exit_code = process.wait()
            stop_tailer.set()
            tailer.join(timeout=2)
            monitor.join(timeout=2)
            telemetry_stopped = True
            current = self.store.get_job(job_id)
            cancelled = current and current["status"] == "cancelling"
            status = "cancelled" if cancelled else ("succeeded" if exit_code == 0 else "failed")
            error = None if status == "succeeded" else f"drt exited with code {exit_code}"
            self.store.update_job(job_id, status=status, completed_at=now(), exit_code=exit_code, error=error)
            self.store.add_event(job_id, f"job.{status}", {"exit_code": exit_code})
        except Exception as error:  # Surface all runner failures in the durable job record.
            if not telemetry_stopped:
                stop_tailer.set()
                tailer.join(timeout=2)
                monitor.join(timeout=2)
                telemetry_stopped = True
            self.store.update_job(job_id, status="failed", completed_at=now(), error=str(error))
            self.store.add_event(job_id, "job.failed", {"error": str(error)})
        finally:
            self._running_processes.pop(job_id, None)
            if not telemetry_stopped:
                stop_tailer.set()
                tailer.join(timeout=2)
                monitor.join(timeout=2)
            self._teardown_compose(job)

    def _command(self, job: dict[str, Any]) -> list[str]:
        command = [sys.executable, str(self.settings.root / "scripts" / "drt.py"), "--json"]
        action = job["action"]
        report = job.get("report_path")
        event = job.get("event_path")
        if action == "doctor":
            return command + ["doctor"]
        if action == "setup":
            return command + ["setup"]
        if action == "build-local":
            return command + ["build", "local"]
        if action == "build-docker":
            return command + ["build", "docker"]
        if action in {"run-iris", "run-smoke", "run-scale"}:
            return command + ["run", action.removeprefix("run-"), "--report", str(report), "--event-log", str(event)]
        if action == "run-scenario":
            return command + ["run", str(job["parameters"]["scenario_id"]), "--report", str(report), "--event-log", str(event)]
        if action == "fixture-check":
            return command + ["fixture", "check"]
        if action == "fixture-refresh":
            return command + ["fixture", "refresh"]
        if action == "test-quick":
            return command + ["test"]
        if action == "test-full":
            return command + ["test", "full"]
        if action == "simulate-baseline":
            return command + ["simulate", "baseline", "--report", str(report), "--event-log", str(event), "--project-name", str(job["project_name"])]
        if action == "simulate-impaired":
            return command + ["simulate", "impaired", "--report", str(report), "--event-log", str(event), "--project-name", str(job["project_name"])]
        if action.startswith("clean-"):
            return command + ["clean", action.removeprefix("clean-"), "--yes"]
        raise ActionError("action has no command mapping")

    def _tail_runtime_events(self, job: dict[str, Any], stop: threading.Event) -> None:
        if not job.get("event_path"):
            return
        path = Path(str(job["event_path"]))
        offset = 0
        def consume() -> None:
            nonlocal offset
            if not path.exists():
                return
            try:
                with path.open("r", encoding="utf-8") as source:
                    source.seek(offset)
                    while line := source.readline():
                        offset = source.tell()
                        try:
                            event = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        if event.get("schema_version") == 1 and isinstance(event.get("kind"), str):
                            self.store.add_event(job["id"], "runtime.event", event)
            except OSError:
                return

        while not stop.is_set():
            consume()
            stop.wait(0.3)
        # The runtime flushes before process exit; one final pass preserves terminal events.
        consume()

    def _monitor_containers(self, job: dict[str, Any], stop: threading.Event) -> None:
        project = job.get("project_name")
        docker = shutil.which("docker")
        if not project or not docker:
            return
        compose = self.settings.root / "projects" / "distributed-runtime" / "docker-compose.yml"
        last_payload = ""
        while not stop.wait(1.5):
            try:
                result = subprocess.run(
                    [docker, "compose", "-f", str(compose), "--project-name", str(project), "ps", "--format", "json"],
                    cwd=self.settings.root,
                    text=True,
                    capture_output=True,
                    timeout=8,
                )
                if result.returncode != 0:
                    continue
                raw = result.stdout.strip()
                containers = [] if not raw else json.loads(raw)
                if isinstance(containers, dict):
                    containers = [containers]
                payload = json.dumps(containers, sort_keys=True)
                if payload != last_payload:
                    self.store.add_event(job["id"], "docker.containers", {"containers": containers})
                    last_payload = payload
            except (OSError, ValueError, subprocess.SubprocessError):
                continue

    def _teardown_compose(self, job: dict[str, Any]) -> None:
        project = job.get("project_name")
        docker = shutil.which("docker")
        if not project or not docker:
            return
        compose = self.settings.root / "projects" / "distributed-runtime" / "docker-compose.yml"
        subprocess.run(
            [docker, "compose", "-f", str(compose), "--project-name", str(project), "down", "--volumes", "--remove-orphans"],
            cwd=self.settings.root,
            text=True,
            capture_output=True,
            timeout=45,
        )

    @staticmethod
    def _terminate_process(process: subprocess.Popen[str]) -> None:
        if process.poll() is not None:
            return
        if os.name == "nt":
            subprocess.run(["taskkill", "/pid", str(process.pid), "/t", "/f"], text=True, capture_output=True)
        else:
            os.killpg(process.pid, signal.SIGTERM)
