"""Import boundary that lets the existing drt CLI launch the web control plane."""

from __future__ import annotations

import sys
from pathlib import Path


def serve_control_plane(root: Path, *, host: str, port: int) -> None:
    package_root = root / "projects" / "distributed-runtime" / "control_plane"
    if not (package_root / "app" / "main.py").is_file():
        raise FileNotFoundError(package_root)
    if not (package_root / "frontend" / "dist" / "index.html").is_file():
        raise RuntimeError("dashboard frontend is not built; run `npm ci` and `npm run build` in projects/distributed-runtime/control_plane/frontend")
    sys.path.insert(0, str(package_root))
    try:
        from app.main import checked_run
    except ModuleNotFoundError as error:
        if error.name in {"fastapi", "uvicorn"}:
            raise RuntimeError("control-plane dependencies are missing; run `drt setup` and build the dashboard frontend") from error
        raise
    checked_run(root, host, port)
