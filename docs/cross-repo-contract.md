# Cross-Repository Connection Contract (v1)

This document defines the HTTP contract and local integration setup between:

- **AI Flaky Test Investigator** (`investigator` repo — owns the API, database, collector CLI, analysis, and UI)
- **Demo E-Commerce Application** (`demo-commerce` repo — owns the app, automated tests, pytest config, report generation, and calling the collector)

The two repositories **never** import each other's code or share a database. All communication happens over HTTP using JSON.

---

## 1. Base URL & Local Setup

- **Base URL (local dev):** `http://127.0.0.1:8000`
- **API Prefix:** `/api/v1`
- **Authentication (v1):** None required on localhost.
- **Health Check:** `GET /api/v1/health`

### Expected `GET /api/v1/health` Response (`200 OK`)

```json
{
  "status": "ok",
  "service": "flaky-test-investigator",
  "schema_version": "1"
}
```

---

## 2. Ingest Test-Run Batch

`POST /api/v1/test-runs/batches`

A batch represents **one execution of a test suite** and contains one or more test execution results.

### Request Headers

- `Content-Type: application/json`

### Request Body (`schema_version: "1"`)

```json
{
  "schema_version": "1",
  "repository": "demo-commerce",
  "suite_run_id": "2026-12-16T10-30-00Z-abc123-01",
  "commit_sha": "abc123",
  "branch": "main",
  "environment": "local",
  "execution_mode": "sequential",
  "runner_args": "-q --json-report",
  "started_at": "2026-12-16T10:30:00Z",
  "finished_at": "2026-12-16T10:30:18Z",
  "tests": [
    {
      "test_id": "tests/test_checkout.py::test_checkout_creates_order",
      "status": "failed",
      "duration_ms": 5200,
      "attempt": 1,
      "error_message": "Expected 1 order, found 0",
      "stack_trace": "tests/test_checkout.py:42: AssertionError...",
      "logs": "POST /orders -> 201\nGET /orders -> []",
      "truncated": false
    }
  ]
}
```

### Field Specification

#### Batch Fields

| Field | Type | Required | Constraints / Notes |
|---|---|---|---|
| `schema_version` | `string` | Yes | Must be `"1"`. Unsupported versions return `422`. |
| `repository` | `string` | Yes | Non-empty identifier (e.g. `"demo-commerce"`), max 128 chars. History is grouped by `(repository, test_id)`. |
| `suite_run_id` | `string` | Yes | Non-empty unique ID for this suite execution, max 128 chars (e.g. UUID or timestamp+commit). |
| `commit_sha` | `string` | Yes | Non-empty commit SHA (or `"working-tree"` if uncommitted local run), max 64 chars. |
| `branch` | `string \| null` | No | Optional git branch name, max 128 chars. |
| `environment` | `string` | Yes | Non-empty environment label (e.g. `"local"`, `"ci"`), max 64 chars. |
| `execution_mode` | `string` | Yes | One of `"sequential"`, `"parallel"`, `"unknown"`. |
| `runner_args` | `string \| null` | No | Optional pytest CLI args used for the run, max 512 chars. |
| `started_at` | `string` | Yes | ISO-8601 timestamp with timezone (e.g. `"2026-12-16T10:30:00Z"`). |
| `finished_at` | `string \| null` | No | Optional ISO-8601 timestamp with timezone. Must not be earlier than `started_at`. |
| `tests` | `array` | Yes | Non-empty list of test execution objects (1 to 5,000 items per batch). |

#### Test Execution Fields (`tests[]`)

| Field | Type | Required | Constraints / Notes |
|---|---|---|---|
| `test_id` | `string` | Yes | Pytest node ID (e.g. `"tests/test_checkout.py::test_checkout_creates_order"`), max 512 chars. |
| `status` | `string` | Yes | Normalized enum: `"passed"`, `"failed"`, `"skipped"`, or `"error"`. |
| `duration_ms` | `integer` | Yes | Non-negative integer (`>= 0`). |
| `attempt` | `integer` | No | Defaults to `1` (`>= 1`). Allows recording retries within the same suite run. |
| `error_message` | `string \| null` | No | Short summary of failure/error, max 4,096 chars. Omit or `null` for passing tests. |
| `stack_trace` | `string \| null` | No | Optional traceback, max 65,536 chars (64 KB). |
| `logs` | `string \| null` | No | Optional captured stdout/stderr/log lines, max 65,536 chars (64 KB). |
| `truncated` | `boolean` | No | Defaults to `false`. Set to `true` if the collector truncated `stack_trace` or `logs` to fit the 64 KB limit (keeping the tail/most recent output). |

