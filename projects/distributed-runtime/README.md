# Distributed Runtime (drt)

This module provides the first distributed-systems slice of Neural Systems Co-Design Lab: deterministic row-sharded matrix multiplication with broadcast `B`, static scheduling, local execution, Docker coordinator/worker simulation, JSON reports, and a local operational control plane.

Start from the repository root and use the `drt` CLI:

```text
drt setup
drt doctor
drt run iris
drt test
drt dashboard --open
```

Use `drt.cmd` on Windows and `sh ./drt` on Ubuntu. `drt setup` requires Python 3.11+ and Node.js 22.12+, installs the managed runtime toolchain, and builds the dashboard browser client. Use `drt setup --skip-dashboard` when only the C++ and Julia runtime workflow is needed.

## Supported Workflows

- `drt run iris`: Julia-backed 30x4 Iris correctness fixture.
- `drt run smoke`: deterministic 96x96 local synthetic scenario.
- `drt run scale`: deterministic 512x512 local synthetic scenario.
- `drt test`: Julia fixture freshness, Python tests, CTest, local scenarios, and deterministic replay.
- `drt simulate baseline`: optional Linux Docker baseline.
- `drt simulate impaired`: optional Docker simulation that requires `sch_netem`.
- `drt dashboard --open`: local loopback-only web control plane for approved runtime actions, live jobs, reports, and scenarios.

Every normal run writes a JSON report in `.tools/runtime-reports`. Local and Docker runs can also write versioned NDJSON task lifecycle events through `--event-log PATH`.

## Limits

Windows x64 and Ubuntu 24.04 x64 are the tested v0.1 environments. macOS is unsupported, and Linux ARM64 is best effort. Docker simulation needs Linux containers; network impairment is unavailable without `sch_netem`.

The dashboard development server is not an Internet-facing service. Use the [Linux deployment guide](deploy/README.md) only when its production prerequisites are satisfied.

See the root [README](../../README.md) for complete clone, setup, contribution, and security guidance.
