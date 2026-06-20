import { FormEvent, useEffect, useMemo, useState } from "react";
import { api } from "./api";
import { deriveLiveState } from "./runtime-state";
import type { Action, Job, JobEvent, Report, Scenario, Session, Workspace } from "./types";

type View = "operations" | "runs" | "scenarios" | "verification" | "workspace";

const views: Array<[View, string]> = [
  ["operations", "Operations"],
  ["runs", "Runs"],
  ["scenarios", "Scenario editor"],
  ["verification", "Verification"],
  ["workspace", "Workspace"],
];

const initialScenario = {
  name: "custom-smoke",
  source: "synthetic",
  seed: 20260620,
  workers: 4,
  task_timeout_ms: 15000,
  rows: 96,
  inner: 96,
  cols: 96,
  delay_ms: 0,
  jitter_ms: 0,
  loss_percent: 0,
  rate_mbit: 0,
};

function statusTone(status: string): string {
  if (["succeeded", "pass", "success"].includes(status)) return "good";
  if (["failed", "cancelled", "cancelling"].includes(status)) return "bad";
  if (["running", "queued"].includes(status)) return "live";
  return "neutral";
}

function Status({ value }: { value: string }) {
  return <span className={`status ${statusTone(value)}`}>{value.replaceAll("-", " ")}</span>;
}

function valueOf(payload: Record<string, unknown>, key: string): string {
  const value = payload[key];
  return value === undefined || value === null ? "" : String(value);
}

function formatNumber(value: number): string {
  return new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 }).format(value || 0);
}

function formatTime(value: string | null): string {
  if (!value) return "-";
  return new Date(value).toLocaleString();
}

