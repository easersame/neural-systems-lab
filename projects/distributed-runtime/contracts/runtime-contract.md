# Row-Sharded Matrix Multiply Contract

## Scope

Version 1 executes one `matrix_multiply_rows` workload. The coordinator owns full matrices `A` and `B`, assigns each worker one contiguous row range of `A`, sends `B` with every task, and reassembles result rows into `C`.

The workload uses `Float64` matrices in row-major storage. `A` has shape `M x K`, `B` has shape `K x N`, and every worker returns an `R x N` slice of `C`, where `R` is its assigned row count.

## TCP Framing

Every message has a 12-byte little-endian header:

| Field | Type |
| --- | --- |
| Magic | `u32`, value `DRTM` |
| Version | `u16`, value `1` |
| Message type | `u16` |
| Payload length | `u32` |

Payload fields are little-endian. Strings use `u64` byte length plus UTF-8 bytes. Matrices use `u64 rows`, `u64 cols`, then `rows * cols` IEEE-754 `Float64` values.

## Message Types

| Type | Payload |
| --- | --- |
| `RegisterWorker` | worker id |
| `RowTask` | task id, row start, `A` row slice, broadcast `B` |
| `TaskResult` | task id, worker id, row start, `C` row slice, compute nanoseconds |
| `Finish` | empty acknowledgement |
| `Error` | human-readable failure message |

The coordinator requires the scenario worker count to register, sends one task to each worker, and waits for one result from each. There are no retries, task reassignment, heartbeats, or dynamic scheduling in version 1. A connection or task timeout fails the run.

## Scenarios And Metrics

Scenarios are YAML documents with schema version, seed, worker count, timeout, workload dimensions/source, and `netem` profile. The synthetic generator uses SplitMix64 so identical scenario files reproduce input matrices, row assignments, and checksums.

Reports include task latency, p95 latency, FLOP throughput, worker utilization, queue depth, transfer bytes, configured network profile, output checksum, and maximum numerical error. `heat` is a load score, not a temperature: `100 * (0.50 * CPU + 0.30 * queue + 0.20 * network)` after clamping each pressure to `[0, 1]`.

## Runtime Event Log

Local and coordinator runs can receive `--event-log PATH`. The runtime appends one UTF-8 JSON document per line and never changes the final JSON report schema. Every record includes `schema_version: 1`, a monotonically increasing `sequence`, and a `kind`.

| Event | Meaning |
| --- | --- |
| `run.started` | Workload and execution mode are ready. |
| `worker.registered` | The coordinator accepted a unique worker id. |
| `task.dispatched` | A static row chunk was sent to a worker. |
| `task.completed` | A worker returned a row chunk. |
| `run.completed` | Reassembly and correctness verification completed. |

Events include worker id, task id, row offset, row count, and a small status message where relevant. They never contain matrix values. Docker coordinator event files are mounted with reports so the control plane can display real task and worker state while the Compose project is active.
