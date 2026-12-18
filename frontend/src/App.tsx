import { useEffect, useMemo, useRef, useState } from "react";
import {
  createInvestigation,
  fetchInvestigations,
  fetchTestFacts,
  fetchTestRuns,
  fetchTests,
  saveInvestigationFeedback,
} from "./api";
import { TestList, testKey } from "./components/TestList";
import { TestRunsPanel } from "./components/TestRunsPanel";
import type {
  FeedbackStatus,
  InvestigationRecord,
  TestFactsSummary,
  TestRunDetailItem,
  TestSummaryItem,
} from "./types";

export function App() {
  const [tests, setTests] = useState<TestSummaryItem[]>([]);
  const [selectedRepo, setSelectedRepo] = useState<string>("");
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [runs, setRuns] = useState<TestRunDetailItem[]>([]);
  const [facts, setFacts] = useState<TestFactsSummary | null>(null);
  const [investigation, setInvestigation] = useState<InvestigationRecord | null>(
    null,
  );
  const [loadingTests, setLoadingTests] = useState(true);
  const [loadingRuns, setLoadingRuns] = useState(false);
  const [runningInvestigation, setRunningInvestigation] = useState(false);
  const [savingFeedback, setSavingFeedback] = useState(false);
  const [testsError, setTestsError] = useState<string | null>(null);
  const [runsError, setRunsError] = useState<string | null>(null);
  const [investigationError, setInvestigationError] = useState<string | null>(
    null,
  );
  const [investigationNotice, setInvestigationNotice] = useState<string | null>(
    null,
  );
  const [refreshTick, setRefreshTick] = useState(0);
  const investigationAbortRef = useRef<AbortController | null>(null);

  const repositories = useMemo(
    () => Array.from(new Set(tests.map((item) => item.repository))).sort(),
    [tests],
  );

  const selectedTest = useMemo(
    () =>
      tests.find(
        (item) => testKey(item.repository, item.test_id) === selectedKey,
      ) ?? null,
    [tests, selectedKey],
  );

  useEffect(() => {
    const controller = new AbortController();
    setLoadingTests(true);
    setTestsError(null);

    fetchTests(selectedRepo || undefined, controller.signal)
      .then((data) => {
        setTests(data.tests);
        setSelectedKey((prev) => {
          const stillExists = data.tests.some(
            (item) => testKey(item.repository, item.test_id) === prev,
          );
          if (stillExists) {
            return prev;
          }
          const first = data.tests[0];
          return first ? testKey(first.repository, first.test_id) : null;
        });
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        setTestsError(
          err instanceof Error ? err.message : "Failed to load tests.",
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoadingTests(false);
        }
      });

    return () => controller.abort();
  }, [selectedRepo, refreshTick]);

  useEffect(() => {
    if (!selectedTest) {
      setRuns([]);
      setFacts(null);
      setInvestigation(null);
      setRunsError(null);
      setInvestigationError(null);
      return;
    }

    const controller = new AbortController();
    setLoadingRuns(true);
    setRunsError(null);
    setInvestigationError(null);
    setInvestigationNotice(null);

    Promise.all([
      fetchTestRuns(selectedTest.repository, selectedTest.test_id, controller.signal),
      fetchTestFacts(selectedTest.repository, selectedTest.test_id, controller.signal),
      fetchInvestigations(
        selectedTest.repository,
        selectedTest.test_id,
        controller.signal,
      ),
    ])
      .then(([runsData, factsData, investigationsData]) => {
        setRuns(runsData.runs);
        setFacts(factsData);
        setInvestigation(investigationsData.investigations[0] ?? null);
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        setRunsError(
          err instanceof Error ? err.message : "Failed to load run history.",
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoadingRuns(false);
        }
      });

    return () => {
      controller.abort();
      investigationAbortRef.current?.abort();
      investigationAbortRef.current = null;
      setRunningInvestigation(false);
    };
  }, [selectedTest?.repository, selectedTest?.test_id, refreshTick]);

  async function handleRunInvestigation() {
    if (!selectedTest) {
      return;
    }
    investigationAbortRef.current?.abort();
    const controller = new AbortController();
    investigationAbortRef.current = controller;

    setRunningInvestigation(true);
    setInvestigationError(null);
    setInvestigationNotice(null);
    try {
      const created = await createInvestigation(
        selectedTest.repository,
        selectedTest.test_id,
        controller.signal,
      );
      if (!controller.signal.aborted) {
        setInvestigation(created);
      }
    } catch (err: unknown) {
      if (err instanceof DOMException && err.name === "AbortError") {
        setInvestigationNotice("Investigation stopped.");
        return;
      }
      setInvestigationError(
        err instanceof Error ? err.message : "Investigation failed.",
      );
    } finally {
      if (investigationAbortRef.current === controller) {
        investigationAbortRef.current = null;
        setRunningInvestigation(false);
      }
    }
  }

  function handleStopInvestigation() {
    if (!investigationAbortRef.current) {
      return;
    }
    investigationAbortRef.current.abort();
    investigationAbortRef.current = null;
    setRunningInvestigation(false);
    setInvestigationNotice("Investigation stopped.");
  }

  async function handleSaveFeedback(
    investigationId: string,
    status: FeedbackStatus,
    note: string,
  ) {
    setSavingFeedback(true);
    setInvestigationError(null);
    try {
      const updated = await saveInvestigationFeedback(
        investigationId,
        status,
        note,
      );
      setInvestigation(updated);
    } catch (err: unknown) {
      setInvestigationError(
        err instanceof Error ? err.message : "Failed to save feedback.",
      );
    } finally {
      setSavingFeedback(false);
    }
  }

  return (
    <div className="app-shell">
      <header className="top-bar">
        <div>
          <h1 className="app-title">AI Flaky Test Investigator</h1>
          <p className="app-subtitle">
            Compare passing and failing test runs, errors, and logs
          </p>
        </div>

        <div className="toolbar">
          <label className="repo-filter">
            <span>Repository</span>
            <select
              value={selectedRepo}
              onChange={(event) => setSelectedRepo(event.target.value)}
            >
              <option value="">All repositories</option>
              {repositories.map((repo) => (
                <option key={repo} value={repo}>
                  {repo}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            className="refresh-btn"
            onClick={() => setRefreshTick((tick) => tick + 1)}
          >
            Refresh
          </button>
        </div>
      </header>

      {testsError && <div className="error-banner">{testsError}</div>}

      <main className="workspace">
        <aside className="sidebar">
          <div className="sidebar-header">
            <span>Tracked Tests ({tests.length})</span>
          </div>
          {loadingTests ? (
            <p className="status-note">Loading tests...</p>
          ) : (
            <TestList
              tests={tests}
              selectedKey={selectedKey}
              onSelect={(test) =>
                setSelectedKey(testKey(test.repository, test.test_id))
              }
            />
          )}
        </aside>

        <section className="detail-pane">
          <TestRunsPanel
            selectedTest={selectedTest}
            runs={runs}
            facts={facts}
            investigation={investigation}
            loading={loadingRuns}
            error={runsError}
            runningInvestigation={runningInvestigation}
            savingFeedback={savingFeedback}
            investigationError={investigationError}
            investigationNotice={investigationNotice}
            onRunInvestigation={handleRunInvestigation}
            onStopInvestigation={handleStopInvestigation}
            onSaveFeedback={handleSaveFeedback}
          />
        </section>
      </main>
    </div>
  );
}

