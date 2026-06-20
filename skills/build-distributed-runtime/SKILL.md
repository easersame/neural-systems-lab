---
name: build-distributed-runtime
description: Design and implement distributed C++/Julia runtime infrastructure for large neural-network workloads. Use when Codex is asked to plan or build cluster scheduling, worker protocols, tensor or task distribution, C++ runtime components, Julia orchestration, interop, performance tests, failure handling, or architecture for running large neural networks across machines or devices.
---

# Build Distributed Runtime

## Overview

Use this skill to turn distributed neural-network infrastructure goals into scoped runtime milestones, architecture decisions, implementation tasks, and verification plans. Prefer a small vertical slice that can run locally before expanding to multi-process, multi-machine, or accelerator-aware execution.

## Runtime Workflow

1. Define the execution target: single process simulation, local multi-process, cluster, GPU nodes, or mixed CPU/GPU.
2. Set the boundary between C++ and Julia. Prefer C++ for low-level runtime, memory, transport, and scheduling primitives; prefer Julia for orchestration, experiments, analysis, and rapid model integration.
3. Write the minimal runtime contract before code: worker identity, task message, tensor reference, result message, metrics, and failure behavior.
4. Build one vertical slice: coordinator starts workers, dispatches a tiny task, collects a result, and emits timing/logging.
5. Add tests around contracts and scheduling behavior before adding performance complexity.
6. Benchmark only after the behavior is observable and repeatable.

## Engineering Preferences

- Use CMake and C++20 for C++ runtime code unless the project already chooses another standard.
- Keep concurrency ownership explicit. Prefer RAII, bounded queues, clear shutdown paths, and deterministic tests.
- Treat serialization and message schemas as contracts. Do not hide them inside ad hoc strings.
- Keep Julia packages reproducible with `Project.toml`; use Julia to drive experiments and inspect runtime behavior.
- Treat `https://github.com/JuliaLang/julia` as the source of truth for Julia runtime, package, test-runner, and interop behavior.
- Record every distributed assumption: ordering, retries, idempotency, worker failure, coordinator failure, and clock/timeout behavior.
- Add metrics from the first runnable slice: task latency, queue depth, worker utilization, bytes transferred, and failure count.

## References

- Read `references/runtime-architecture.md` when designing or changing the distributed runtime architecture, component boundaries, or milestone plan.
- Read `../../references/julia-source-of-truth.md` before changing Julia bridge behavior, Julia runtime assumptions, or Julia setup scripts.

## Expected Outputs

- Architecture note or milestone plan.
- Runtime contract definitions.
- C++/Julia implementation tasks.
- Verification and benchmark plan.
- Risks and open questions that block the next milestone.
