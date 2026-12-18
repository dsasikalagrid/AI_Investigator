import { useEffect, useState } from "react";
import type {
  FeedbackStatus,
  InvestigationRecord,
  OutcomeCounts,
  TestFactsSummary,
  TestRunDetailItem,
  TestSummaryItem,
} from "../types";
import { ClassificationBadge } from "./ClassificationBadge";
import { InvestigationPanel } from "./InvestigationPanel";

type RunFilter = "all" | "failures" | "passed";

interface TestRunsPanelProps {
  selectedTest: TestSummaryItem | null;
  runs: TestRunDetailItem[];
  facts: TestFactsSummary | null;
  investigation: InvestigationRecord | null;
  loading: boolean;
  error: string | null;
  runningInvestigation: boolean;
  savingFeedback: boolean;
  investigationError: string | null;
  investigationNotice: string | null;
  onRunInvestigation: () => void;
  onStopInvestigation: () => void;
  onSaveFeedback: (
    investigationId: string,
    status: FeedbackStatus,
    note: string,
  ) => void;
}

function formatBreakdown(buckets: Record<string, OutcomeCounts>): string {
  return Object.entries(buckets)
    .map(([key, c]) => `${key}: ${c.passed}P / ${c.failed + c.error}F`)
    .join(" · ");
}

function formatDurationMs(value: number | null): string {
  return value === null ? "—" : `${Math.round(value)} ms`;
}

function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  return date.toLocaleString();
}

