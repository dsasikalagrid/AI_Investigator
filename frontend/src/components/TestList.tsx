import type { TestSummaryItem } from "../types";
import { ClassificationBadge } from "./ClassificationBadge";

interface TestListProps {
  tests: TestSummaryItem[];
  selectedKey: string | null;
  onSelect: (test: TestSummaryItem) => void;
}

export function testKey(repository: string, testId: string): string {
  return `${repository}::${testId}`;
}

export function TestList({ tests, selectedKey, onSelect }: TestListProps) {
  if (tests.length === 0) {
    return (
      <div className="empty-box">
        <p className="empty-title">No test runs recorded yet</p>
        <p className="empty-hint">
          Post a batch to <code>POST /api/v1/test-runs/batches</code> (for
          example using <code>fixtures/sample_batch.json</code>) and click
          Refresh.
        </p>
      </div>
    );
  }

  return (
    <ul className="test-list">
      {tests.map((test) => {
        const key = testKey(test.repository, test.test_id);
        const isSelected = key === selectedKey;
        const failureCount = test.failed_count + test.error_count;

        return (
          <li key={key}>
            <button
              type="button"
              className={`test-card ${isSelected ? "test-card-selected" : ""}`}
              onClick={() => onSelect(test)}
            >
              <div className="test-card-top">
                <span className="repo-pill">{test.repository}</span>
                <ClassificationBadge classification={test.classification} />
              </div>
              <div className="test-card-id">{test.test_id}</div>
              <div className="test-card-stats">
                <span>{test.total_runs} runs</span>
                <span className="stat-pass">{test.passed_count} passed</span>
                <span className="stat-fail">{failureCount} failed</span>
                <span>last: {test.last_status}</span>
              </div>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

