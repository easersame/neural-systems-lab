import { describe, expect, it } from "vitest";
import { deriveLiveState } from "./runtime-state";

describe("deriveLiveState", () => {
  it("keeps the latest task status and latest container snapshot", () => {
    const state = deriveLiveState([
      { id: 1, created_at: "now", kind: "runtime.event", payload: { kind: "worker.registered", worker_id: "worker-a" } },
      { id: 2, created_at: "now", kind: "runtime.event", payload: { kind: "task.dispatched", worker_id: "worker-a", task_id: "task-1" } },
      { id: 3, created_at: "now", kind: "runtime.event", payload: { kind: "task.completed", worker_id: "worker-a", task_id: "task-1" } },
      { id: 4, created_at: "now", kind: "docker.containers", payload: { containers: [{ name: "worker-a", state: "running" }] } },
    ]);
    expect(state.workerIds).toEqual(["worker-a"]);
    expect(state.tasks).toEqual([{ id: "task-1", workerId: "worker-a", status: "completed" }]);
    expect(state.containerSnapshot).toEqual([{ name: "worker-a", state: "running" }]);
  });
});