export function TestRunsPanel({
  selectedTest,
  runs,
  facts,
  investigation,
  loading,
  error,
  runningInvestigation,
  savingFeedback,
  investigationError,
  investigationNotice,
  onRunInvestigation,
  onStopInvestigation,
  onSaveFeedback,
}: TestRunsPanelProps) {
  const [filter, setFilter] = useState<RunFilter>("all");
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);

  const visibleRuns = runs.filter((run) => {
    if (filter === "failures") {
      return run.status === "failed" || run.status === "error";
    }
    if (filter === "passed") {
      return run.status === "passed";
    }
    return true;
  });

  useEffect(() => {
    // Default to the first failing run if available, otherwise the newest run.
    const firstFailure = visibleRuns.find(
      (run) => run.status === "failed" || run.status === "error",
    );
    setSelectedRunId(firstFailure?.run_id ?? visibleRuns[0]?.run_id ?? null);
  }, [selectedTest?.repository, selectedTest?.test_id, filter, runs]);

  function handleSelectEvidenceRun(runId: string) {
    setFilter("all");
    setSelectedRunId(runId);
  }

  if (!selectedTest) {
    return (
      <div className="empty-box">
        <p className="empty-title">Select a test case</p>
        <p className="empty-hint">
          Choose a test on the left to inspect its passing and failing runs,
          errors, and logs.
        </p>
      </div>
    );
  }

  const activeRun =
    visibleRuns.find((run) => run.run_id === selectedRunId) ?? visibleRuns[0];

  return (
    <div className="runs-panel">
      <div className="panel-header">
        <div>
          <div className="panel-subtitle">
            <span className="repo-pill">{selectedTest.repository}</span>
            <ClassificationBadge classification={selectedTest.classification} />
          </div>
          <h2 className="panel-title">{selectedTest.test_id}</h2>
        </div>

        <div className="filter-group" role="group" aria-label="Filter runs">
          {(
            [
              ["all", "All"],
              ["failures", "Failed / Error"],
              ["passed", "Passed"],
            ] as const
          ).map(([value, label]) => (
            <button
              key={value}
              type="button"
              className={`filter-btn ${filter === value ? "filter-btn-active" : ""}`}
              onClick={() => setFilter(value)}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {loading && <p className="status-note">Loading run history...</p>}
      {error && <div className="error-banner">{error}</div>}

      {!loading && !error && facts && (
        <div className="facts-card">
          <div className="facts-grid">
            <div className="fact-item">
              <span className="fact-label">Failure Rate</span>
              <span className="fact-value">
                {facts.failure_rate === null
                  ? "—"
                  : `${Math.round(facts.failure_rate * 100)}%`}
              </span>
            </div>
            <div className="fact-item">
              <span className="fact-label">Pass / Fail Median</span>
              <span className="fact-value">
                {formatDurationMs(facts.duration_stats_ms.passed_median)} /{" "}
                {formatDurationMs(facts.duration_stats_ms.failed_median)}
              </span>
            </div>
            <div className="fact-item">
              <span className="fact-label">Same-Commit Mixed</span>
              <span className="fact-value">
                {facts.same_commit_mixed_outcomes ? "Yes" : "No"}
              </span>
            </div>
            <div className="fact-item">
              <span className="fact-label">By Mode</span>
              <span className="fact-value">
                {formatBreakdown(facts.by_execution_mode) || "—"}
              </span>
            </div>
          </div>
          {facts.missing_signals.length > 0 && (
            <p className="facts-note">
              <strong>Data Gaps:</strong> {facts.missing_signals.join(" ")}
            </p>
          )}
        </div>
      )}

      {!loading && !error && (
        <InvestigationPanel
          investigation={investigation}
          running={runningInvestigation}
          savingFeedback={savingFeedback}
          error={investigationError}
          notice={investigationNotice}
          onRunInvestigation={onRunInvestigation}
          onStopInvestigation={onStopInvestigation}
          onSelectEvidenceRun={handleSelectEvidenceRun}
          onSaveFeedback={onSaveFeedback}
        />
      )}

      {!loading && !error && visibleRuns.length === 0 && (
        <div className="empty-box">
          <p className="empty-title">No matching runs</p>
          <p className="empty-hint">
            Try switching the filter back to All to inspect all recorded runs.
          </p>
        </div>
      )}

      {!loading && !error && visibleRuns.length > 0 && (
        <>
          <div className="runs-table-wrap">
            <table className="runs-table">
              <thead>
                <tr>
                  <th>Status</th>
                  <th>Started</th>
                  <th>Duration</th>
                  <th>Mode</th>
                  <th>Env</th>
                  <th>Commit</th>
                </tr>
              </thead>
              <tbody>
                {visibleRuns.map((run) => {
                  const isSelected = activeRun?.run_id === run.run_id;
                  return (
                    <tr
                      key={run.run_id}
                      className={isSelected ? "run-row-selected" : ""}
                      onClick={() => setSelectedRunId(run.run_id)}
                    >
                      <td>
                        <span className={`status-pill status-${run.status}`}>
                          {run.status}
                        </span>
                      </td>
                      <td>{formatTimestamp(run.started_at)}</td>
                      <td>{run.duration_ms} ms</td>
                      <td>{run.execution_mode}</td>
                      <td>{run.environment}</td>
                      <td>
                        <code>{run.commit_sha}</code>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {activeRun && (
            <div className="run-inspector">
              <div className="inspector-meta">
                <span>
                  <strong>Run ID:</strong> <code>{activeRun.run_id}</code>
                </span>
                <span>
                  <strong>Suite Run:</strong>{" "}
                  <code>{activeRun.suite_run_id}</code>
                </span>
                <span>
                  <strong>Attempt:</strong> {activeRun.attempt}
                </span>
                {activeRun.branch && (
                  <span>
                    <strong>Branch:</strong> <code>{activeRun.branch}</code>
                  </span>
                )}
                {activeRun.truncated && (
                  <span className="badge badge-flaky">Truncated at 64 KB</span>
                )}
              </div>

              <div className="evidence-section">
                <h3>Error Message</h3>
                <pre className="code-block">
                  {activeRun.error_message ?? "No error message recorded."}
                </pre>
              </div>

              <div className="evidence-section">
                <h3>Stack Trace</h3>
                <pre className="code-block">
                  {activeRun.stack_trace ?? "No stack trace recorded."}
                </pre>
              </div>

              <div className="evidence-section">
                <h3>Logs</h3>
                <pre className="code-block">
                  {activeRun.logs ?? "No logs recorded."}
                </pre>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}

