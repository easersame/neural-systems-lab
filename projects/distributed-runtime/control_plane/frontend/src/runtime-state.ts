import type { JobEvent } from "./types";

export type LiveState = {
  workerIds: string[];
  tasks: Array<{ id: string; workerId: string; status: string }>;
  containerSnapshot: unknown;
};

export function deriveLiveState(events: JobEvent[]): LiveState {
  const workers = new Set<string>();
  const tasks = new Map<string, { id: string; workerId: string; status: string }>();
  let containerSnapshot: unknown = null;
  for (const event of events) {
    if (event.kind === "docker.containers") containerSnapshot = event.payload.containers ?? null;
    if (event.kind !== "runtime.event") continue;
    const kind = String(event.payload.kind || "");
    const workerId = String(event.payload.worker_id || "");
    const taskId = String(event.payload.task_id || "");
    if (kind === "worker.registered" && workerId) workers.add(workerId);
    if (kind.startsWith("task.") && taskId) tasks.set(taskId, { id: taskId, workerId, status: kind.replace("task.", "") });
  }
  return { workerIds: [...workers], tasks: [...tasks.values()], containerSnapshot };
}
