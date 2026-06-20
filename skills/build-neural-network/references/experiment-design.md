# Experiment Design Notes

## Experiment Record

Track these fields for every experiment:

- Goal
- Dataset or synthetic data source
- Input and output shapes
- Model architecture
- Loss and optimizer
- Batch size and number of steps
- Seed
- Metrics
- Hardware
- Result summary
- Next decision

## Baseline Rules

- Make the smallest model that can prove the data path and loss are valid.
- Overfit a tiny batch before tuning architecture.
- Record expected tensor shapes at the model boundary.
- Save enough metadata to reproduce a run.

## Distributed-Readiness Checklist

- Identify whether the workload needs training, inference, or both.
- State the likely scaling mode: data parallel, model parallel, pipeline parallel, or batched inference.
- Define what crosses the runtime boundary: batches, activations, gradients, weights, requests, or checkpoints.
- Define the failure behavior for interrupted tasks.
- Define which metrics the runtime must report back to the experiment layer.
