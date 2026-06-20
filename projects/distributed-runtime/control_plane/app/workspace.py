"""Validated workspace, report, and scenario access for the control plane."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import yaml

from .config import Settings


class ScenarioError(ValueError):
    pass


def read_workspace(settings: Settings) -> dict[str, Any]:
    workspace_path = settings.root / "workspace.yaml"
    workspace = yaml.safe_load(workspace_path.read_text(encoding="utf-8")) or {}
    active_goals = workspace.get("active_goals", [])
    agents = workspace.get("agent_roster", {})
    return {
        "workspace": workspace.get("workspace", {}),
        "goals": [{**goal, "exists": (settings.root / goal.get("goal_file", "")).is_file()} for goal in active_goals],
        "agents": [{"id": key, "path": value, "exists": (settings.root / value).is_file()} for key, value in agents.items()],
        "skills": [
            {"name": path.name, "path": str(path.relative_to(settings.root)), "exists": (path / "SKILL.md").is_file()}
            for path in sorted((settings.root / "skills").iterdir()) if path.is_dir()
        ],
        "julia_source": workspace.get("sources_of_truth", {}).get("julia", {}),
    }


def list_reports(settings: Settings) -> list[dict[str, Any]]:
    reports = []
    if not settings.reports_dir.exists():
        return reports
    for path in sorted(settings.reports_dir.glob("*.json"), reverse=True):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            reports.append({
                "name": path.name,
                "scenario": payload.get("scenario", "unknown"),
                "mode": payload.get("mode", "unknown"),
                "success": bool(payload.get("success")),
                "p95_ms": payload.get("latency_ms", {}).get("p95", 0),
                "throughput_flops_per_second": payload.get("throughput_flops_per_second", 0),
                "heat_score": payload.get("heat_score", 0),
                "path": str(path),
            })
        except (OSError, ValueError, json.JSONDecodeError):
            continue
    return reports


def read_report(settings: Settings, name: str) -> dict[str, Any]:
    filename = Path(name).name
    if filename != name or not filename.endswith(".json"):
        raise FileNotFoundError(name)
    path = (settings.reports_dir / filename).resolve()
    if settings.reports_dir.resolve() not in path.parents or not path.is_file():
        raise FileNotFoundError(name)
    return json.loads(path.read_text(encoding="utf-8"))


def list_scenarios(settings: Settings) -> list[dict[str, Any]]:
    root = settings.root / "projects" / "distributed-runtime" / "scenarios"
    rows = []
    for path in sorted(root.glob("*.yaml")) + sorted(settings.custom_scenarios_dir.glob("*.yaml")):
        try:
            payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            rows.append({
                "id": str(path.relative_to(settings.root)).replace("\\", "/"),
                "name": payload.get("name", path.stem),
                "path": str(path.relative_to(settings.root)).replace("\\", "/"),
                "builtin": path.parent == root,
                "workload": payload.get("workload", {}),
                "network": payload.get("network", {}),
                "workers": payload.get("workers"),
                "timeout_ms": payload.get("task_timeout_ms"),
            })
        except (OSError, yaml.YAMLError):
            continue
    return rows


def scenario_path(settings: Settings, scenario_id: str) -> Path:
    candidate = (settings.root / scenario_id).resolve()
    scenarios_root = (settings.root / "projects" / "distributed-runtime" / "scenarios").resolve()
    if scenarios_root not in candidate.parents or candidate.suffix != ".yaml" or not candidate.is_file():
        raise ScenarioError("unknown scenario")
    return candidate


def _integer(value: Any, name: str, minimum: int, maximum: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not minimum <= value <= maximum:
        raise ScenarioError(f"{name} must be an integer from {minimum} to {maximum}")
    return value


def _number(value: Any, name: str, minimum: float, maximum: float) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not minimum <= float(value) <= maximum:
        raise ScenarioError(f"{name} must be a number from {minimum} to {maximum}")
    return float(value)


def validate_editor_scenario(settings: Settings, data: dict[str, Any]) -> dict[str, Any]:
    raw_name = data.get("name", "")
    if not isinstance(raw_name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,62}", raw_name):
        raise ScenarioError("name must use lowercase letters, numbers, and hyphens")
    source = data.get("source")
    if source not in {"synthetic", "iris_fixture"}:
        raise ScenarioError("source must be synthetic or iris_fixture")
    payload: dict[str, Any] = {
        "schema_version": 1,
        "name": raw_name,
        "seed": _integer(data.get("seed"), "seed", 0, 2**63 - 1),
        "workers": _integer(data.get("workers"), "workers", 1, settings.max_workers),
        "task_timeout_ms": _integer(data.get("task_timeout_ms"), "task_timeout_ms", 1000, settings.max_timeout_ms),
    }
    if source == "iris_fixture":
        payload["workload"] = {
            "source": "iris_fixture",
            "fixture": "../fixtures/iris-row-sharded-fixture.yaml",
            "rows": 30,
            "inner": 4,
            "cols": 3,
        }
    else:
        payload["workload"] = {
            "source": "synthetic",
            "rows": _integer(data.get("rows"), "rows", 1, settings.max_dimension),
            "inner": _integer(data.get("inner"), "inner", 1, settings.max_dimension),
            "cols": _integer(data.get("cols"), "cols", 1, settings.max_dimension),
        }
    payload["network"] = {
        "delay_ms": _number(data.get("delay_ms", 0), "delay_ms", 0, 60000),
        "jitter_ms": _number(data.get("jitter_ms", 0), "jitter_ms", 0, 60000),
        "loss_percent": _number(data.get("loss_percent", 0), "loss_percent", 0, 100),
        "rate_mbit": _number(data.get("rate_mbit", 0), "rate_mbit", 0, 100000),
    }
    return payload


def save_editor_scenario(settings: Settings, payload: dict[str, Any]) -> tuple[Path, str]:
    settings.custom_scenarios_dir.mkdir(parents=True, exist_ok=True)
    name = payload["name"]
    version = 1
    while (settings.custom_scenarios_dir / f"{name}-v{version}.yaml").exists():
        version += 1
    path = settings.custom_scenarios_dir / f"{name}-v{version}.yaml"
    yaml_text = yaml.safe_dump(payload, sort_keys=False)
    path.write_text(yaml_text, encoding="utf-8")
    return path, yaml_text


def snapshot(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return f"# sha256: {digest}\n{text}"
