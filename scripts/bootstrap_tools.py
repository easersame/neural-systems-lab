#!/usr/bin/env python3
"""Managed Windows/Linux tool bootstrap used by drt and setup-tools.ps1."""

from __future__ import annotations

import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path


JULIA_VERSION = "1.12.6"
JULIA_MINOR = "1.12"
MIN_PYTHON_VERSION = (3, 11)
MIN_NODE_VERSION = (22, 12, 0)


@dataclass(frozen=True)
class JuliaDownload:
    archive: str
    url: str
    archive_kind: str
    sha256: str


JULIA_DOWNLOADS = {
    ("windows", "x64"): JuliaDownload(
        archive=f"julia-{JULIA_VERSION}-win64.zip",
        url=f"https://julialang-s3.julialang.org/bin/winnt/x64/{JULIA_MINOR}/julia-{JULIA_VERSION}-win64.zip",
        archive_kind="zip",
        sha256="a63d991976e6893f508c512e3dc7bca1836c1a1f6ad1f3e4aedec159b6733e89",
    ),
    ("linux", "x64"): JuliaDownload(
        archive=f"julia-{JULIA_VERSION}-linux-x86_64.tar.gz",
        url=f"https://julialang-s3.julialang.org/bin/linux/x64/{JULIA_MINOR}/julia-{JULIA_VERSION}-linux-x86_64.tar.gz",
        archive_kind="tar",
        sha256="bbabf3bef19421a9dbd24a767d807606ab85e444323b5a1c73ffe293fa3d079a",
    ),
}


class BootstrapError(RuntimeError):
    pass


def version_text(version: tuple[int, ...]) -> str:
    return ".".join(str(part) for part in version)


def require_supported_python() -> None:
    if sys.version_info < MIN_PYTHON_VERSION:
        raise BootstrapError(
            f"Python {version_text(MIN_PYTHON_VERSION)}+ is required; found {version_text(sys.version_info[:3])}"
        )


def parse_node_version(value: str) -> tuple[int, int, int] | None:
    text = value.strip().lstrip("v")
    parts = text.split(".")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        return None
    return tuple(int(part) for part in parts)  # type: ignore[return-value]


def node_toolchain() -> tuple[str | None, str | None, tuple[int, int, int] | None, str]:
    node = shutil.which("node")
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm") or shutil.which("npm")
    if not node:
        return None, npm, None, "Node.js 22.12+ is required for the dashboard"
    if not npm:
        return node, None, None, "npm is required for the dashboard"
    try:
        result = subprocess.run([node, "--version"], text=True, capture_output=True, timeout=10)
    except OSError as error:
        return node, npm, None, f"unable to inspect Node.js: {error}"
    version = parse_node_version(result.stdout) if result.returncode == 0 else None
    if not version:
        return node, npm, None, "unable to determine the Node.js version"
    if version < MIN_NODE_VERSION:
        return node, npm, version, f"Node.js {version_text(MIN_NODE_VERSION)}+ is required; found {version_text(version)}"
    return node, npm, version, "ready"


def require_node_toolchain() -> tuple[str, str, tuple[int, int, int]]:
    node, npm, version, detail = node_toolchain()
    if not node or not npm or not version or version < MIN_NODE_VERSION:
        raise BootstrapError(detail)
    return node, npm, version


def venv_python(root: Path) -> Path:
    return root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python3")


def zig_executable(root: Path) -> Path:
    package_root = root / ".venv" / ("Lib/site-packages" if os.name == "nt" else "lib")
    candidates = list(package_root.glob("**/ziglang/zig.exe")) + list(package_root.glob("**/ziglang/zig"))
    if not candidates:
        raise BootstrapError("ziglang installed but its executable was not found")
    return candidates[0]


def run(command: list[str], *, cwd: Path | None = None, env: dict[str, str] | None = None) -> None:
    result = subprocess.run(command, cwd=cwd, env=env, text=True)
    if result.returncode != 0:
        raise BootstrapError("command failed: " + " ".join(command))


def safe_extract_zip(archive: Path, destination: Path) -> None:
    with zipfile.ZipFile(archive) as source:
        for item in source.infolist():
            target = (destination / item.filename).resolve()
            if not str(target).startswith(str(destination.resolve()) + os.sep):
                raise BootstrapError("unsafe path in archive: " + item.filename)
        source.extractall(destination)


def safe_extract_tar(archive: Path, destination: Path) -> None:
    with tarfile.open(archive, "r:gz") as source:
        for item in source.getmembers():
            target = (destination / item.name).resolve()
            if not str(target).startswith(str(destination.resolve()) + os.sep):
                raise BootstrapError("unsafe path in archive: " + item.name)
        source.extractall(destination)


def julia_download() -> JuliaDownload:
    system = platform.system().lower()
    machine = platform.machine().lower()
    architecture = "x64" if machine in {"amd64", "x86_64"} else machine
    artifact = JULIA_DOWNLOADS.get((system, architecture))
    if artifact:
        return artifact
    if system == "darwin":
        raise BootstrapError("macOS is not supported in v0.1; use Windows x64 or Ubuntu 24.04 x64")
    raise BootstrapError(
        f"managed setup is supported only on Windows x64 and Ubuntu 24.04 x64; found {platform.system()} {platform.machine()}"
    )


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_verified(url: str, destination: Path, expected_sha256: str) -> None:
    temporary = destination.with_suffix(destination.suffix + ".part")
    temporary.unlink(missing_ok=True)
    try:
        with urllib.request.urlopen(url, timeout=60) as response, temporary.open("wb") as target:  # nosec B310: fixed official Julia URL
            shutil.copyfileobj(response, target)
        actual_sha256 = sha256_file(temporary)
        if actual_sha256 != expected_sha256:
            raise BootstrapError(
                f"checksum mismatch for {destination.name}: expected {expected_sha256}, got {actual_sha256}"
            )
        temporary.replace(destination)
    except OSError as error:
        raise BootstrapError(f"failed to download {destination.name}: {error}") from error
    finally:
        temporary.unlink(missing_ok=True)