function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [actions, setActions] = useState<Action[]>([]);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [scenarios, setScenarios] = useState<Scenario[]>([]);
  const [reports, setReports] = useState<Report[]>([]);
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [activeView, setActiveView] = useState<View>(() => (new URLSearchParams(location.search).get("view") as View) || "operations");
  const [selectedJobId, setSelectedJobId] = useState<string | null>(() => new URLSearchParams(location.search).get("job"));
  const [selectedJob, setSelectedJob] = useState<Job | null>(null);
  const [selectedScenarioId, setSelectedScenarioId] = useState<string>("");
  const [selectedReport, setSelectedReport] = useState<Record<string, unknown> | null>(null);
  const [scenarioForm, setScenarioForm] = useState(initialScenario);
  const [scenarioYaml, setScenarioYaml] = useState<string>("");
  const [message, setMessage] = useState<string>("");
  const [pendingAction, setPendingAction] = useState<Action | null>(null);
  const [confirmation, setConfirmation] = useState("");

  const refresh = async () => {
    const currentSession = await api.session();
    setSession(currentSession);
    if (!currentSession.authenticated) return;
    const [nextActions, nextJobs, nextScenarios, nextReports, nextWorkspace] = await Promise.all([
      api.actions(), api.jobs(), api.scenarios(), api.reports(), api.workspace(),
    ]);
    setActions(nextActions);
    setJobs(nextJobs);
    setScenarios(nextScenarios);
    setReports(nextReports);
    setWorkspace(nextWorkspace);
    if (!selectedScenarioId && nextScenarios[0]) setSelectedScenarioId(nextScenarios[0].id);
  };

  useEffect(() => {
    refresh().catch((error: Error) => setMessage(error.message));
  }, []);

  useEffect(() => {
    if (!session?.authenticated) return;
    const protocol = location.protocol === "https:" ? "wss" : "ws";
    const socket = new WebSocket(`${protocol}://${location.host}/api/v1/events`);
    socket.onmessage = (event) => {
      const payload = JSON.parse(event.data) as { job_id: string };
      void api.jobs().then(setJobs).catch(() => undefined);
      if (payload.job_id === selectedJobId) void api.job(selectedJobId).then(setSelectedJob).catch(() => undefined);
    };
    socket.onerror = () => setMessage("Live updates disconnected. Refresh will restore the latest saved state.");
    return () => socket.close();
  }, [session?.authenticated, selectedJobId]);

  useEffect(() => {
    const query = new URLSearchParams(location.search);
    query.set("view", activeView);
    if (selectedJobId) query.set("job", selectedJobId); else query.delete("job");
    history.replaceState(null, "", `${location.pathname}?${query.toString()}`);
  }, [activeView, selectedJobId]);

  useEffect(() => {
    if (!selectedJobId || !session?.authenticated) return;
    api.job(selectedJobId).then(setSelectedJob).catch((error: Error) => setMessage(error.message));
  }, [selectedJobId, session?.authenticated]);

  const activeJob = jobs.find((job) => ["queued", "running", "cancelling"].includes(job.status)) || null;
  const actionGroups = useMemo(() => ({
    run: actions.filter((action) => action.id.startsWith("run-") || action.id.startsWith("simulate-")),
    verify: actions.filter((action) => action.id.includes("test") || action.id.includes("fixture") || action.id === "doctor"),
    maintain: actions.filter((action) => action.id === "setup" || action.id.startsWith("build") || action.id.startsWith("clean")),
  }), [actions]);

  const execute = async (action: Action, confirmed = false) => {
    const parameters: Record<string, unknown> = {};
    if (action.needs_scenario) parameters.scenario_id = selectedScenarioId;
    if (action.destructive) parameters.confirmation = confirmed ? action.id : "";
    try {
      const job = await api.createJob(action.id, parameters);
      setSelectedJobId(job.id);
      setActiveView("operations");
      setPendingAction(null);
      setConfirmation("");
      setMessage(`${action.label} queued.`);
      await refresh();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error));
    }
  };

  const requestAction = (action: Action) => {
    if (action.needs_scenario && !selectedScenarioId) {
      setMessage("Choose a saved scenario first.");
      return;
    }
    if (action.destructive) {
      setPendingAction(action);
      setConfirmation("");
      return;
    }
    void execute(action);
  };

  const saveScenario = async (event: FormEvent) => {
    event.preventDefault();
    try {
      const saved = await api.saveScenario(scenarioForm);
      setScenarioYaml(saved.yaml);
      setMessage(`Saved ${saved.path}. Choose it from the scenario list before running.`);
      await refresh();
      setSelectedScenarioId(saved.path);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error));
    }
  };

  const chooseJob = (jobId: string) => {
    setSelectedJobId(jobId);
    setActiveView("operations");
  };

  if (!session) return <main className="loading">Loading control plane...</main>;
  if (!session.authenticated) {
    return (
      <main className="sign-in">
        <section>
          <p className="eyebrow">Neural Systems Co-Design Lab</p>
          <h1>Control Plane</h1>
          <p>Authenticated access is required before you can inspect or operate this workspace.</p>
          <a className="primary-link" href="/api/v1/auth/login">{session.development_login ? "Enter local development mode" : "Continue with GitHub"}</a>
        </section>
      </main>
    );
  }

  return (
    <main className="app-shell">
      <header className="command-bar">
        <div><strong>{workspace?.workspace.name || "Neural Systems Co-Design Lab"}</strong><span>Distributed Runtime (drt)</span></div>
        <div className="command-status">
          {activeJob ? <><Status value={activeJob.status} /><span>{activeJob.action}</span></> : <span className="quiet">No active job</span>}
          <span className="quiet">Signed in as {session.actor}</span>
          <button onClick={() => void refresh()} className="icon-command" title="Refresh workspace state">Refresh</button>
          <button onClick={() => void api.logout().then(() => location.reload())} className="icon-command" title="Sign out">Sign out</button>
        </div>
      </header>

      <aside className="left-rail" aria-label="Workspace navigation">
        <nav>
          {views.map(([id, label]) => <button key={id} className={activeView === id ? "nav-item active" : "nav-item"} onClick={() => setActiveView(id)}>{label}</button>)}
        </nav>
        <section className="rail-section">
          <div className="section-label">Saved scenarios</div>
          <select value={selectedScenarioId} onChange={(event) => setSelectedScenarioId(event.target.value)}>
            <option value="">Choose a scenario</option>
            {scenarios.map((scenario) => <option key={scenario.id} value={scenario.id}>{scenario.name}{scenario.builtin ? "" : " (custom)"}</option>)}
          </select>
          <button className="secondary" onClick={() => setActiveView("scenarios")}>Edit scenario</button>
        </section>
        <section className="rail-section">
          <div className="section-label">Queued and recent jobs</div>
          <div className="job-list compact">
            {jobs.slice(0, 8).map((job) => <button key={job.id} className={selectedJobId === job.id ? "job-row selected" : "job-row"} onClick={() => chooseJob(job.id)}><span>{job.action}</span><Status value={job.status} /></button>)}
          </div>
        </section>
      </aside>

      <section className="main-surface">
        {message && <div className="message" role="status">{message}<button onClick={() => setMessage("")}>Dismiss</button></div>}
        {activeView === "operations" && <Operations
          activeJob={activeJob} selectedJob={selectedJob} actions={actionGroups.run} scenarios={scenarios}
          selectedScenarioId={selectedScenarioId} onAction={requestAction} onCancel={(id) => void api.cancelJob(id).then(() => refresh()).catch((error: Error) => setMessage(error.message))}
        />}
        {activeView === "runs" && <Runs reports={reports} selectedReport={selectedReport} onSelect={(name) => void api.report(name).then(setSelectedReport).catch((error: Error) => setMessage(error.message))} />}
        {activeView === "scenarios" && <ScenarioEditor form={scenarioForm} yaml={scenarioYaml} onChange={setScenarioForm} onSubmit={saveScenario} />}
        {activeView === "verification" && <Verification groups={actionGroups} onAction={requestAction} />}
        {activeView === "workspace" && <WorkspaceMap workspace={workspace} />}
      </section>

      <aside className="right-rail" aria-label="Run inspector">
        <Inspector job={selectedJob} onCancel={(id) => void api.cancelJob(id).then(() => refresh()).catch((error: Error) => setMessage(error.message))} />
      </aside>

      {pendingAction && <div className="modal-backdrop" role="presentation"><section className="confirmation" role="dialog" aria-modal="true" aria-labelledby="confirm-title">
        <h2 id="confirm-title">Confirm {pendingAction.label}</h2>
        <p>This operation changes generated workspace or Docker state. Type <code>{pendingAction.id}</code> to continue.</p>
        <input autoFocus value={confirmation} onChange={(event) => setConfirmation(event.target.value)} aria-label="Confirmation" />
        <div><button className="secondary" onClick={() => setPendingAction(null)}>Cancel</button><button disabled={confirmation !== pendingAction.id} onClick={() => void execute(pendingAction, true)}>Confirm</button></div>
      </section></div>}
    </main>
  );
}

