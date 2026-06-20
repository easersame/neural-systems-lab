# Workflow: Develop Distributed Neural-Network System

Use this workflow for the first mission: distributed C++/Julia runtime plus neural-network project.

## Agent Order

1. Orchestrator frames the milestone and chooses the active agents.
2. System Architect defines component boundaries and contracts.
3. C++ Runtime Engineer builds the runtime slice.
4. Julia ML Engineer builds the experiment slice.
5. Neural Network Researcher checks the model plan and scaling strategy.
6. Verification Engineer defines tests, smoke checks, and benchmark criteria.

## Milestone Loop

1. Pick one success state from the goal file.
2. Use `$build-distributed-runtime` for runtime architecture and implementation tasks.
3. Use `$build-neural-network` for model design, training, evaluation, and distributed-readiness tasks.
4. Implement the smallest code or documentation change that advances the success state.
5. Run available tests or structural checks.
6. Record what changed and the next blocking question.

## Default First Slice

- C++: coordinator, worker description, task message, result message, metrics placeholder.
- Julia: experiment interface, model baseline placeholder, configuration placeholder.
- Contract: task and tensor reference vocabulary shared by both sides.
- Verification: build smoke test for C++; Julia package load or structure check for Julia.
