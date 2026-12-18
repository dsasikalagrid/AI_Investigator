export type TestStatus = "passed" | "failed" | "skipped" | "error";

export type ExecutionMode = "sequential" | "parallel" | "unknown";

export type FlakinessClassification =
  | "insufficient_data"
  | "consistent_pass"
  | "consistent_fail"
  | "suspected_flaky";

export interface TestSummaryItem {
  repository: string;
  test_id: string;
  total_runs: number;
  passed_count: number;
  failed_count: number;
  error_count: number;
  skipped_count: number;
  classification: FlakinessClassification;
  last_status: TestStatus;
  last_run_at: string;
}

export interface TestListResponse {
  tests: TestSummaryItem[];
}

export interface TestRunDetailItem {
  run_id: string;
  batch_id: string;
  suite_run_id: string;
  commit_sha: string;
  branch: string | null;
  environment: string;
  execution_mode: ExecutionMode;
  started_at: string;
  attempt: number;
  status: TestStatus;
  duration_ms: number;
  error_message: string | null;
  stack_trace: string | null;
  logs: string | null;
  truncated: boolean;
}

export interface TestRunHistoryResponse {
  repository: string;
  test_id: string;
  runs: TestRunDetailItem[];
}

export interface OutcomeCounts {
  passed: number;
  failed: number;
  error: number;
  skipped: number;
}

export interface DurationStatsMs {
  passed_median: number | null;
  failed_median: number | null;
  min: number | null;
  max: number | null;
}

export interface CommitOutcomeSummary extends OutcomeCounts {
  commit_sha: string;
}

export interface ErrorCluster {
  error_message: string;
  count: number;
  run_ids: string[];
}

export interface TestFactsSummary {
  repository: string;
  test_id: string;
  total_runs: number;
  status_counts: OutcomeCounts;
  failure_rate: number | null;
  flakiness_label: FlakinessClassification;
  duration_stats_ms: DurationStatsMs;
  by_environment: Record<string, OutcomeCounts>;
  by_execution_mode: Record<string, OutcomeCounts>;
  by_commit: CommitOutcomeSummary[];
  same_commit_mixed_outcomes: boolean;
  error_clusters: ErrorCluster[];
  missing_signals: string[];
}

export type EvidenceField = "error_message" | "stack_trace" | "logs";

export type HypothesisLikelihood = "high" | "medium" | "low";

export type FeedbackStatus = "confirmed" | "rejected" | "unresolved";

export interface EvidenceRef {
  run_id: string;
  field: EvidenceField;
  excerpt: string | null;
}

export interface InvestigationHypothesis {
  title: string;
  likelihood: HypothesisLikelihood;
  reasoning: string;
  evidence_refs: EvidenceRef[];
}

export interface InvestigationReport {
  summary: string;
  insufficient_evidence: boolean;
  hypotheses: InvestigationHypothesis[];
  missing_or_contradictory_evidence: string[];
  suggested_next_check: string;
}

export interface InvestigationFeedback {
  status: FeedbackStatus;
  note: string | null;
  updated_at: string | null;
}

export interface InvestigationRecord {
  investigation_id: string;
  repository: string;
  test_id: string;
  provider: string;
  tools_used: string[];
  created_at: string;
  facts: TestFactsSummary;
  report: InvestigationReport;
  feedback: InvestigationFeedback;
}

export interface InvestigationListResponse {
  investigations: InvestigationRecord[];
}

