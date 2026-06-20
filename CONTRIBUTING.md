# Contributing

Contributions are welcome for the distributed runtime, Julia reference work, CLI, and control plane.

## Supported Development Environments

The tested environments for v0.1 are Windows x64 and Ubuntu 24.04 x64. Install Git, Python 3.11 or newer, and Node.js 22.12 or newer before cloning.

```text
drt setup
drt doctor
drt test
```

Use `drt.cmd` on Windows and `sh ./drt` on Ubuntu. `drt setup` creates the managed Python environment, installs the pinned C++ and Julia tools, and builds the dashboard. Use `--skip-dashboard` only for runtime-only work.

## Change Process

1. Keep changes focused on one behavior or concern.
2. Add or update tests for behavior changes.
3. Run `drt test`, Python backend tests, and frontend tests before opening a pull request.
4. Do not commit `.venv`, `.tools`, `node_modules`, generated reports, or dashboard build output.
5. Do not expose the development dashboard beyond loopback. Production deployment has separate Linux-host requirements.

Report bugs with reproduction steps, platform details, and the output of `drt doctor --json`.
