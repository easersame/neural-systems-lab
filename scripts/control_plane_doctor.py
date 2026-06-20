#!/usr/bin/env python3
"""Linux deployment readiness checks for the DRT control plane."""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path


def check(command: list[str]) -> tuple[bool, str]:
    try:
        result = subprocess.run(command, text=True, capture_output=True, timeout=15)
    except (OSError, subprocess.SubprocessError) as error:
        return False, str(error)
    return result.returncode == 0, (result.stdout or result.stderr).strip()


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    checks: dict[str, dict[str, object]] = {}
    checks["linux"] = {"ok": platform.system() == "Linux", "detail": platform.platform()}
    docker = shutil.which("docker")
    checks["docker_command"] = {"ok": bool(docker), "detail": docker or "docker was not found"}
    docker_ok, docker_detail = check([docker, "version", "--format", "{{.Server.Os}}|{{.Server.Version}}"] if docker else ["false"])
    checks["docker_daemon"] = {"ok": docker_ok and "linux" in docker_detail.lower(), "detail": docker_detail}
    compose_ok, compose_detail = check([docker, "compose", "version"] if docker else ["false"])
    checks["docker_compose"] = {"ok": compose_ok, "detail": compose_detail}
    checks["caddy"] = {"ok": bool(shutil.which("caddy")), "detail": shutil.which("caddy") or "caddy was not found"}
    checks["frontend"] = {"ok": (root / "projects/distributed-runtime/control_plane/frontend/dist/index.html").is_file(), "detail": "run npm ci && npm run build"}
    checks["env_file"] = {"ok": Path("/etc/drt-control-plane.env").is_file(), "detail": "required for production"}
    checks["netem"] = {"ok": Path("/proc/modules").is_file() and "sch_netem" in Path("/proc/modules").read_text(encoding="utf-8"), "detail": "required for impaired simulation"}
    print(json.dumps({"root": str(root), "checks": checks}, indent=2, sort_keys=True))
    return 0 if all(bool(value["ok"]) for key, value in checks.items() if key != "netem") else 1


if __name__ == "__main__":
    raise SystemExit(main())
