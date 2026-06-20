# Neural Systems Co-Design Lab

This repository is the public workspace for Neural Systems Co-Design Lab. The first implemented module is Distributed Runtime (drt), a C++20 and Julia research runtime for deterministic row-sharded matrix multiplication with a local correctness mode, Docker simulation mode, Julia reference fixture, and an owner-only local operations dashboard.

Licensed under [Apache-2.0](LICENSE).

## Supported Platforms

v0.1 is tested on these developer environments:

| Platform | Architecture | Status |
| --- | --- | --- |
| Windows 11 | x64 | Supported |
| Ubuntu 24.04 | x64 | Supported |
| macOS | Any | Unsupported in v0.1 |
| Other Linux distributions and ARM64 | Any | Best effort only |

Before cloning, install Git, Python 3.11 or newer, and Node.js 22.12 or newer. Internet access is required during setup to download pinned project tools and dependencies. Docker is optional for local correctness work.

## Quick Start

Clone the repository, replace `<repository-directory>` with the cloned folder name, and run the commands for your platform.

### Windows PowerShell

```powershell
git clone <repository-url>
Set-Location <repository-directory>
.\drt.cmd setup
.\drt.cmd doctor
.\drt.cmd test
.\drt.cmd dashboard --open
```

### Ubuntu Shell

```sh
git clone <repository-url>
cd <repository-directory>
sh ./drt setup
sh ./drt doctor
sh ./drt test
sh ./drt dashboard --open
```

`drt setup` creates `.venv`, installs hash-locked Python packages, installs managed CMake, Ninja, Zig, and Julia, then runs `npm ci` and builds the dashboard. The command does not modify system-wide tools.

For runtime-only work on a machine without Node.js, use `drt setup --skip-dashboard`. The dashboard will remain unavailable until a supported Node.js version is installed and a normal `drt setup` is run.

## Daily Commands

```text
drt doctor                 Inspect local prerequisites and Docker capability
drt build local            Configure and build the C++ runtime
drt run iris               Run the Julia-backed correctness scenario
drt run smoke              Run the 96x96 deterministic smoke scenario
drt test                   Run the local runtime verification suite
drt dashboard --open       Start the local operational control plane
drt simulate baseline      Run the optional Docker baseline simulation
drt simulate impaired      Run the Docker netem simulation
```

Use `drt.cmd` on Windows and `sh ./drt` on Ubuntu. The C++ `runtime` executable remains available for low-level protocol work; use `drt` for normal setup, testing, reports, and dashboard operation.

## Docker Simulation

Docker runs are optional. They require a running Linux-container Docker engine. The impaired simulation additionally requires the Linux `sch_netem` kernel module; `drt simulate impaired` fails rather than silently running without impairment when it is unavailable.

## Dashboard Security

`drt dashboard` is development-only and binds to loopback by default. Do not expose it directly to a LAN or the Internet. The production control-plane deployment requires a dedicated Linux host, Caddy HTTPS, GitHub OAuth, an identity allowlist, and secrets outside the repository. See [deployment guidance](projects/distributed-runtime/deploy/README.md).

## Project Structure

- `projects/distributed-runtime/` contains the Distributed Runtime (drt) C++ runtime, Docker simulation, CLI integration, and control plane.
- `projects/neural-network/` contains the Julia reference package and fixtures.
- `goals/`, `workflows/`, `agents/`, and `skills/` define the workspace development process.
- `references/julia-source-of-truth.md` records [JuliaLang/julia](https://github.com/JuliaLang/julia) as the Julia source of truth for the `NeuralWorkspace` package.

## Contributing And Security

Read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request. Report security issues through the process in [SECURITY.md](SECURITY.md), not through public issues.
