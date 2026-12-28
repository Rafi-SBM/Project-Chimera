import { useEffect, useState } from "react";
import { Check, Circle, Loader2, Square, Clock3 } from "lucide-react";
import {
  RESEARCH_STAGES,
  formatNumber,
  type Stats,
} from "../../types/research";
export function ResearchProgress({
  logs,
  running,
  startedAt,
  onStop,
  compact = false,
}: {
  logs: string[];
  running: boolean;
  startedAt: number | null;
  onStop?: () => void;
  compact?: boolean;
}) {
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    if (!running || !startedAt) return;
    const update = () =>
      setElapsed(Math.floor((Date.now() - startedAt) / 1000));
    update();
    const interval = setInterval(update, 1000);
    return () => clearInterval(interval);
  }, [running, startedAt]);
  const tasks = new Map<string, string>();
  let current = "";
  for (const log of logs) {
    const match = log.match(/\[(.*?)\] \[(.*?)\] (.*)/);
    if (match) {
      tasks.set(match[2], match[3]);
      current = match[2];
    }
  }
  return (
    <section
      className={`research-progress ${compact ? "compact" : ""}`}
      aria-label="Research workflow"
    >
      <div className="section-heading">
        <h2>{running ? "Research in progress" : "Research workflow"}</h2>
        {running && (
          <span className="elapsed">
            <Clock3 size={14} />
            {Math.floor(elapsed / 60)}:
            {(elapsed % 60).toString().padStart(2, "0")}
          </span>
        )}
      </div>
      {running && (
        <p className="muted">
          Retrieving studies, comparing findings, and checking the evidence. A
          full brief usually takes a few minutes.
        </p>
      )}
      <ol className="stage-list">
        {RESEARCH_STAGES.map((stage, index) => {
          const task = tasks.get(stage.name);
          const working =
            running && (stage.name === current || (!current && index === 0));
          return (
            <li
              className={
                working ? "stage-working" : task ? "stage-complete" : ""
              }
              key={stage.name}
            >
              <span className="stage-icon">
                {working ? (
                  <Loader2 size={17} className="animate-spin" />
                ) : task ? (
                  <Check size={16} />
                ) : (
                  <Circle size={8} />
                )}
              </span>
              <div>
                <div className="stage-title">
                  <h3>{stage.label}</h3>
                  <span>
                    {working ? "Working" : task ? "Visited" : "Waiting"}
                  </span>
                </div>
                <p>{task || stage.description}</p>
              </div>
            </li>
          );
        })}
      </ol>
      {onStop && running && (
        <button className="button button-secondary" onClick={onStop}>
          <Square size={13} />
          Stop research
        </button>
      )}
    </section>
  );
}
export function Activity({
  logs,
  running,
  startedAt,
  stats,
  onStop,
}: {
  logs: string[];
  running: boolean;
  startedAt: number | null;
  stats: Stats | null;
  onStop: () => void;
}) {
  return (
    <div className="page-content activity-page">
      <header className="page-heading">
        <div>
          <span className="eyebrow">Workspace activity</span>
          <h1>Research activity</h1>
          <p>
            Follow the eight research roles and inspect recorded operations.
          </p>
        </div>
        <span
          className={`status-tag ${running ? "status-active" : "status-neutral"}`}
        >
          {running ? "Research running" : "Ready for research"}
        </span>
      </header>
      <div className="coverage-strip service-strip">
        <div>
          <span>Analysis model</span>
          <strong>
            {!stats
              ? "—"
              : stats.llm?.generation_verified
                ? "Ready"
                : stats.llm?.last_generation_error
                  ? "Unavailable"
                  : "Not checked yet"}
          </strong>
          <span>{stats?.llm?.model || ""}</span>
        </div>
        <div>
          <span>Briefs since service start</span>
          <strong>{formatNumber(stats?.processed_queries)}</strong>
          <span>
            {stats?.processed_queries
              ? `${stats.cache_hit_rate ?? 0}% from saved results`
              : ""}
          </span>
        </div>
        <div>
          <span>Latest brief</span>
          <strong>
            {stats?.last_query_time_ms
              ? stats.last_query_time_ms >= 1000
                ? `${(stats.last_query_time_ms / 1000).toFixed(1)} s`
                : `${Math.round(stats.last_query_time_ms)} ms`
              : "—"}
          </strong>
          <span>End-to-end time</span>
        </div>
      </div>
      <div className="activity-layout">
        <ResearchProgress
          logs={logs}
          running={running}
          startedAt={startedAt}
          onStop={onStop}
          compact
        />
        <section className="activity-log">
          <div className="section-heading">
            <h2>Run log</h2>
            <span className="field-hint">{logs.length} events</span>
          </div>
          {logs.length ? (
            <ol>
              {logs.map((line, index) => (
                <li key={index}>
                  <span>{(index + 1).toString().padStart(2, "0")}</span>
                  <p>{line}</p>
                </li>
              ))}
            </ol>
          ) : (
            <div className="empty-state">
              <Clock3 size={25} />
              <h3>No active run</h3>
              <p>Start a research brief to see live updates here.</p>
            </div>
          )}
        </section>
      </div>
      <section className="operations-section">
        <div className="section-heading">
          <h2>Recent operations</h2>
          <span className="field-hint">Measured by the local service</span>
        </div>
        <div className="operations-table">
          <div className="operation-row operation-header">
            <span>Research role / operation</span>
            <span>Duration</span>
            <span>Status</span>
          </div>
          {stats?.recent_metrics?.slice(0, 12).map((metric, index) => (
            <div className="operation-row" key={index}>
              <span>
                <strong>{metric.agent.replace("The ", "")}</strong>
                <span>{metric.operation}</span>
              </span>
              <span className="numeric">
                {metric.time_ms >= 1000
                  ? `${(metric.time_ms / 1000).toFixed(2)} s`
                  : `${metric.time_ms.toFixed(1)} ms`}
              </span>
              <span>{metric.status}</span>
            </div>
          ))}
          {!stats?.recent_metrics?.length && (
            <p className="empty-inline">
              No recorded operations are available.
            </p>
          )}
        </div>
      </section>
    </div>
  );
}