def write_zig_wrappers(root: Path, executable: Path) -> dict[str, str]:
    tools = root / ".tools"
    cache = tools / "zig-cache"
    cache.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        cxx = tools / "zig-cxx.cmd"
        ar = tools / "zig-ar.cmd"
        cxx.write_text(f'@echo off\nset "ZIG_GLOBAL_CACHE_DIR={cache}"\n"{executable}" c++ %*\n', encoding="ascii")
        ar.write_text(f'@echo off\nset "ZIG_GLOBAL_CACHE_DIR={cache}"\n"{executable}" ar %*\n', encoding="ascii")
    else:
        cxx = tools / "zig-cxx"
        ar = tools / "zig-ar"
        cxx.write_text(f'#!/usr/bin/env sh\nexport ZIG_GLOBAL_CACHE_DIR="{cache}"\nexec "{executable}" c++ "$@"\n', encoding="utf-8")
        ar.write_text(f'#!/usr/bin/env sh\nexport ZIG_GLOBAL_CACHE_DIR="{cache}"\nexec "{executable}" ar "$@"\n', encoding="utf-8")
        cxx.chmod(0o755)
        ar.chmod(0o755)
    return {"cxx": str(cxx), "ar": str(ar)}


def ensure_tools(
    root: Path,
    *,
    skip_julia: bool = False,
    skip_python_tools: bool = False,
    skip_dashboard: bool = False,
) -> dict[str, str]:
    require_supported_python()
    root = root.resolve()
    tools = root / ".tools"
    downloads = tools / "downloads"
    tools.mkdir(exist_ok=True)
    downloads.mkdir(exist_ok=True)
    result: dict[str, str] = {"root": str(root)}

    if not skip_python_tools:
        python = venv_python(root)
        if not python.exists():
            run([sys.executable, "-m", "venv", str(root / ".venv")])
        bootstrap_requirements = root / "requirements" / "bootstrap.txt"
        if not bootstrap_requirements.is_file():
            raise BootstrapError(f"missing managed-tool lock file: {bootstrap_requirements}")
        run([str(python), "-m", "pip", "install", "--require-hashes", "-r", str(bootstrap_requirements)])
        control_requirements = root / "projects" / "distributed-runtime" / "control_plane" / "requirements.txt"
        if control_requirements.is_file():
            run([str(python), "-m", "pip", "install", "--require-hashes", "-r", str(control_requirements)])
        result["python"] = str(python)
        result.update({f"zig_{key}": value for key, value in write_zig_wrappers(root, zig_executable(root)).items()})

    if not skip_julia:
        download = julia_download()
        julia_dir = tools / f"julia-{JULIA_VERSION}"
        executable = julia_dir / "bin" / ("julia.exe" if os.name == "nt" else "julia")
        if not executable.exists():
            archive = downloads / download.archive
            if archive.exists() and sha256_file(archive) != download.sha256:
                print(f"[setup] Removing cached Julia archive with an invalid checksum: {archive.name}")
                archive.unlink()
            if not archive.exists():
                print(f"[setup] Downloading Julia {JULIA_VERSION}")
                download_verified(download.url, archive, download.sha256)
            print(f"[setup] Extracting Julia {JULIA_VERSION}")
            if download.archive_kind == "zip":
                safe_extract_zip(archive, tools)
            else:
                safe_extract_tar(archive, tools)
        if not executable.exists():
            raise BootstrapError(f"Julia extraction finished, but executable was not found at {executable}")
        result["julia"] = str(executable)
    if not skip_dashboard:
        _, npm, node_version = require_node_toolchain()
        frontend = root / "projects" / "distributed-runtime" / "control_plane" / "frontend"
        if not (frontend / "package-lock.json").is_file():
            raise BootstrapError(f"dashboard lock file is missing: {frontend / 'package-lock.json'}")
        npm_cache = tools / "npm-cache"
        npm_cache.mkdir(parents=True, exist_ok=True)
        npm_environment = dict(os.environ)
        npm_environment["npm_config_cache"] = str(npm_cache)
        run([npm, "ci", "--cache", str(npm_cache)], cwd=frontend, env=npm_environment)
        run([npm, "run", "build"], cwd=frontend, env=npm_environment)
        result["node"] = version_text(node_version)
        result["dashboard"] = str(frontend / "dist" / "index.html")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Install workspace-local drt tools")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--skip-julia", action="store_true")
    parser.add_argument("--skip-python-tools", action="store_true")
    parser.add_argument("--skip-dashboard", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = ensure_tools(
            args.root,
            skip_julia=args.skip_julia,
            skip_python_tools=args.skip_python_tools,
            skip_dashboard=args.skip_dashboard,
        )
    except BootstrapError as error:
        print(f"setup error: {error}", file=sys.stderr)
        return 1
    print("Workspace tools are ready.")
    for name, value in result.items():
        if name != "root":
            print(f"  {name}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
