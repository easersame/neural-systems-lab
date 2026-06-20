"""FastAPI application for the owner-only Neural Systems Co-Design Lab control plane."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import secrets
import urllib.parse
import urllib.request
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.sessions import SessionMiddleware

from .config import ConfigurationError, Settings, load_settings, validate_production_settings
from .jobs import ACTIONS, ActionError, JobManager
from .store import ControlStore
from .workspace import (
    ScenarioError,
    list_reports,
    list_scenarios,
    read_report,
    read_workspace,
    save_editor_scenario,
    validate_editor_scenario,
)


class JobRequest(BaseModel):
    action: str = Field(min_length=1, max_length=64)
    parameters: dict[str, Any] = Field(default_factory=dict)


class ScenarioRequest(BaseModel):
    name: str
    source: str
    seed: int
    workers: int
    task_timeout_ms: int
    rows: int = 96
    inner: int = 96
    cols: int = 96
    delay_ms: float = 0
    jitter_ms: float = 0
    loss_percent: float = 0
    rate_mbit: float = 0


def _csrf_token(request: Request) -> str:
    token = request.session.get("csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf"] = token
    return str(token)


def _actor(request: Request) -> str:
    actor = request.session.get("actor")
    if not actor:
        raise HTTPException(status_code=401, detail="authentication required")
    return str(actor)


def _allowed_origin(settings: Settings, origin: str) -> bool:
    if settings.public_url and origin.rstrip("/") == settings.public_url.rstrip("/"):
        return True
    if settings.development:
        parsed = urllib.parse.urlparse(origin)
        return parsed.hostname in {"127.0.0.1", "localhost", "::1"}
    return False


def _require_csrf(request: Request, settings: Settings, actor: str) -> str:
    origin = request.headers.get("origin")
    if origin and not _allowed_origin(settings, origin):
        raise HTTPException(status_code=403, detail="request origin is not allowed")
    supplied = request.headers.get("x-drt-csrf")
    expected = request.session.get("csrf")
    if not supplied or not expected or not secrets.compare_digest(str(supplied), str(expected)):
        raise HTTPException(status_code=403, detail="CSRF validation failed")
    return actor


def _github_token(code: str, verifier: str, settings: Settings) -> dict[str, Any]:
    assert settings.github_client_id and settings.github_client_secret and settings.public_url
    redirect_uri = settings.public_url.rstrip("/") + "/api/v1/auth/callback"
    body = urllib.parse.urlencode(
        {
            "client_id": settings.github_client_id,
            "client_secret": settings.github_client_secret,
            "code": code,
            "redirect_uri": redirect_uri,
            "code_verifier": verifier,
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        "https://github.com/login/oauth/access_token",
        data=body,
        headers={"Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=15) as response:  # nosec B310: fixed GitHub OAuth endpoint
        token = json.load(response)
    access_token = token.get("access_token")
    if not isinstance(access_token, str):
        raise ValueError("GitHub did not return an access token")
    user_request = urllib.request.Request(
        "https://api.github.com/user",
        headers={"Accept": "application/vnd.github+json", "Authorization": f"Bearer {access_token}", "User-Agent": "drt-control-plane"},
    )
    with urllib.request.urlopen(user_request, timeout=15) as response:  # nosec B310: fixed GitHub API endpoint
        user = json.load(response)
    if not isinstance(user, dict) or not isinstance(user.get("login"), str):
        raise ValueError("GitHub did not return a user login")
    return user


def create_app(root: Path, settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings(root)
    store = ControlStore(settings.database_path)
    manager = JobManager(settings, store)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        try:
            yield
        finally:
            manager.close()
            store.close()

    app = FastAPI(title="Neural Systems Co-Design Lab Control Plane", version="0.2.0", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.session_secret or "local-development-session-secret-not-for-production",
        https_only=settings.production,
        same_site="lax",
        max_age=60 * 60 * 12,
    )
    app.state.settings = settings
    app.state.store = store
    app.state.jobs = manager
    store.prune(settings.retention_days)

    def mutating_actor(request: Request) -> str:
        return _require_csrf(request, settings, _actor(request))

    @app.get("/api/v1/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "environment": settings.environment}

    @app.get("/api/v1/session")
    def session(request: Request) -> dict[str, Any]:
        actor = request.session.get("actor")
        return {
            "authenticated": bool(actor),
            "actor": actor,
            "csrf": _csrf_token(request) if actor else None,
            "development_login": settings.development,
        }

    @app.get("/api/v1/auth/login")
    def login(request: Request) -> RedirectResponse:
        if settings.development:
            host = request.client.host if request.client else ""
            if host not in {"127.0.0.1", "::1", "localhost", "testclient"}:
                raise HTTPException(status_code=403, detail="development login is loopback-only")
            request.session["actor"] = "local-owner"
            _csrf_token(request)
            return RedirectResponse(url="/")
        assert settings.github_client_id and settings.public_url
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("utf-8")).digest()).rstrip(b"=").decode("ascii")
        request.session["oauth_state"] = state
        request.session["oauth_verifier"] = verifier
        query = urllib.parse.urlencode(
            {
                "client_id": settings.github_client_id,
                "redirect_uri": settings.public_url.rstrip("/") + "/api/v1/auth/callback",
                "scope": "read:user",
                "state": state,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
            }
        )
        return RedirectResponse(url="https://github.com/login/oauth/authorize?" + query)

    @app.get("/api/v1/auth/callback")
    def auth_callback(request: Request, code: str, state: str) -> RedirectResponse:
        expected = request.session.pop("oauth_state", None)
        verifier = request.session.pop("oauth_verifier", None)
        if not expected or not verifier or not secrets.compare_digest(str(expected), state):
            raise HTTPException(status_code=403, detail="OAuth state validation failed")
        try:
            user = _github_token(code, str(verifier), settings)
        except (OSError, ValueError) as error:
            raise HTTPException(status_code=502, detail=f"GitHub sign-in failed: {error}") from error
        login_name = str(user["login"]).lower()
        if login_name not in settings.allowed_github_logins:
            raise HTTPException(status_code=403, detail="GitHub account is not allowed")
        request.session["actor"] = login_name
        _csrf_token(request)
        store.audit(login_name, "auth.login", login_name, {"github_id": user.get("id")})
        return RedirectResponse(url="/")

    @app.post("/api/v1/auth/logout")
    def logout(request: Request, actor: str = Depends(mutating_actor)) -> dict[str, bool]:
        store.audit(actor, "auth.logout", actor, {})
        request.session.clear()
        return {"ok": True}

    @app.get("/api/v1/actions")
    def actions(_: str = Depends(_actor)) -> list[dict[str, Any]]:
        return [action.__dict__ for action in ACTIONS]

    @app.get("/api/v1/workspace")
    def workspace(_: str = Depends(_actor)) -> dict[str, Any]:
        return read_workspace(settings)

    @app.get("/api/v1/reports")
    def reports(_: str = Depends(_actor)) -> list[dict[str, Any]]:
        return list_reports(settings)

    @app.get("/api/v1/reports/{name}")
    def report(name: str, _: str = Depends(_actor)) -> dict[str, Any]:
        try:
            return read_report(settings, name)
        except FileNotFoundError as error:
            raise HTTPException(status_code=404, detail="report not found") from error

    @app.get("/api/v1/scenarios")
    def scenarios(_: str = Depends(_actor)) -> list[dict[str, Any]]:
        return list_scenarios(settings)

    @app.post("/api/v1/scenarios")
    def save_scenario(request: Request, data: ScenarioRequest, actor: str = Depends(mutating_actor)) -> dict[str, Any]:
        try:
            payload = validate_editor_scenario(settings, data.model_dump())
            path, yaml_text = save_editor_scenario(settings, payload)
        except ScenarioError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        scenario = store.add_scenario(payload["name"], path, actor, yaml_text)
        store.audit(actor, "scenario.create", scenario["id"], {"path": str(path)})
        return {"scenario": scenario, "yaml": yaml_text, "path": str(path.relative_to(settings.root)).replace("\\", "/")}

    @app.get("/api/v1/jobs")
    def jobs(_: str = Depends(_actor)) -> list[dict[str, Any]]:
        return store.list_jobs()

    @app.get("/api/v1/jobs/{job_id}")
    def job(job_id: str, _: str = Depends(_actor)) -> dict[str, Any]:
        record = store.get_job(job_id)
        if not record:
            raise HTTPException(status_code=404, detail="job not found")
        record["events"] = store.events_for_job(job_id)
        return record

    @app.post("/api/v1/jobs")
    def create_job(request: Request, data: JobRequest, actor: str = Depends(mutating_actor)) -> dict[str, Any]:
        try:
            return manager.create(data.action, data.parameters, actor)
        except (ActionError, ScenarioError) as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    @app.post("/api/v1/jobs/{job_id}/cancel")
    def cancel_job(request: Request, job_id: str, actor: str = Depends(mutating_actor)) -> dict[str, Any]:
        try:
            return manager.cancel(job_id, actor)
        except ActionError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    @app.websocket("/api/v1/events")
    async def events(websocket: WebSocket) -> None:
        actor = websocket.session.get("actor")
        if not actor:
            await websocket.close(code=4401)
            return
        await websocket.accept()
        last_id = 0
        try:
            while True:
                payload = store.events_after(last_id)
                for event in payload:
                    last_id = event["id"]
                    await websocket.send_json(event)
                await asyncio.sleep(0.5)
        except WebSocketDisconnect:
            return

    frontend = Path(__file__).resolve().parents[1] / "frontend" / "dist"
    if frontend.is_dir():
        assets = frontend / "assets"
        if assets.is_dir():
            app.mount("/assets", StaticFiles(directory=assets), name="assets")

        @app.get("/{path:path}")
        def single_page(path: str) -> FileResponse:
            return FileResponse(frontend / "index.html")

    return app


def run(root: Path, host: str, port: int) -> None:
    import uvicorn

    settings = load_settings(root)
    validate_production_settings(settings, host)
    uvicorn.run(create_app(root, settings), host=host, port=port, log_level="info")


def checked_run(root: Path, host: str, port: int) -> None:
    try:
        run(root, host, port)
    except ConfigurationError as error:
        raise RuntimeError(str(error)) from error
