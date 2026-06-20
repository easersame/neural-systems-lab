#!/usr/bin/env python3
"""Distributed Runtime (drt): friendly orchestration around the C++ runtime."""

from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from bootstrap_tools import (
    BootstrapError,
    JULIA_VERSION,
    MIN_NODE_VERSION,
    MIN_PYTHON_VERSION,
    ensure_tools,
    node_toolchain,
    version_text,
)
from control_plane_runner import serve_control_plane
from runtime_catalog import FIXTURE_FILES, SCENARIOS


VERSION = "0.1.0"
EXIT_SUCCESS = 0
EXIT_FAILURE = 1
EXIT_USAGE = 2
EXIT_PREREQUISITE = 3
EXIT_UNSUPPORTED = 4


class CliError(RuntimeError):
    def __init__(self, message: str, code: int = EXIT_FAILURE) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ToolPaths:
    python: Path | None
    cmake: Path | None
    ninja: Path | None
    zig_cxx: Path | None
    zig_ar: Path | None
    julia: Path | None
    docker: str | None


class RuntimeTool:
    def __init__(self, root: Path, *, json_output: bool = False) -> None:
        self.root = root.resolve()
        self.json_output = json_output

    @property
    def tools_dir(self) -> Path:
        return self.root / ".tools"

    @property
    def reports_dir(self) -> Path:
        return self.tools_dir / "runtime-reports"

    @property
    def runtime_dir(self) -> Path:
        return self.root / "projects" / "distributed-runtime"

    @property
    def dashboard_dir(self) -> Path:
        return self.runtime_dir / "dashboard"

    @property
    def scenarios_dir(self) -> Path:
        return self.runtime_dir / "scenarios"

    @property
    def cpp_dir(self) -> Path:
        return self.runtime_dir / "cpp"

    @property
    def build_dir(self) -> Path:
        return self.tools_dir / "build" / "distributed-runtime-drt"

    def emit(self, payload: dict[str, Any], *, text: str | None = None) -> None:
        if self.json_output:
            print(json.dumps(payload, sort_keys=True))
        elif text:
            print(text)

    def status(self, message: str) -> None:
        if not self.json_output:
            print(message, file=sys.stderr)

    def local_executable(self) -> Path:
        name = "runtime.exe" if os.name == "nt" else "runtime"
        return self.build_dir / name

    def tool_paths(self) -> ToolPaths:
        venv = self.root / ".venv"
        local_python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python3")
        local_bin = venv / ("Scripts" if os.name == "nt" else "bin")

        def local_or_path(name: str) -> Path | None:
            suffix = ".exe" if os.name == "nt" else ""
            candidate = local_bin / f"{name}{suffix}"
            if candidate.exists():
                return candidate
            found = shutil.which(name)
            return Path(found) if found else None

        julia_name = "julia.exe" if os.name == "nt" else "julia"
        julia_matches = list(self.tools_dir.glob(f"julia-*/bin/{julia_name}"))
        julia = julia_matches[0] if julia_matches else (Path(shutil.which("julia")) if shutil.which("julia") else None)
        zig_cxx = self.tools_dir / ("zig-cxx.cmd" if os.name == "nt" else "zig-cxx")
        zig_ar = self.tools_dir / ("zig-ar.cmd" if os.name == "nt" else "zig-ar")
        return ToolPaths(
            python=local_python if local_python.exists() else None,
            cmake=local_or_path("cmake"),
            ninja=local_or_path("ninja"),
            zig_cxx=zig_cxx if zig_cxx.exists() else None,
            zig_ar=zig_ar if zig_ar.exists() else None,
            julia=julia,
            docker=shutil.which("docker"),
        )

    def require(self, value: Path | str | None, description: str) -> Path | str:
        if not value:
            raise CliError(f"{description} is missing; run `drt setup` and then `drt doctor`", EXIT_PREREQUISITE)
        return value

    def command(
        self,
        arguments: list[str | Path],
        *,
        env: dict[str, str] | None = None,
        capture: bool = True,
        cwd: Path | None = None,
        timeout: float | None = None,
    ) -> subprocess.CompletedProcess[str]:
        command = [str(argument) for argument in arguments]
        self.status("[drt] " + " ".join(command))
        try:
            result = subprocess.run(
                command,
                cwd=cwd or self.root,
                env=env,
                text=True,
                capture_output=capture,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as error:
            raise CliError(f"command timed out after {int(timeout or 0)} seconds: {' '.join(command)}") from error
        if result.returncode != 0:
            details = (result.stderr or result.stdout or "command failed").strip()
            raise CliError(f"command failed ({result.returncode}): {' '.join(command)}\n{details}")
        return result

    def scenario_path(self, name_or_path: str) -> tuple[str, Path]:
        if name_or_path in SCENARIOS:
            filename, _ = SCENARIOS[name_or_path]
            return name_or_path, self.scenarios_dir / filename
        candidate = Path(name_or_path)
        if not candidate.is_absolute():
            candidate = (self.root / candidate).resolve()
        if not candidate.is_file():
            choices = ", ".join(SCENARIOS)
            raise CliError(f"unknown scenario `{name_or_path}`; use one of: {choices}, or provide a YAML file", EXIT_USAGE)
        return candidate.stem, candidate

    def worker_count(self, scenario: Path) -> int:
        match = re.search(r"(?m)^workers:\s*(\d+)\s*$", scenario.read_text(encoding="utf-8"))
        if not match:
            raise CliError(f"scenario has no valid workers value: {scenario}", EXIT_USAGE)
        return int(match.group(1))

    def report_path(self, scenario: str, mode: str, explicit: str | None = None) -> Path:
        if explicit:
            return Path(explicit).expanduser().resolve()
        timestamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        return self.reports_dir / f"{timestamp}-{scenario}-{mode}.json"

    def ensure_local_build(self) -> Path:
        tools = self.tool_paths()
        cmake = self.require(tools.cmake, "CMake")
        ninja = self.require(tools.ninja, "Ninja")
        zig_cxx = self.require(tools.zig_cxx, "managed Zig C++ compiler")
        zig_ar = self.require(tools.zig_ar, "managed Zig archiver")
        self.build_dir.mkdir(parents=True, exist_ok=True)
        configure = [
            cmake,
            "-S",
            self.cpp_dir,
            "-B",
            self.build_dir,
            "-G",
            "Ninja",
            f"-DCMAKE_MAKE_PROGRAM={ninja}",
            f"-DCMAKE_CXX_COMPILER={zig_cxx}",
            f"-DCMAKE_AR:FILEPATH={zig_ar}",
            f"-DCMAKE_CXX_COMPILER_AR:FILEPATH={zig_ar}",
            "-DCMAKE_CXX_FLAGS=-Wno-nullability-completeness",
        ]
        environment = dict(os.environ)
        environment["ZIG_GLOBAL_CACHE_DIR"] = str(self.tools_dir / "zig-cache")
        self.command(configure, env=environment)
        self.command([cmake, "--build", self.build_dir, "--config", "Debug"], env=environment)
        executable = self.local_executable()
        if not executable.exists():
            raise CliError("CMake completed but the runtime executable was not found")
        return executable

    def build_docker(self) -> dict[str, Any]:
        tools = self.tool_paths()
        docker = self.require(tools.docker, "Docker")
        self.ensure_docker_daemon(str(docker))
        self.command([docker, "compose", "-f", self.runtime_dir / "docker-compose.yml", "build", "coordinator"], timeout=600)
        return {"target": "docker", "image": "drt-runtime:local"}

    def ensure_docker_daemon(self, docker: str) -> None:
        result = subprocess.run([docker, "version", "--format", "{{.Server.Os}}"], text=True, capture_output=True)
        if result.returncode != 0:
            raise CliError("Docker daemon is unavailable; start a Linux-container Docker engine", EXIT_PREREQUISITE)
        if "linux" not in result.stdout.lower():
            raise CliError("Docker is not using Linux containers", EXIT_UNSUPPORTED)

    def netem_status(self, docker: str) -> tuple[bool | None, str]:
        image = "drt-runtime:local"
        exists = subprocess.run([docker, "image", "inspect", image], text=True, capture_output=True)
        if exists.returncode != 0:
            return None, "not checked; run `drt build docker` first"
        probe = subprocess.run(
            [
                docker,
                "run",
                "--rm",
                "--cap-add",
                "NET_ADMIN",
                "--entrypoint",
                "/bin/sh",
                image,
                "-c",
                "tc qdisc replace dev eth0 root netem delay 1ms; status=$?; tc qdisc del dev eth0 root 2>/dev/null; exit $status",
            ],
            text=True,
            capture_output=True,
        )
        if probe.returncode == 0:
            return True, "available"
        return False, (probe.stderr or probe.stdout or "sch_netem is unavailable").strip()

    def run_local(
        self,
        scenario_input: str,
        *,
        report: str | None = None,
        event_log: str | None = None,
        build: bool = True,
    ) -> dict[str, Any]:
        scenario_name, scenario = self.scenario_path(scenario_input)
        executable = self.ensure_local_build() if build else self.local_executable()
        if not executable.exists():
            raise CliError("runtime is not built; run `drt build local`", EXIT_PREREQUISITE)
        report_path = self.report_path(scenario_name, "local", report)
        command: list[str | Path] = [executable, "--scenario", scenario, "--mode", "local", "--report", report_path]
        if event_log:
            command += ["--event-log", Path(event_log).expanduser().resolve()]
        result = self.command(command)
        if not report_path.exists():
            raise CliError(f"runtime did not write its report: {report_path}")
        payload = json.loads(report_path.read_text(encoding="utf-8"))
        if not payload.get("success"):
            raise CliError("runtime reported an unsuccessful result")
        return {"scenario": scenario_name, "report": str(report_path), "runtime_output": result.stdout.strip(), "summary": payload}

    def fixture(self, action: str) -> dict[str, Any]:
        julia = self.require(self.tool_paths().julia, "Julia")
        script = self.root / "projects" / "neural-network" / "julia" / "scripts" / "generate_linear_algebra_report.jl"
        fixture_dir = self.scenarios_dir / "fixtures"
        if action == "refresh":
            self.command([julia, "--startup-file=no", "--compiled-modules=no", script, "--runtime-fixture", fixture_dir])
            return {"action": "refresh", "fixture": str(fixture_dir)}
        temporary = self.tools_dir / "drt-fixture-check"
        if temporary.exists():
            shutil.rmtree(temporary)
        self.command([julia, "--startup-file=no", "--compiled-modules=no", script, "--runtime-fixture", temporary])
        stale = [name for name in FIXTURE_FILES if not (fixture_dir / name).is_file() or (fixture_dir / name).read_bytes() != (temporary / name).read_bytes()]
        if stale:
            raise CliError("runtime fixture is stale: " + ", ".join(stale))
        return {"action": "check", "fixture": str(fixture_dir), "fresh": True}

    def test_quick(self) -> dict[str, Any]:
        tools = self.tool_paths()
        julia = self.require(tools.julia, "Julia")
        python = self.require(tools.python, "managed Python")
        verifier = self.root / "scripts" / "verify_julia.jl"
        self.command([julia, "--startup-file=no", "--compiled-modules=no", verifier, self.root])
        self.command([python, "-m", "unittest", "discover", "-s", self.root / "scripts" / "tests"])
        executable = self.ensure_local_build()
        ctest = Path(tools.cmake).parent / ("ctest.exe" if os.name == "nt" else "ctest")
        if not ctest.exists():
            found_ctest = shutil.which("ctest")
            ctest = Path(found_ctest) if found_ctest else Path()
        if not ctest.is_file():
            raise CliError("CTest is missing; run `drt setup`", EXIT_PREREQUISITE)
        self.command([ctest, "--test-dir", self.build_dir, "--output-on-failure"])
        reports = [self.run_local(name, build=False) for name in ("iris", "smoke", "scale")]
        replay_one = self.run_local("smoke", build=False)
        replay_two = self.run_local("smoke", build=False)
        first = replay_one["summary"]
        second = replay_two["summary"]
        if first["output_checksum"] != second["output_checksum"] or first["task_assignments"] != second["task_assignments"]:
            raise CliError("synthetic replay is not deterministic")
        return {"tier": "quick", "reports": reports, "replay_checksum": first["output_checksum"]}

    def simulate(
        self,
        profile: str,
        *,
        report: str | None = None,
        event_log: str | None = None,
        project_name: str | None = None,
    ) -> dict[str, Any]:
        scenario_alias = "smoke" if profile == "baseline" else "impaired"
        scenario_name, scenario = self.scenario_path(scenario_alias)
        docker = str(self.require(self.tool_paths().docker, "Docker"))
        self.build_docker()
        if profile == "impaired":
            available, detail = self.netem_status(docker)
            if not available:
                raise CliError(f"Docker host does not provide sch_netem: {detail}", EXIT_UNSUPPORTED)

        report_path = self.report_path(scenario_name, "docker", report)
        container_report = "/reports/" + report_path.name
        event_path = Path(event_log).expanduser().resolve() if event_log else None
        container_event_log = "/reports/" + event_path.name if event_path else ""
        compose = self.runtime_dir / "docker-compose.yml"
        project = project_name or ("drt-" + profile + "-" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d%H%M%S"))
        environment = dict(os.environ)
        environment.update(
            {
                "RUNTIME_SCENARIO": "/runtime/scenarios/" + scenario.name,
                "RUNTIME_REPORT": container_report,
                "RUNTIME_EVENT_LOG": container_event_log,
                "RUNTIME_HOST_REPORT_DIR": "../../.tools/runtime-reports",
            }
        )
        report_path.parent.mkdir(parents=True, exist_ok=True)
        if event_path:
            event_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.command(
                [docker, "compose", "-f", compose, "--project-name", project, "up", "--no-build", "--scale", "worker=" + str(self.worker_count(scenario)), "--exit-code-from", "coordinator"],
                env=environment,
                timeout=180,
            )
        finally:
            subprocess.run([docker, "compose", "-f", str(compose), "--project-name", project, "down", "--volumes", "--remove-orphans"], env=environment, text=True, capture_output=True)
        if not report_path.exists():
            raise CliError(f"Docker simulation did not write report: {report_path}")
        summary = json.loads(report_path.read_text(encoding="utf-8"))
        if not summary.get("success"):
            raise CliError("Docker simulation reported failure")
        return {
            "profile": profile,
            "report": str(report_path),
            "event_log": str(event_path) if event_path else None,
            "project_name": project,
            "summary": summary,
        }

    def doctor(self) -> dict[str, Any]:
        tools = self.tool_paths()
        node, npm, node_version, node_detail = node_toolchain()
        ctest = None
        if tools.cmake:
            candidate = tools.cmake.parent / ("ctest.exe" if os.name == "nt" else "ctest")
            ctest = candidate if candidate.is_file() else None
        python_ready = sys.version_info >= MIN_PYTHON_VERSION
        compiler_ready = bool(tools.ninja and tools.zig_cxx and tools.zig_ar)
        local_ready = bool(python_ready and tools.python and tools.cmake and ctest and tools.julia and compiler_ready)
        control_requirements = self.runtime_dir / "control_plane" / "requirements.txt"
        frontend_index = self.runtime_dir / "control_plane" / "frontend" / "dist" / "index.html"
        backend_ready = importlib.util.find_spec("fastapi") is not None and importlib.util.find_spec("uvicorn") is not None
        dashboard_ready = bool(
            node
            and npm
            and node_version
            and node_version >= MIN_NODE_VERSION
            and backend_ready
            and frontend_index.is_file()
        )
        details: dict[str, Any] = {
            "platform": {"system": platform.system(), "machine": platform.machine()},
            "python": {"version": sys.version.split()[0], "minimum": version_text(MIN_PYTHON_VERSION), "ready": python_ready},
            "managed_venv": bool(tools.python),
            "cmake": str(tools.cmake) if tools.cmake else None,
            "ninja": str(tools.ninja) if tools.ninja else None,
            "zig_wrappers": bool(tools.zig_cxx and tools.zig_ar),
            "ctest": str(ctest) if ctest else None,
            "julia": str(tools.julia) if tools.julia else None,
            "runtime_built": self.local_executable().exists(),
            "docker": {"command": tools.docker, "daemon": False, "netem": "not checked"},
        }
        if tools.docker:
            docker_result = subprocess.run([tools.docker, "version", "--format", "{{.Server.Os}}|{{.Server.Version}}"], text=True, capture_output=True)
            if docker_result.returncode == 0:
                details["docker"]["daemon"] = True
                details["docker"]["operating_system"] = docker_result.stdout.strip()
                available, netem_detail = self.netem_status(tools.docker)
                details["docker"]["netem"] = "available" if available else ("unavailable" if available is False else "not checked")
                details["docker"]["netem_detail"] = netem_detail
            else:
                details["docker"]["detail"] = (docker_result.stderr or docker_result.stdout).strip()
        details["ready_for_local"] = local_ready
        details["ready_for_dashboard"] = dashboard_ready
        details["control_plane"] = {
            "requirements": str(control_requirements) if control_requirements.is_file() else None,
            "fastapi": importlib.util.find_spec("fastapi") is not None,
            "uvicorn": importlib.util.find_spec("uvicorn") is not None,
            "node": node,
            "npm": npm,
            "node_version": version_text(node_version) if node_version else None,
            "node_minimum": version_text(MIN_NODE_VERSION),
            "node_detail": node_detail,
            "frontend_built": frontend_index.is_file(),
            "development_loopback_only": True,
        }
        return details

    def clean(self, target: str, *, confirm: bool) -> dict[str, Any]:
        options = {
            "build": [self.build_dir],
            "reports": [self.reports_dir],
            "cache": [self.tools_dir / "zig-cache", self.tools_dir / "drt-fixture-check"],
        }
        paths = [path for path in options[target] if path.exists()]
        if not confirm:
            return {"preview": [str(path) for path in paths], "message": "Pass --yes to remove these generated paths"}
        for path in paths:
            shutil.rmtree(path)
        return {"removed": [str(path) for path in paths]}

    def dashboard(self, host: str, port: int, *, open_browser: bool = False) -> None:
        try:
            if open_browser:
                import webbrowser

                webbrowser.open(f"http://{host}:{port}")
            serve_control_plane(self.root, host=host, port=port)
        except FileNotFoundError as error:
            raise CliError(f"dashboard assets are missing: {error}", EXIT_PREREQUISITE) from error
        except RuntimeError as error:
            raise CliError(str(error), EXIT_PREREQUISITE) from error
        except OSError as error:
            raise CliError(f"unable to start dashboard on {host}:{port}: {error}") from error


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="drt", description="Distributed Runtime (drt)")
    parser.add_argument("--version", action="version", version=f"drt {VERSION}")
    parser.add_argument("--json", action="store_true", dest="json_output", help="emit a single JSON result")
    subcommands = parser.add_subparsers(dest="command")

    setup = subcommands.add_parser("setup", help="install managed Windows/Linux tools")
    setup.add_argument("--skip-julia", action="store_true")
    setup.add_argument("--skip-python-tools", action="store_true")
    setup.add_argument("--skip-dashboard", action="store_true")
    subcommands.add_parser("doctor", help="inspect tool and Docker readiness")
    build = subcommands.add_parser("build", help="build local runtime or Docker image")
    build.add_argument("target", nargs="?", default="local", choices=("local", "docker"))
    subcommands.add_parser("scenarios", help="list bundled scenarios")

    run = subcommands.add_parser("run", help="run a local scenario")
    run.add_argument("scenario", help="iris, smoke, scale, impaired, or a YAML path")
    run.add_argument("--report")
    run.add_argument("--event-log")
    run.add_argument("--no-build", action="store_true")

    test = subcommands.add_parser("test", help="run runtime verification")
    test.add_argument("tier", nargs="?", default="quick", choices=("quick", "full"))
    simulate = subcommands.add_parser("simulate", help="run Docker Compose simulation")
    simulate.add_argument("profile", choices=("baseline", "impaired"))
    simulate.add_argument("--report")
    simulate.add_argument("--event-log")
    simulate.add_argument("--project-name")
    fixture = subcommands.add_parser("fixture", help="check or regenerate the Julia fixture")
    fixture.add_argument("action", choices=("check", "refresh"))
    dashboard = subcommands.add_parser("dashboard", help="serve the local web dashboard")
    dashboard.add_argument("--host", default="127.0.0.1")
    dashboard.add_argument("--port", type=int, default=8765)
    dashboard.add_argument("--open", action="store_true")

    report = subcommands.add_parser("report", help="list or inspect generated reports")
    report_subcommands = report.add_subparsers(dest="report_command", required=True)
    report_subcommands.add_parser("list")
    show = report_subcommands.add_parser("show")
    show.add_argument("path")

    clean = subcommands.add_parser("clean", help="remove generated state safely")
    clean.add_argument("target", choices=("build", "reports", "cache"))
    clean.add_argument("--yes", action="store_true")
    return parser


def interactive_arguments() -> list[str]:
    choices = [
        ("Doctor", ["doctor"]),
        ("Setup managed tools", ["setup"]),
        ("Build local runtime", ["build", "local"]),
        ("Run Iris correctness", ["run", "iris"]),
        ("Run synthetic smoke", ["run", "smoke"]),
        ("Run synthetic scale", ["run", "scale"]),
        ("Run quick tests", ["test"]),
        ("Open dashboard", ["dashboard"]),
        ("Run Docker baseline", ["simulate", "baseline"]),
        ("Run Docker impaired", ["simulate", "impaired"]),
        ("List reports", ["report", "list"]),
        ("Exit", []),
    ]
    print("Distributed Runtime (drt)")
    for index, (label, _) in enumerate(choices, start=1):
        print(f"  {index}. {label}")
    try:
        selected = int(input("Choose an action: ").strip())
    except (ValueError, EOFError):
        raise CliError("choose a numbered menu action", EXIT_USAGE) from None
    if selected < 1 or selected > len(choices):
        raise CliError("choose a valid numbered menu action", EXIT_USAGE)
    return choices[selected - 1][1]


def report_listing(tool: RuntimeTool) -> dict[str, Any]:
    reports = sorted(tool.reports_dir.glob("*.json"), reverse=True) if tool.reports_dir.exists() else []
    return {"reports": [str(path) for path in reports]}


def report_show(path: str) -> dict[str, Any]:
    report_path = Path(path).expanduser().resolve()
    if not report_path.is_file():
        raise CliError(f"report does not exist: {report_path}", EXIT_USAGE)
    return json.loads(report_path.read_text(encoding="utf-8"))


def human_summary(payload: dict[str, Any]) -> str:
    summary = payload.get("summary")
    if isinstance(summary, dict):
        return (
            f"scenario={summary.get('scenario')} success={summary.get('success')} "
            f"checksum={summary.get('output_checksum')} p95_ms={summary.get('latency_ms', {}).get('p95')} "
            f"report={payload.get('report')}"
        )
    if "reports" in payload:
        reports = payload["reports"]
        if all(isinstance(report, str) for report in reports):
            return "\n".join(reports) or "No reports found."
        return f"quick tests passed: {len(reports)} local scenarios and deterministic replay verified"
    if "preview" in payload:
        return "\n".join(payload["preview"]) + "\nPass --yes to remove these generated paths."
    return json.dumps(payload, indent=2, sort_keys=True)


def dispatch(tool: RuntimeTool, args: argparse.Namespace) -> dict[str, Any]:
    if args.command == "setup":
        try:
            return ensure_tools(
                tool.root,
                skip_julia=args.skip_julia,
                skip_python_tools=args.skip_python_tools,
                skip_dashboard=args.skip_dashboard,
            )
        except BootstrapError as error:
            raise CliError(str(error), EXIT_UNSUPPORTED if platform.system() == "Darwin" else EXIT_FAILURE) from error
    if args.command == "doctor":
        return tool.doctor()
    if args.command == "build":
        return {"target": "local", "executable": str(tool.ensure_local_build())} if args.target == "local" else tool.build_docker()
    if args.command == "scenarios":
        return {"scenarios": [{"name": name, "path": filename, "description": description} for name, (filename, description) in SCENARIOS.items()]}
    if args.command == "run":
        return tool.run_local(args.scenario, report=args.report, event_log=args.event_log, build=not args.no_build)
    if args.command == "fixture":
        return tool.fixture(args.action)
    if args.command == "test":
        quick = tool.test_quick()
        if args.tier == "full":
            baseline = tool.simulate("baseline")
            impaired = tool.simulate("impaired")
            if impaired["summary"]["latency_ms"]["p95"] <= baseline["summary"]["latency_ms"]["p95"] or impaired["summary"]["throughput_flops_per_second"] >= baseline["summary"]["throughput_flops_per_second"]:
                raise CliError("impaired simulation did not show expected directional metrics")
            quick.update({"tier": "full", "baseline": baseline, "impaired": impaired})
        return quick
    if args.command == "simulate":
        return tool.simulate(
            args.profile,
            report=args.report,
            event_log=args.event_log,
            project_name=args.project_name,
        )
    if args.command == "report":
        return report_listing(tool) if args.report_command == "list" else report_show(args.path)
    if args.command == "clean":
        return tool.clean(args.target, confirm=args.yes)
    raise CliError("choose a command; run `drt --help` for details", EXIT_USAGE)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    raw_args = list(sys.argv[1:] if argv is None else argv)
    if not raw_args:
        if sys.stdin.isatty():
            raw_args = interactive_arguments()
        else:
            parser.print_help()
            return EXIT_USAGE
    if "--json" in raw_args:
        raw_args = [argument for argument in raw_args if argument != "--json"]
        raw_args.insert(0, "--json")
    args = parser.parse_args(raw_args)
    tool = RuntimeTool(Path(__file__).resolve().parents[1], json_output=args.json_output)
    try:
        if args.command == "dashboard":
            tool.dashboard(args.host, args.port, open_browser=args.open)
            return EXIT_SUCCESS
        payload = dispatch(tool, args)
        tool.emit({"ok": True, "command": args.command, "result": payload}, text=human_summary(payload))
        return EXIT_SUCCESS
    except CliError as error:
        if tool.json_output:
            print(json.dumps({"ok": False, "command": args.command, "error": str(error), "exit_code": error.code}, sort_keys=True))
        else:
            print(f"drt error: {error}", file=sys.stderr)
        return error.code


if __name__ == "__main__":
    raise SystemExit(main())
