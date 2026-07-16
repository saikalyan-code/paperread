# AGENTS.md

## Cursor Cloud specific instructions

PaperRead is an agentic PDF paper-analysis app. Although the README documents a
Docker-only workflow, in the Cloud VM it runs directly with a local Python venv.

### Environment
- Python deps live in a virtualenv at `.venv` (created by the update script).
  Run tools via `.venv/bin/<tool>` or `source .venv/bin/activate` first.
- `.env` is created from `.env.example` during setup; defaults are fine for local dev.
- `uploads/` and `data/` (plus `data/paperread.db`, a SQLite file) are runtime
  storage and are gitignored.

### Services (run from repo root, with the venv active)
- API + Web UI (port 8000): `uvicorn paperread.main:app --host 0.0.0.0 --port 8000 --reload`.
  Web UI at `/`, REST docs at `/docs`, health at `/health`.
- MCP HTTP service (port 8002): `paperread-mcp-http`. A bare `GET /mcp` returns
  HTTP 406 — this is expected; the streamable-HTTP endpoint needs MCP client headers.

### LLM behavior (important gotcha)
- Real analysis needs either a GPU-backed vLLM server or `OPENROUTER_API_KEY`.
  Neither is available in the Cloud VM by default.
- Without an LLM, analysis jobs still run to `completed`, but every report section
  contains a `[LLM unavailable for task ...]` placeholder. This graceful
  degradation is by design — the ingestion/pipeline/report/storage/API path is
  fully exercised. Set `OPENROUTER_API_KEY` (and `LLM_*` models) in `.env` for real output.

### Test / build
- Tests: `.venv/bin/pytest` (pytest, config in `pyproject.toml`).
- End-to-end smoke test (server must be running): `.venv/bin/python scripts/smoke_test.py`.
- No linter or formatter is configured in this repo.
- There is no separate build step; the package is installed editable (`pip install -e ".[dev]"`).