### Duplicate Keys Within One Batch

The pair `(test_id, attempt)` must be unique within a single batch `tests` array. Duplicate `(test_id, attempt)` entries in the same request are rejected with `422`.

---

## 3. Responses & Idempotency Rules

### `201 Created` — New Batch Stored

Returned the first time a `suite_run_id` is ingested:

```json
{
  "status": "created",
  "batch_id": "b_01J...",
  "repository": "demo-commerce",
  "suite_run_id": "2026-12-16T10-30-00Z-abc123-01",
  "inserted_count": 12,
  "duplicate_count": 0
}
```

### `200 OK` — Identical Retry (Idempotent)

If the same `suite_run_id` is sent again with matching batch metadata (`repository`, `commit_sha`, `environment`, `execution_mode`) and matching test executions (`(test_id, attempt)` with identical `status` and `duration_ms`), no duplicate rows are inserted:

```json
{
  "status": "duplicate",
  "batch_id": "b_01J...",
  "repository": "demo-commerce",
  "suite_run_id": "2026-12-16T10-30-00Z-abc123-01",
  "inserted_count": 0,
  "duplicate_count": 12
}
```

### Error Responses

All `4xx` errors use a consistent envelope:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Unsupported schema_version '2'. Expected '1'.",
    "details": []
  }
}
```

| Status | `error.code` | When |
|---|---|---|
| `400` | `INVALID_JSON` | Request body is not valid JSON. |
| `409` | `BATCH_CONFLICT` | `suite_run_id` already exists with different batch metadata or different test results. |
| `422` | `VALIDATION_ERROR` | Missing required fields, unsupported `schema_version`, invalid `status`, negative `duration_ms`, oversized text fields, or duplicate `(test_id, attempt)` inside `tests`. |

---

## 4. Pytest Report & Collector Workflow (for `demo-commerce`)

The `demo-commerce` repository should generate JSON test reports using **`pytest-json-report`**:

1. Add `pytest-json-report` to `demo-commerce` dev/test dependencies.
2. Run pytest with JSON report output (example):
   ```bash
   pytest --json-report --json-report-file=.pytest_report.json
   ```
3. Invoke the investigator collector CLI (owned by this repository) after pytest finishes—even when tests fail (remember `pytest` exits non-zero on test failures, so do not gate the collector behind `&&` if you want failed runs uploaded):
   ```bash
   # From the demo-commerce repo root (with investigator running on port 8000):
   pytest --json-report --json-report-file=.pytest_report.json
   pytest_exit=$?

   /Users/dsasikala/Desktop/investigator/.venv/bin/flaky-collect \
     --report .pytest_report.json \
     --repository demo-commerce \
     --environment local \
     --execution-mode sequential \
     --api-url http://127.0.0.1:8000

   exit $pytest_exit
   ```

   Available optional flags on `flaky-collect`:
   - `--suite-run-id` (auto-generated timestamp + commit + UUID if omitted)
   - `--commit-sha` / `--branch` (auto-detected via `git` in the report directory if omitted)
   - `--runner-args` (optional string recording pytest flags, e.g. `"-n 4"`)
   - `--timeout` (HTTP timeout in seconds, default `15.0`)
   - `--dry-run` (prints the converted payload JSON without uploading)

### Collector Guarantees

- Normalizes pytest outcomes (`setup`/`teardown` errors map to `"error"`, `passed` -> `"passed"`, `failed` -> `"failed"`, `skipped` -> `"skipped"`).
- Truncates `stack_trace` and `logs` from the **beginning** (preserving the final 64 KB where errors appear) and sets `"truncated": true`.
- Exits with a **non-zero exit code** and prints a clear diagnostic message if the file cannot be parsed or the API returns a non-2xx status or connection failure. Never reports success on a failed upload.

