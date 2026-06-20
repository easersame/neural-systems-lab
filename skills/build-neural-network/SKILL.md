---
name: build-neural-network
description: Design, implement, train, evaluate, and prepare neural networks for distributed execution. Use when Codex is asked to choose model architecture, create training loops, plan datasets, define experiments, add evaluation metrics, improve numerical stability, prepare model code for C++/Julia distributed runtime integration, or organize neural-network research into reproducible milestones.
---

# Build Neural Network

## Overview

Use this skill to turn a neural-network idea into a reproducible experiment and then into a model that can be connected to the distributed runtime. Start with a small baseline, prove learning behavior, then scale only after metrics and tests are trustworthy.

## Model Workflow

1. Define the problem: input shape, output shape, objective, data source, target metric, and expected inference/training scale.
2. Establish a baseline that can run quickly on a small sample.
3. Add correctness checks: shape assertions, deterministic seed, tiny-batch overfit test, loss trend, and metric sanity checks.
4. Record the experiment before changing architecture, optimizer, data pipeline, or distributed strategy.
5. Separate model definition, training loop, evaluation, checkpointing, and configuration.
6. Prepare for distribution by identifying partitionable work: data parallelism, model parallelism, pipeline parallelism, or inference batching.
7. Connect to the runtime only after single-node behavior is understood.

## Engineering Preferences

- Prefer Julia for fast research iteration and experiment control.
- Treat `https://github.com/JuliaLang/julia` as the source of truth for Julia language, runtime, standard-library, package, and test-runner behavior.
- Keep configuration explicit and versioned.
- Treat data loading, preprocessing, and evaluation as first-class code, not notebook-only logic.
- Never scale an experiment whose small version cannot be reproduced.
- Track numerical issues early: NaN/Inf checks, gradient norms, initialization assumptions, and dtype choices.
- Keep runtime integration behind a narrow interface so the model code can run locally or under the distributed system.

## References

- Read `references/experiment-design.md` when creating or modifying experiment plans, model milestones, metrics, or training records.
- Read `../../references/julia-source-of-truth.md` before changing Julia code, Julia test behavior, Julia version assumptions, or Julia setup scripts.

## Expected Outputs

- Problem definition and experiment plan.
- Model baseline implementation tasks.
- Training and evaluation checklist.
- Distributed-readiness notes.
- Risks and open questions that block the next experiment.
