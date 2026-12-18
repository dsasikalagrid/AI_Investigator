import { useEffect, useState } from "react";
import type { FeedbackStatus, InvestigationRecord } from "../types";

interface InvestigationPanelProps {
  investigation: InvestigationRecord | null;
  running: boolean;
  savingFeedback: boolean;
  error: string | null;
  notice: string | null;
  onRunInvestigation: () => void;
  onStopInvestigation: () => void;
  onSelectEvidenceRun: (runId: string) => void;
  onSaveFeedback: (
    investigationId: string,
    status: FeedbackStatus,
    note: string,
  ) => void;
}

const FEEDBACK_OPTIONS: FeedbackStatus[] = [
  "confirmed",
  "rejected",
  "unresolved",
];

export function InvestigationPanel({
  investigation,
  running,
  savingFeedback,
  error,
  notice,
  onRunInvestigation,
  onStopInvestigation,
  onSelectEvidenceRun,
  onSaveFeedback,
}: InvestigationPanelProps) {
  const [draftStatus, setDraftStatus] = useState<FeedbackStatus>("unresolved");
  const [draftNote, setDraftNote] = useState("");

  useEffect(() => {
    setDraftStatus(investigation?.feedback.status ?? "unresolved");
    setDraftNote(investigation?.feedback.note ?? "");
  }, [
    investigation?.investigation_id,
    investigation?.feedback.status,
    investigation?.feedback.note,
  ]);

  return (
    <div className="investigation-card">
      <div className="investigation-header">
        <div>
          <h3 className="investigation-title">AI Investigation</h3>
          {investigation && (
            <p className="investigation-meta">
              Provider: <code>{investigation.provider}</code> · Tools:{" "}
              {investigation.tools_used.length > 0
                ? investigation.tools_used.join(", ")
                : "none"}
            </p>
          )}
        </div>

        <div className="investigation-actions">
          <button
            type="button"
            className="investigate-btn"
            disabled={running}
            onClick={onRunInvestigation}
          >
            {running
              ? "Investigating..."
              : investigation
                ? "Re-run Investigation"
                : "Investigate with AI"}
          </button>
          <button
            type="button"
            className="stop-btn"
            disabled={!running}
            onClick={onStopInvestigation}
          >
            Stop Investigation
          </button>
        </div>
      </div>

      {error && <div className="error-banner">{error}</div>}
      {notice && <div className="notice-banner">{notice}</div>}

      {!investigation && !running && (
        <p className="empty-hint" style={{ textAlign: "left" }}>
          Click <strong>Investigate with AI</strong> to analyze patterns, inspect
          run logs, and generate evidence-backed hypotheses.
        </p>
      )}

      {investigation && (
        <div className="investigation-body">
          {investigation.report.insufficient_evidence && (
            <div className="warning-banner">
              <strong>Insufficient Evidence:</strong> Do not treat this test as
              flaky yet—more runs or logs are needed.
            </div>
          )}

          <p className="investigation-summary">{investigation.report.summary}</p>

          {investigation.report.hypotheses.length > 0 && (
            <div className="investigation-section">
              <h4>Hypotheses &amp; Verified Evidence</h4>
              {investigation.report.hypotheses.map((hypothesis, idx) => (
                <div key={idx} className="hypothesis-box">
                  <div className="hypothesis-top">
                    <strong>{hypothesis.title}</strong>
                    <span className={`badge badge-likelihood-${hypothesis.likelihood}`}>
                      {hypothesis.likelihood} likelihood
                    </span>
                  </div>
                  <p className="hypothesis-reasoning">{hypothesis.reasoning}</p>
                  {hypothesis.evidence_refs.length > 0 && (
                    <div className="evidence-links">
                      {hypothesis.evidence_refs.map((ref, refIdx) => (
                        <button
                          key={`${ref.run_id}-${ref.field}-${refIdx}`}
                          type="button"
                          className="evidence-link-btn"
                          onClick={() => onSelectEvidenceRun(ref.run_id)}
                        >
                          <code>{ref.run_id.slice(0, 8)}</code> · {ref.field}
                          {ref.excerpt ? `: "${ref.excerpt}"` : ""}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}

          {investigation.report.missing_or_contradictory_evidence.length > 0 && (
            <div className="investigation-section">
              <h4>Missing or Contradictory Evidence</h4>
              <ul className="missing-list">
                {investigation.report.missing_or_contradictory_evidence.map(
                  (item, idx) => (
                    <li key={idx}>{item}</li>
                  ),
                )}
              </ul>
            </div>
          )}

          <div className="next-check-box">
            <strong>Suggested Next Check:</strong>{" "}
            {investigation.report.suggested_next_check}
          </div>

          <div className="feedback-box">
            <div className="feedback-row">
              <span className="fact-label">Developer Review:</span>
              <div className="filter-group" role="group" aria-label="Investigation outcome">
                {FEEDBACK_OPTIONS.map((option) => (
                  <button
                    key={option}
                    type="button"
                    className={`filter-btn ${draftStatus === option ? "filter-btn-active" : ""}`}
                    onClick={() => setDraftStatus(option)}
                  >
                    {option}
                  </button>
                ))}
              </div>
            </div>

            <div className="feedback-note-row">
              <input
                type="text"
                className="feedback-input"
                placeholder="Optional note (e.g. confirmed shared DB state)"
                value={draftNote}
                onChange={(event) => setDraftNote(event.target.value)}
              />
              <button
                type="button"
                className="refresh-btn"
                disabled={savingFeedback}
                onClick={() =>
                  onSaveFeedback(
                    investigation.investigation_id,
                    draftStatus,
                    draftNote,
                  )
                }
              >
                {savingFeedback ? "Saving..." : "Save Review"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

