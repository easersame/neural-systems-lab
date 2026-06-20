#!/usr/bin/env python3
"""Start the FastAPI control plane from the workspace root."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Start the Neural Systems Co-Design Lab control plane")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8765, type=int)
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / "projects" / "distributed-runtime" / "control_plane"))
    try:
        from app.main import checked_run

        checked_run(root, args.host, args.port)
    except RuntimeError as error:
        print(f"control-plane error: {error}", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
