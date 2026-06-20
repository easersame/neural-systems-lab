# Runtime Architecture Notes

## Core Components

- Coordinator: owns the work queue, worker registry, scheduling policy, and global metrics.
- Worker: advertises capacity, receives tasks, executes work, and returns results.
- Scheduler: chooses where tasks run based on capacity, data location, priority, and failure history.
- Transport: moves control messages and, later, tensor payloads or tensor references.
- Tensor store: owns large data placement, lifetime, and references.
- Julia bridge: lets experiments request runtime work without depending on C++ internals.

## Milestone Path

1. M0 local simulator: coordinator and workers are in one process.
2. M1 local multi-process: coordinator and workers communicate on one machine.
3. M2 cluster prototype: worker discovery, heartbeats, retries, and remote metrics.
4. M3 accelerator aware: GPU/accelerator capacity, placement, and data movement.
5. M4 neural-network integration: training or inference workload uses the runtime contract.

## Contracts To Define Early

- Worker identity: id, host, device type, capacity, health, last heartbeat.
- Task message: id, operation, inputs, resources, timeout, retry policy.
- Tensor reference: id, shape, dtype, location, owner, lifetime.
- Result message: task id, status, outputs, metrics, error.
- Metric event: timestamp, source, name, value, tags.

## First Design Bias

Prefer a local simulator first. It makes scheduling, contracts, and observability testable before networking and hardware variability enter the system.
