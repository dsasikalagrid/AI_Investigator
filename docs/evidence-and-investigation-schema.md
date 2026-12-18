# Evidence & AI Investigation Schema (Internal Design)

This document defines the internal boundary between:
1. **Deterministic Python Analysis** (objective facts computed from stored `test_runs`)
2. **AI Investigation Workflow** (interpretation, tool calls, and validated report)
3. **Human Feedback** (developer verification of the investigation)

---

## 1. Deterministic Facts Schema (`TestFactsSummary`)

Python computes these facts directly from database rows for a `(repository, test_id)` before any LLM runs:

```json
{
  "repository": "demo-commerce",
  "test_id": "tests/test_checkout.py::test_checkout_creates_order",
  "total_runs": 10,
  "status_counts": {
    "passed": 7,
    "failed": 3,
    "skipped": 0,
    "error": 0
  },
  "failure_rate": 0.3,
  "flakiness_label": "suspected_flaky",
  "duration_stats_ms": {
    "passed_median": 420,
    "failed_median": 5180,
    "min": 390,
    "max": 5400
  },
  "by_environment": {
    "local": { "passed": 7, "failed": 3 }
  },
  "by_execution_mode": {
    "sequential": { "passed": 7, "failed": 0 },
    "parallel": { "passed": 0, "failed": 3 }
  },
  "by_commit": [
    { "commit_sha": "abc123", "passed": 4, "failed": 3 }
  ],
  "same_commit_mixed_outcomes": true
}
```

### Flakiness Classification Rules (Deterministic)

- `insufficient_data`: Fewer than 2 non-skipped runs. **Never** label a test flaky from 1 run.
- `consistent_pass`: >= 2 non-skipped runs, 0 failed/error runs.
- `consistent_fail`: >= 2 non-skipped runs, 0 passed runs.
- `suspected_flaky`: Has **both** at least 1 `passed` run and at least 1 `failed`/`error` run. (Stronger signal when `same_commit_mixed_outcomes` is `true`.)

---

## 2. AI Investigation Report Schema (`InvestigationReport`)

The AI workflow receives `TestFactsSummary` and read-only tools (`get_run_details`, `search_run_logs`, `compare_runs`) and must output JSON matching this structure:

```json
{
  "summary": "Test fails intermittently only under parallel execution, with a ~12x higher duration on failed runs.",
  "insufficient_evidence": false,
  "hypotheses": [
    {
      "title": "Shared state or database race condition under parallel execution",
      "likelihood": "high",
      "reasoning": "All 3 failures occurred when execution_mode='parallel' on commit abc123, while all 7 sequential runs on the same commit passed.",
      "evidence_refs": [
        {
          "run_id": "run_102",
          "field": "error_message",
          "excerpt": "Expected 1 order, found 0"
        },
        {
          "run_id": "run_105",
          "field": "logs",
          "excerpt": "GET /orders -> []"
        }
      ]
    }
  ],
  "missing_or_contradictory_evidence": [
    "No server-side database lock or transaction logs are captured in run_102."
  ],
  "suggested_next_check": "Run pytest -n 4 tests/test_checkout.py::test_checkout_creates_order with SQL query logging enabled to check whether concurrent workers truncate or share the orders table."
}
```

### Validation Rules (Enforced in Python Before Returning/Saving)

1. **Schema validation:** Must parse cleanly into the Pydantic `InvestigationReport` model.
2. **Evidence reference verification:** Every `evidence_refs[i].run_id` must exist in the database **and belong to the same `(repository, test_id)`**.
3. **Excerpt verification:** If `excerpt` is provided, the referenced field (`error_message`, `stack_trace`, or `logs`) on that `run_id` must be non-empty and contain the excerpt (case/whitespace-normalized check).
4. **Honesty guardrails:** If `flakiness_label == "insufficient_data"`, `insufficient_evidence` must be `true` and `missing_or_contradictory_evidence` must be non-empty.

---

## 3. Developer Feedback Schema

After reviewing the investigation in the UI, the developer records an outcome:

- `status`: `"confirmed"` | `"rejected"` | `"unresolved"`
- `note`: optional short explanation (e.g., `"Confirmed: shared SQLite file in parallel workers"`)
- `updated_at`: ISO-8601 timestamp

---

## 4. Investigator HTTP Endpoints (Internal / UI)

- `GET /api/v1/tests` (`?repository=...`) — Grouped test summaries + conservative classification
- `GET /api/v1/tests/runs?repository=...&test_id=...` — Chronological run history + batch metadata
- `GET /api/v1/tests/facts?repository=...&test_id=...` — Deterministic `TestFactsSummary`
- `POST /api/v1/investigations` (`{ "repository", "test_id" }`) — Run investigation + validate citations + save
- `GET /api/v1/investigations?repository=...&test_id=...` — List saved investigations newest first
- `PATCH /api/v1/investigations/{investigation_id}/feedback` — Save `confirmed`, `rejected`, or `unresolved` review