function Operations({ activeJob, selectedJob, actions, scenarios, selectedScenarioId, onAction, onCancel }: {
  activeJob: Job | null; selectedJob: Job | null; actions: Action[]; scenarios: Scenario[]; selectedScenarioId: string;
  onAction: (action: Action) => void; onCancel: (id: string) => void;
}) {
  const selectedScenario = scenarios.find((scenario) => scenario.id === selectedScenarioId);
  return <>
    <section className="surface-heading"><div><p className="eyebrow">Live operations</p><h1>{activeJob ? activeJob.action : "Ready to run"}</h1><p>{activeJob ? "Run state updates stream from the job service, Docker, and the runtime event log." : "Choose a validated local or Docker workload."}</p></div>{activeJob && <button className="danger" onClick={() => onCancel(activeJob.id)}>Stop active job</button>}</section>
    <section className="operation-grid">
      <section className="work-panel command-panel"><div className="panel-heading"><h2>Launch</h2><span>{selectedScenario?.name || "No custom scenario selected"}</span></div><div className="action-grid">{actions.map((action) => <button key={action.id} onClick={() => onAction(action)} disabled={Boolean(activeJob)}><strong>{action.label}</strong><small>{action.description}</small></button>)}</div></section>
      <LiveRun job={selectedJob} />
    </section>
  </>;
}

