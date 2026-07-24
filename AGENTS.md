# AGENTS.md — PaperRead

Context for Cursor Cloud Agents, Codex, Copilot, and other coding assistants.

## What this project is

**PaperRead** ingests a research PDF and produces a structured analysis report (sections **a–j**). It uses PyMuPDF ingestion, a LangGraph agent pipeline, LiteLLM routing, FastAPI + Web UI, and a **separate MCP service**.

## Services (Docker Compose)

| Service | Port | Purpose |
|---------|------|---------|
| `paperread` | 8000 | REST API, Web UI (`/`), static assets |
| `paperread-mcp` | 8002 | MCP Streamable HTTP at `/mcp` |
| `llama-cpp` | 8080 | Local LLM — Gemma 4 E2B via llama.cpp (profile `local-llm`) |

**GROBID** (optional, separate): `deploy/grobid/docker-compose.yml` on port **8070** — set `GROBID_URL` on `paperread` / `paperread-mcp`. MCP tools: `grobid_status`, `ingest_paper`, `ingest_paper_file`, `grobid_tei_from_file`, `get_document_sections`.

Shared volumes: `./uploads`, `./data` (SQLite jobs + report artifacts).

## Report sections

| ID | Title |
|----|-------|
| a | Brief Introduction |
| b | Prior Work Overview (citations in intro/background/methods only — not full bibliography) |
| c | Research Gap Addressed |
| d | Proposed Method / Solution |
| e | Datasets Overview |
| f | Experiments Overview |
| g | Results and Evaluation Metrics |
| h | New Metrics and Benchmarks |
| i | Conclusion Overview |
| j | Limitations and Open Issues |

Extracted figures/tables/pseudocode are **embedded in the relevant section**, not a separate section.

## Key directories

```
src/paperread/
  ingestion/     PDF parse, sections, refs, assets, equations
  llm/           LiteLLM router + prompts
  agents/        LangGraph nodes (graph.py, nodes.py, state.py)
  report/        Markdown compiler + asset attachment
  service.py     Async job orchestration
  main.py        FastAPI app
  mcp/server.py  MCP tools (stdio + HTTP entrypoints)
  static/        Web UI
tests/           pytest (ingestion, router, report)
```

## LLM configuration

- Default: **llama.cpp + Gemma 4 E2B** (no API keys) — same model for light and heavy tasks.
- Light tasks: intro, datasets, experiments, results, conclusion.
- Heavy tasks: prior work, research gap, method, new metrics, limitations.
- Optional cloud: set `OPENROUTER_API_KEY` + `LLM_HEAVY_MODEL=openrouter/...` in `.env`.
- Config: `src/paperread/config.py`, `.env.example`.

## Development rules

1. **Docker-first** — users may not install Python locally. Prefer `docker compose` over pip instructions.
2. **Minimal diffs** — match existing patterns; don't refactor unrelated code.
3. **No secrets in git** — never commit `.env`, `uploads/`, `data/`.
4. **Concise agent responses** — see `.cursor/rules/concise-responses.mdc`.
5. **Large tool outputs** — compress with Headroom MCP before deep analysis when available (`.cursor/rules/headroom-compress.mdc`).

## Common tasks → where to edit

| Task | Files |
|------|-------|
| PDF parsing / sections | `ingestion/*.py` |
| Report section prompts | `llm/prompts.py`, `agents/nodes.py` |
| Agent flow | `agents/graph.py` |
| Report output | `report/compiler.py` |
| API endpoints | `main.py` |
| MCP tools | `mcp/server.py` |
| Web UI | `static/*` |
| Docker / deploy | `Dockerfile`, `docker-compose.yml`, `render.yaml` |

## Run & test

```bash
cp .env.example .env
docker compose -f deploy/grobid/docker-compose.yml up -d   # optional GROBID (8070)
docker compose --profile local-llm up --build   # llama.cpp + Gemma 4 E2B
# Web UI: http://localhost:8000/
# MCP:    http://localhost:8002/mcp

docker compose exec paperread python scripts/smoke_test.py
```

### CodeGraph (Cursor / agents)

Structural code index via [CodeGraph](https://github.com/colbymchenry/codegraph) MCP (`.cursor/mcp.json`).

```bash
npm install                    # local codegraph CLI in node_modules/.bin
./scripts/setup-codegraph.sh   # or: npx codegraph init
codegraph status
```

Index lives in `.codegraph/` (gitignored). Re-run `codegraph init` after large refactors.

## API quick reference

- `POST /papers/upload` → `{ job_id, paper_id }`
- `GET /jobs/{job_id}` → status + progress
- `GET /papers/{paper_id}/report?format=markdown|json`
- `GET /papers/{paper_id}/assets/{name}`

## Branches

- `dev` — active development
- `main` — stable mirror (same as dev initially)

## Do not

- Re-add a standalone "section K" for assets (inline only).
- Per-reference literature loops for section b (overview of cited work in body sections).
- Mount MCP on the FastAPI app (MCP is its own service).
- Edit plan files unless explicitly asked.

## More detail

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — data flow and component diagram
- [docs/DECISIONS.md](docs/DECISIONS.md) — design choices
- [README.md](README.md) — user-facing setup
