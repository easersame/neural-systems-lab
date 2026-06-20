export type Session = {
  authenticated: boolean;
  actor: string | null;
  csrf: string | null;
  development_login: boolean;
};

export type Action = {
  id: string;
  label: string;
  description: string;
  destructive: boolean;
  needs_scenario: boolean;
};

export type JobEvent = {
  id: number;
  created_at: string;
  kind: string;
  payload: Record<string, unknown>;
};

export type Job = {
  id: string;
  action: string;
  parameters: Record<string, unknown>;
  requested_by: string;
  status: string;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  exit_code: number | null;
  report_path: string | null;
  event_path: string | null;
  project_name: string | null;
  error: string | null;
  events?: JobEvent[];
};

export type Scenario = {
  id: string;
  name: string;
  path: string;
  builtin: boolean;
  workload: Record<string, unknown>;
  network: Record<string, unknown>;
  workers: number;
  timeout_ms: number;
};

export type Report = {
  name: string;
  scenario: string;
  mode: string;
  success: boolean;
  p95_ms: number;
  throughput_flops_per_second: number;
  heat_score: number;
  path: string;
};

export type Workspace = {
  workspace: { name?: string; mission?: string };
  goals: Array<Record<string, unknown>>;
  agents: Array<{ id: string; path: string; exists: boolean }>;
  skills: Array<{ name: string; path: string; exists: boolean }>;
  julia_source: { repository?: string; url?: string; default_branch?: string };
};