function LiveRun({ job }: { job: Job | null }) {
  const events = job?.events || [];
  const live = deriveLiveState(events);
  return <section className="work-panel live-panel"><div className="panel-heading"><h2>Live run</h2>{job ? <Status value={job.status} /> : <span className="quiet">Waiting</span>}</div>{job ? <>
    <dl className="run-facts"><div><dt>Action</dt><dd>{job.action}</dd></div><div><dt>Started</dt><dd>{formatTime(job.started_at)}</dd></div><div><dt>Tasks</dt><dd>{live.tasks.filter((task) => task.status === "completed").length} complete</dd></div><div><dt>Workers</dt><dd>{live.workerIds.length} registered</dd></div></dl>
    <div className="split-detail"><section><h3>Workers</h3><div className="simple-list">{live.workerIds.length ? live.workerIds.map((workerId) => <div key={workerId}><span>{workerId}</span><Status value="registered" /></div>) : <p className="quiet">Worker registrations will appear here.</p>}</div></section><section><h3>Tasks</h3><div className="simple-list">{live.tasks.length ? live.tasks.map((task) => <div key={task.id}><span>{task.id}</span><Status value={task.status} /></div>) : <p className="quiet">Task lifecycle events will appear here.</p>}</div></section></div>
    <section className="container-band"><h3>Containers</h3><pre>{live.containerSnapshot ? JSON.stringify(live.containerSnapshot, null, 2) : "Container state appears for Docker simulations."}</pre></section>
  </> : <p className="quiet pad">Select a recent job to inspect its live events and logs.</p>}</section>;
}

function Runs({ reports, selectedReport, onSelect }: { reports: Report[]; selectedReport: Record<string, unknown> | null; onSelect: (name: string) => void }) {
  return <section><div className="surface-heading"><div><p className="eyebrow">Run history</p><h1>Reports</h1><p>Final correctness and performance reports remain available after containers are removed.</p></div></div><div className="table-wrap"><table><thead><tr><th>Scenario</th><th>Mode</th><th>Result</th><th>p95</th><th>Throughput</th><th>Heat</th></tr></thead><tbody>{reports.map((report) => <tr key={report.name} onClick={() => onSelect(report.name)}><td>{report.scenario}</td><td>{report.mode}</td><td><Status value={report.success ? "succeeded" : "failed"} /></td><td>{formatNumber(report.p95_ms)} ms</td><td>{formatNumber(report.throughput_flops_per_second)}</td><td>{formatNumber(report.heat_score)}</td></tr>)}</tbody></table></div>{selectedReport && <section className="work-panel report-detail"><h2>Selected report</h2><pre>{JSON.stringify(selectedReport, null, 2)}</pre></section>}</section>;
}

function ScenarioEditor({ form, yaml, onChange, onSubmit }: { form: typeof initialScenario; yaml: string; onChange: (value: typeof initialScenario) => void; onSubmit: (event: FormEvent) => void }) {
  const set = (key: keyof typeof initialScenario, value: string) => onChange({ ...form, [key]: key === "name" || key === "source" ? value : Number(value) } as typeof initialScenario);
  return <section><div className="surface-heading"><div><p className="eyebrow">Validated configuration</p><h1>Scenario editor</h1><p>Saving creates a new immutable YAML version. Run it explicitly from Operations after reviewing the preview.</p></div></div><form className="scenario-form" onSubmit={onSubmit}><label>Name<input value={form.name} onChange={(event) => set("name", event.target.value)} /></label><label>Workload<select value={form.source} onChange={(event) => set("source", event.target.value)}><option value="synthetic">Synthetic matrix multiply</option><option value="iris_fixture">Iris fixture</option></select></label><label>Seed<input type="number" value={form.seed} onChange={(event) => set("seed", event.target.value)} /></label><label>Workers<input type="number" min="1" max="8" value={form.workers} onChange={(event) => set("workers", event.target.value)} /></label><label>Timeout (ms)<input type="number" min="1000" max="600000" value={form.task_timeout_ms} onChange={(event) => set("task_timeout_ms", event.target.value)} /></label>{form.source === "synthetic" && <><label>Rows<input type="number" min="1" max="1024" value={form.rows} onChange={(event) => set("rows", event.target.value)} /></label><label>Inner dimension<input type="number" min="1" max="1024" value={form.inner} onChange={(event) => set("inner", event.target.value)} /></label><label>Output columns<input type="number" min="1" max="1024" value={form.cols} onChange={(event) => set("cols", event.target.value)} /></label></>}<label>Delay (ms)<input type="number" min="0" value={form.delay_ms} onChange={(event) => set("delay_ms", event.target.value)} /></label><label>Jitter (ms)<input type="number" min="0" value={form.jitter_ms} onChange={(event) => set("jitter_ms", event.target.value)} /></label><label>Loss (%)<input type="number" min="0" max="100" step="0.1" value={form.loss_percent} onChange={(event) => set("loss_percent", event.target.value)} /></label><label>Rate (Mbit/s)<input type="number" min="0" value={form.rate_mbit} onChange={(event) => set("rate_mbit", event.target.value)} /></label><div className="form-actions"><button type="submit">Save validated scenario</button></div></form>{yaml && <section className="work-panel"><h2>Saved YAML preview</h2><pre>{yaml}</pre></section>}</section>;
}

