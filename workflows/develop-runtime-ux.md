# Workflow: Develop Runtime UX

Use this workflow when improving how people discover, operate, and inspect the distributed runtime.

## Agent Order

1. Orchestrator frames the UX milestone and chooses the active agents.
2. System Architect keeps the CLI, dashboard, and report contract aligned.
3. C++ Runtime Engineer updates the runtime surface only when the report contract needs it.
4. Python Tooling Engineer owns `drt`, the control API, job queue, and workspace automation.
5. Frontend Engineer owns the operations workspace, scenario editor, and responsive state.
6. Verification Engineer defines API, event-stream, browser, and deployment smoke tests.

## Milestone Loop

1. Keep `drt` as the fixed execution contract and expose only typed action IDs through the web API.
2. Serialize mutating jobs and tie every Docker Compose project to one durable job record.
3. Stream runtime events alongside final reports; do not synthesize performance claims from UI state.
4. Validate and version user scenarios before they can be launched.
5. Verify local, Docker, API, authentication, and responsive-browser paths before recording the result.

## Default First Slice

- CLI: `setup`, `doctor`, `run`, `test`, `report`, `simulate`, and `dashboard` remain supported.
- Control plane: owner-only API, one-job queue, audit log, cancellation, live events, and ephemeral Docker clusters.
- Dashboard: operations, reports, scenario editor, verification controls, and a workspace map.
- Verification: CTest event ordering, backend action/CSRF/storage tests, frontend build, browser smoke tests, and deployment diagnostics.
