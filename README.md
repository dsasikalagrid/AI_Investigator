# AI Flaky Test Investigator

A standalone service that ingests repeated test-run batches over HTTP, calculates deterministic failure patterns in Python, runs a tool-using investigation workflow with strict citation validation, and displays run history and diagnoses in a React/TypeScript UI.

## Repository Layout

- `backend/` — FastAPI app, SQLAlchemy models, Alembic migrations, deterministic analysis, and AI investigation workflow
- `collector/` — `flaky-collect` CLI that parses `pytest-json-report` files and uploads batches
- `frontend/` — React + TypeScript (Vite) Investigator UI
- `evals/` — Known-case evaluation suite (`cases.json` + `runner.py`)
- `fixtures/` — Prepared sample batch and pytest report payloads for local testing
- `docs/` — Cross-repository HTTP contract and internal evidence schemas

## One-Time Local Setup

1. Create the Python virtual environment and install dependencies:
   ```bash
   python3 -m venv .venv
   .venv/bin/pip install -e ".[dev]"
   ```
2. Apply SQLite database migrations:
   ```bash
   .venv/bin/alembic upgrade head
   ```
3. Install frontend dependencies:
   ```bash
   npm --prefix frontend install
   ```

## Running Locally

Open two terminals in the repository root:

- **Terminal 1 (FastAPI backend on `http://127.0.0.1:8000`):**
  ```bash
  .venv/bin/uvicorn backend.app.main:app --reload
  ```
- **Terminal 2 (React UI on `http://localhost:5173`, proxying `/api` to `:8000`):**
  ```bash
  npm --prefix frontend run dev
  ```

### Try With Sample Data

In a third terminal, upload a prepared `pytest-json-report` using the collector CLI (or upload both `fixtures/sample_batch.json` and `fixtures/sample_batch_sequential_pass.json`):

```bash
.venv/bin/flaky-collect \
  --report fixtures/sample_pytest_report.json \
  --repository demo-commerce \
  --environment local \
  --execution-mode parallel
```

Then open `http://localhost:5173`, select `tests/test_checkout.py::test_checkout_creates_order`, and click **Investigate with AI**.

## Tests, Evaluations, and UI Build

```bash
# Run all unit, API, collector, and evaluation tests
.venv/bin/pytest -v

# Run the standalone known-case evaluation scorecard
.venv/bin/python -m evals.runner

# Typecheck and build the React UI
npm --prefix frontend run typecheck && npm --prefix frontend run build
```

## Connecting `demo-commerce` & Plugging In an LLM

- **For the `demo-commerce` repository:** Share [docs/cross-repo-contract.md](docs/cross-repo-contract.md) with its copilot so it generates `.pytest_report.json` with `pytest-json-report` and invokes `flaky-collect` after tests run.
- **Plugging in a real LLM later:** Implement the `InvestigationAgent` protocol in `backend/app/investigation/agent.py` (currently backed by the offline `RuleGroundedMockAgent`) and re-run `.venv/bin/python -m evals.runner` to verify citations and honesty across known cases.

## Documentation

- [Cross-Repository Connection Contract (v1)](docs/cross-repo-contract.md)
- [Evidence & AI Investigation Schema](docs/evidence-and-investigation-schema.md)