function Verification({ groups, onAction }: { groups: Record<string, Action[]>; onAction: (action: Action) => void }) {
  return <section><div className="surface-heading"><div><p className="eyebrow">Workspace verification</p><h1>Build and test</h1><p>Each button creates a serial, auditable job. Docker verification is intentionally separate from the quick local path.</p></div></div>{["verify", "maintain"].map((name) => <section key={name} className="work-panel action-section"><h2>{name === "verify" ? "Verification" : "Maintenance"}</h2><div className="action-grid">{groups[name].map((action) => <button key={action.id} onClick={() => onAction(action)}><strong>{action.label}</strong><small>{action.description}</small></button>)}</div></section>)}</section>;
}

function WorkspaceMap({ workspace }: { workspace: Workspace | null }) {
  if (!workspace) return <section className="loading">Loading workspace map...</section>;
  return <section><div className="surface-heading"><div><p className="eyebrow">Read-only project map</p><h1>{workspace.workspace.name}</h1><p>{workspace.workspace.mission}</p></div></div><div className="workspace-grid"><section className="work-panel"><h2>Goals</h2>{workspace.goals.map((goal) => <div className="map-row" key={String(goal.id)}><strong>{String(goal.title)}</strong><span>{String(goal.status)}</span></div>)}</section><section className="work-panel"><h2>Agents</h2>{workspace.agents.map((agent) => <div className="map-row" key={agent.id}><strong>{agent.id}</strong><span>{agent.exists ? "available" : "missing"}</span></div>)}</section><section className="work-panel"><h2>Skills</h2>{workspace.skills.map((skill) => <div className="map-row" key={skill.path}><strong>{skill.name}</strong><span>{skill.exists ? "available" : "missing"}</span></div>)}</section><section className="work-panel"><h2>Julia reference</h2><div className="map-row"><strong>{workspace.julia_source.repository}</strong><span>{workspace.julia_source.default_branch}</span></div></section></div></section>;
}

function Inspector({ job, onCancel }: { job: Job | null; onCancel: (id: string) => void }) {
  const logs = (job?.events || []).filter((event) => event.kind === "job.log");
  return <>{job ? <><section className="inspector-heading"><p className="eyebrow">Run inspector</p><h2>{job.action}</h2><Status value={job.status} />{["queued", "running", "cancelling"].includes(job.status) && <button className="danger" onClick={() => onCancel(job.id)}>Stop</button>}</section><section className="inspector-section"><dl><div><dt>Job ID</dt><dd>{job.id}</dd></div><div><dt>Requested</dt><dd>{formatTime(job.created_at)}</dd></div><div><dt>Completed</dt><dd>{formatTime(job.completed_at)}</dd></div><div><dt>Exit code</dt><dd>{job.exit_code ?? "-"}</dd></div></dl></section><section className="inspector-section log-view"><h3>Command log</h3><pre>{logs.length ? logs.map((event: JobEvent) => valueOf(event.payload, "line")).join("\n") : "Log lines will appear while the job runs."}</pre></section>{job.error && <section className="inspector-section error"><h3>Error</h3><p>{job.error}</p></section>}</> : <section className="inspector-heading"><p className="eyebrow">Run inspector</p><h2>No job selected</h2><p className="quiet">Choose a job from the left rail.</p></section>}</>;
}

export default App;
