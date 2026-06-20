# Goal 0002: Operational Web Control Plane

## Objective

Make the distributed runtime and workspace operable from one owner-only web control plane while preserving `drt` as the execution contract.

## Success States

- An authenticated owner can launch approved setup, build, local-run, verification, fixture, and Docker simulation actions from the browser.
- A single job queue prevents conflicting workspace and Docker operations, records an audit trail, and supports cancellation with Compose teardown.
- Local and Docker runs emit versioned events for worker registration, task routing, completion, and final result without changing the final JSON report contract.
- The web UI displays live jobs, containers, workers, tasks, reports, visual scenarios, and a read-only workspace map.
- A dedicated Linux host can expose the service safely behind Caddy and GitHub OAuth.

## Current Milestone

Operational control-plane beta:

1. Keep `drt` as the only subprocess contract; the web service submits typed action IDs only.
2. Store jobs, events, audit records, and custom scenario metadata in SQLite with a 90-day configurable retention policy.
3. Use GitHub OAuth and a configured allowlist in production, with loopback-only local development mode.
4. Create ephemeral coordinator/worker Docker clusters with real-time status and automatic cleanup.

## Open Questions

- Add persistent worker pools only after the runtime scheduler and protocol support multiple tasks per worker.
- Add cloud VM provisioning only as a separate infrastructure goal.
- Add agent/workflow authoring only after a separate authorization and version-control design.

## Current Status

The control-plane implementation is in place locally. Deployment requires a Linux server, Docker Engine, Caddy, DNS, a GitHub OAuth application, and production secrets configured outside the repository.
