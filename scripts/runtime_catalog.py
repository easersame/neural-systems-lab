"""Shared runtime catalog used by the CLI and dashboard."""

from __future__ import annotations

SCENARIOS = {
    "iris": ("iris-row-sharded.yaml", "Julia-backed Iris correctness fixture"),
    "smoke": ("synthetic-smoke.yaml", "96x96 deterministic local baseline"),
    "scale": ("synthetic-scale.yaml", "512x512 deterministic scale scenario"),
    "impaired": ("synthetic-impaired.yaml", "96x96 network-impaired Docker simulation"),
}

FIXTURE_FILES = ("iris-left.csv", "iris-right.csv", "iris-expected.csv", "iris-row-sharded-fixture.yaml")
