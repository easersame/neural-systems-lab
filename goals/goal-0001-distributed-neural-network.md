# Goal 0001: Distributed Neural-Network System

## Objective

Build a distributed system that can run large neural-network workloads, and build the neural-network project that will use it.

## Success States

- A C++ runtime prototype can start a coordinator and workers, dispatch work, collect results, and report metrics.
- A Julia project can define a baseline neural network, run a reproducible experiment, and export clear runtime requirements.
- The runtime and model projects agree on data, task, tensor, metric, and checkpoint contracts.
- Every milestone has tests, a benchmark or smoke check, and a written decision record.

## Current Milestone

Row-sharded matrix multiply is the first end-to-end runtime slice:

1. Local C++ execution statically partitions rows, broadcasts `B`, reassembles `C`, and reports metrics.
2. Docker Compose runs the same image as coordinator and workers over framed TCP.
3. Julia generates the checked-in Iris correctness fixture.
4. YAML scenarios provide deterministic synthetic smoke, scale, and impaired-network runs.

## Open Questions

- What hardware is the first target: laptop CPU, local GPU, multi-GPU machine, or cluster?
- Is the first neural network for language, vision, tabular data, time series, or another domain?
- Should the first distributed mode be data parallelism, model parallelism, pipeline parallelism, or distributed inference?
- Which existing libraries are allowed for transport, serialization, tensor operations, and training?

## Current Status

Row-sharded baseline implemented and locally verified. The baseline Docker run succeeds; impaired-network acceptance requires a Linux Docker engine with `sch_netem` enabled.
