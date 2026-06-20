"""Configuration and startup safety checks for the control plane."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse


class ConfigurationError(RuntimeError):
    pass


@dataclass(frozen=True)
class Settings:
    root: Path
    environment: str
    public_url: str | None
    github_client_id: str | None
    github_client_secret: str | None
    session_secret: str | None
    allowed_github_logins: frozenset[str]
    database_path: Path
    state_dir: Path
    retention_days: int
    max_workers: int
    max_dimension: int
    max_timeout_ms: int

    @property
    def production(self) -> bool:
        return self.environment == "production"

    @property
    def development(self) -> bool:
        return not self.production

    @property
    def reports_dir(self) -> Path:
        return self.root / ".tools" / "runtime-reports"

    @property
    def jobs_dir(self) -> Path:
        return self.state_dir / "jobs"

    @property
    def custom_scenarios_dir(self) -> Path:
        return self.root / "projects" / "distributed-runtime" / "scenarios" / "custom"


def _csv_env(name: str) -> frozenset[str]:
    return frozenset(item.strip().lower() for item in os.getenv(name, "").split(",") if item.strip())


def load_settings(root: Path) -> Settings:
    root = root.resolve()
    state_dir = Path(os.getenv("DRT_CONTROL_STATE_DIR", root / ".tools" / "control-plane")).expanduser().resolve()
    settings = Settings(
        root=root,
        environment=os.getenv("DRT_CONTROL_ENV", "development").strip().lower(),
        public_url=os.getenv("DRT_PUBLIC_URL") or None,
        github_client_id=os.getenv("DRT_GITHUB_CLIENT_ID") or None,
        github_client_secret=os.getenv("DRT_GITHUB_CLIENT_SECRET") or None,
        session_secret=os.getenv("DRT_SESSION_SECRET") or None,
        allowed_github_logins=_csv_env("DRT_ALLOWED_GITHUB_LOGINS"),
        database_path=Path(os.getenv("DRT_CONTROL_DATABASE", state_dir / "control-plane.sqlite3")).expanduser().resolve(),
        state_dir=state_dir,
        retention_days=int(os.getenv("DRT_RETENTION_DAYS", "90")),
        max_workers=int(os.getenv("DRT_MAX_WORKERS", "8")),
        max_dimension=int(os.getenv("DRT_MAX_MATRIX_DIMENSION", "1024")),
        max_timeout_ms=int(os.getenv("DRT_MAX_TIMEOUT_MS", "600000")),
    )
    if settings.environment not in {"development", "production"}:
        raise ConfigurationError("DRT_CONTROL_ENV must be development or production")
    if settings.retention_days < 1 or settings.max_workers < 1 or settings.max_dimension < 1 or settings.max_timeout_ms < 1000:
        raise ConfigurationError("control-plane limits must be positive")
    return settings


def validate_production_settings(settings: Settings, host: str) -> None:
    if not settings.production:
        if host not in {"127.0.0.1", "::1", "localhost"}:
            raise ConfigurationError("development control plane must bind to loopback")
        return
    if host not in {"127.0.0.1", "::1", "localhost"}:
        raise ConfigurationError("production control plane must bind to loopback; put Caddy in front of it")
    if not settings.public_url or urlparse(settings.public_url).scheme != "https":
        raise ConfigurationError("production requires DRT_PUBLIC_URL with an https URL")
    if not settings.github_client_id or not settings.github_client_secret:
        raise ConfigurationError("production requires GitHub OAuth client credentials")
    if not settings.session_secret or len(settings.session_secret) < 32:
        raise ConfigurationError("production requires DRT_SESSION_SECRET with at least 32 characters")
    if not settings.allowed_github_logins:
        raise ConfigurationError("production requires DRT_ALLOWED_GITHUB_LOGINS")
