import type { Action, Job, Report, Scenario, Session, Workspace } from "./types";

let csrf: string | null = null;

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.body) headers.set("content-type", "application/json");
  if (options.method && options.method !== "GET" && csrf) headers.set("x-drt-csrf", csrf);
  const response = await fetch(path, { ...options, headers, credentials: "same-origin" });
  const body = response.headers.get("content-type")?.includes("application/json") ? await response.json() : null;
  if (!response.ok) throw new Error(body?.detail || body?.error || `Request failed (${response.status})`);
  return body as T;
}

export const api = {
  async session(): Promise<Session> {
    const value = await request<Session>("/api/v1/session");
    csrf = value.csrf;
    return value;
  },
  actions: () => request<Action[]>("/api/v1/actions"),
  jobs: () => request<Job[]>("/api/v1/jobs"),
  job: (id: string) => request<Job>(`/api/v1/jobs/${encodeURIComponent(id)}`),
  reports: () => request<Report[]>("/api/v1/reports"),
  report: (name: string) => request<Record<string, unknown>>(`/api/v1/reports/${encodeURIComponent(name)}`),
  scenarios: () => request<Scenario[]>("/api/v1/scenarios"),
  workspace: () => request<Workspace>("/api/v1/workspace"),
  createJob: (action: string, parameters: Record<string, unknown>) =>
    request<Job>("/api/v1/jobs", { method: "POST", body: JSON.stringify({ action, parameters }) }),
  cancelJob: (id: string) => request<Job>(`/api/v1/jobs/${encodeURIComponent(id)}/cancel`, { method: "POST", body: "{}" }),
  saveScenario: (payload: Record<string, unknown>) =>
    request<{ path: string; yaml: string }>("/api/v1/scenarios", { method: "POST", body: JSON.stringify(payload) }),
  logout: () => request<{ ok: boolean }>("/api/v1/auth/logout", { method: "POST", body: "{}" }),
};
