import type {
  FeedbackStatus,
  InvestigationListResponse,
  InvestigationRecord,
  TestFactsSummary,
  TestListResponse,
  TestRunHistoryResponse,
} from "./types";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "";

async function requestJson<T>(
  url: string,
  options?: RequestInit,
): Promise<T> {
  const response = await fetch(`${API_BASE}${url}`, options);
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const body = (await response.json()) as {
        error?: { message?: string };
      };
      if (body.error?.message) {
        message = body.error.message;
      }
    } catch {
      // Keep default status message when error body is not JSON.
    }
    throw new Error(message);
  }
  return (await response.json()) as T;
}

export function fetchTests(
  repository?: string,
  signal?: AbortSignal,
): Promise<TestListResponse> {
  const params = new URLSearchParams();
  if (repository) {
    params.set("repository", repository);
  }
  const query = params.toString();
  return requestJson<TestListResponse>(
    query ? `/api/v1/tests?${query}` : "/api/v1/tests",
    { signal },
  );
}

export function fetchTestRuns(
  repository: string,
  testId: string,
  signal?: AbortSignal,
): Promise<TestRunHistoryResponse> {
  const params = new URLSearchParams({
    repository,
    test_id: testId,
  });
  return requestJson<TestRunHistoryResponse>(
    `/api/v1/tests/runs?${params.toString()}`,
    { signal },
  );
}

export function fetchTestFacts(
  repository: string,
  testId: string,
  signal?: AbortSignal,
): Promise<TestFactsSummary> {
  const params = new URLSearchParams({
    repository,
    test_id: testId,
  });
  return requestJson<TestFactsSummary>(
    `/api/v1/tests/facts?${params.toString()}`,
    { signal },
  );
}

export function fetchInvestigations(
  repository: string,
  testId: string,
  signal?: AbortSignal,
): Promise<InvestigationListResponse> {
  const params = new URLSearchParams({
    repository,
    test_id: testId,
  });
  return requestJson<InvestigationListResponse>(
    `/api/v1/investigations?${params.toString()}`,
    { signal },
  );
}

export function createInvestigation(
  repository: string,
  testId: string,
  signal?: AbortSignal,
): Promise<InvestigationRecord> {
  return requestJson<InvestigationRecord>("/api/v1/investigations", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ repository, test_id: testId }),
    signal,
  });
}

export function saveInvestigationFeedback(
  investigationId: string,
  status: FeedbackStatus,
  note: string,
): Promise<InvestigationRecord> {
  return requestJson<InvestigationRecord>(
    `/api/v1/investigations/${encodeURIComponent(investigationId)}/feedback`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        status,
        note: note.trim() ? note.trim() : null,
      }),
    },
  );
}

