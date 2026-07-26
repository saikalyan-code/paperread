# PaperRead

Agentic PDF research paper analysis system. Upload a PDF, get a structured report covering introduction, literature review, research gap, methods, datasets, experiments, results, new metrics, conclusion, limitations, and extracted assets.

> **For AI agents / cloud coding tools:** see [AGENTS.md](AGENTS.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/DECISIONS.md](docs/DECISIONS.md).

## Features

- PDF ingestion with section detection, reference parsing, figure/table extraction, and equation detection
- Multi-agent LangGraph pipeline with sections **a–k**
- Provider-agnostic LLM routing via LiteLLM (llama.cpp + Gemma 4 E2B local default; OpenRouter optional)
- FastAPI REST API + Web UI; **separate MCP service** (HTTP port 8002, stdio via Docker)
- **Docker-only deployment** — no local Python/pip install required

---

## Quick Start — local test (llama.cpp + Gemma 4 E2B, no API key)

**Requirements:** Docker, Docker Compose (~4GB RAM for E2B Q4).

**First time (or after changing `pyproject.toml` deps)** — pre-build dependency images (Docling/PyTorch on MCP is slow; this runs once):

```bash
docker compose --profile build-base build
# Windows: .\scripts\build-docker-bases.ps1
```

Day-to-day app rebuilds only copy `src/` and `pip install --no-deps .` (~seconds):

```bash
cp .env.example .env
docker compose --profile local-llm up --build
```

Open **http://localhost:8000/** — upload a PDF and wait for the report.

First run downloads `ggml-org/gemma-4-E2B-it-GGUF` into the `llama_cpp_models` volume. Both light and heavy sections use the same local model.

### PaperRead only (llama.cpp already running on host)

```bash
# Terminal 1:
# llama-server -hf ggml-org/gemma-4-E2B-it-GGUF --host 0.0.0.0 --port 8080
# .env: LLAMA_CPP_API_BASE=http://host.docker.internal:8080/v1
docker compose up --build
```

---

## Quick Start — API only (no GPU)

```bash
cp .env.example .env
# Uncomment OPENROUTER_API_KEY + LLM_HEAVY_MODEL in .env
docker compose up --build
```

Upload a PDF at **http://localhost:8000/** or via `POST /papers/upload`, then poll `GET /jobs/{job_id}` until `status=completed`.

### OpenRouter for all tasks (no llama.cpp)

If you skip the `local-llm` profile, set both models to OpenRouter:

```env
LLM_LIGHT_MODEL=openrouter/meta-llama/llama-3.2-3b-instruct
LLM_HEAVY_MODEL=openrouter/anthropic/claude-3.5-sonnet
OPENROUTER_API_KEY=sk-or-v1-...
LLM_FALLBACK_TO_HEAVY=true
# Leave LLAMA_CPP_API_BASE unset or point both models to OpenRouter
```

---

## Web UI

Open **http://localhost:8000/** after starting the service:

1. Choose a PDF and click **Analyze Paper**
2. Watch job progress
3. View the rendered report when complete (Markdown download available)

API docs remain at http://localhost:8000/docs

## API

| Method | Path | Description |
|--------|------|-------------|
| POST | `/papers/upload` | Upload PDF, start analysis |
| GET | `/jobs/{job_id}` | Poll job status |
| GET | `/papers/{paper_id}/report?format=markdown\|json` | Fetch report |
| GET | `/papers/{paper_id}/assets/{name}` | Download extracted asset |
| GET | `/papers/{paper_id}/document` | Parsed structured document JSON |
| GET | `/health` | Health check |

**MCP service** (separate container, port **8002**): Streamable HTTP at `http://localhost:8002/mcp`

---

## MCP (Cursor) — separate service

`docker compose up` starts **paperread-mcp** on port **8002** (shares `uploads/` and `data/` with the API).

Copy [`mcp-config.example.json`](mcp-config.example.json) into Cursor MCP settings:

```json
{
  "mcpServers": {
    "paperread": {
      "url": "http://localhost:8002/mcp"
    }
  }
}
```

**Tools:** `upload_paper`, `upload_paper_base64`, `analyze_paper`, `get_report`, `get_section`, `list_references`, `extract_assets`, `get_job_status`

**Resources:** `paper://{paper_id}/document`, `paper://{paper_id}/report.md`

---

## Report Sections

| ID | Section |
|----|---------|
| a | Brief introduction |
| b | Prior work overview (studies cited in intro/background/methods) |
| c | Research gap addressed |
| d | Proposed method with equation explanations |
| e | Datasets overview |
| f | Experiments overview |
| g | Results and evaluation metrics |
| h | New metrics / benchmarks (if any) |
| i | Conclusion |
| j | Limitations and open issues (critical analysis) |

Figures, tables, and pseudocode extracted from the PDF are embedded **inside the relevant sections above** (not a separate section).

---

## LLM Configuration

Set in `.env`:

```env
LLAMA_CPP_API_BASE=http://llama-cpp:8080/v1
LLM_LIGHT_MODEL=openai/gemma-4-E2B-it
LLM_HEAVY_MODEL=openai/gemma-4-E2B-it
LLM_FALLBACK_TO_HEAVY=false
```

Heavy tasks (b, c, d, h, j) use `LLM_HEAVY_MODEL`. Light tasks use `LLM_LIGHT_MODEL`. If the light model fails and `LLM_FALLBACK_TO_HEAVY=true`, heavy model is used automatically.

---

## Smoke Test (Docker)

```bash
# Bases must exist first (see Quick Start)
docker compose up --build -d
docker compose exec paperread python scripts/smoke_test.py
```

---

## Free Cloud Deploy (later)

The included `Dockerfile` works on Render, Fly.io, or Railway free tiers:

1. Push repo to GitHub
2. Connect to Render/Fly/Railway
3. Set env vars from `.env.example`
4. Mount persistent disk for `/app/uploads` and `/app/data`
5. Point `OPENROUTER_API_KEY` at your API key (simplest — no local llama.cpp on free tier)

---

## Project Layout

```
src/paperread/
  ingestion/    # PDF parsing pipeline
  llm/          # LiteLLM router + prompts
  agents/       # LangGraph section workers
  report/       # Markdown compiler
  mcp/          # MCP tools
  main.py       # FastAPI app
```

---

## License

MIT
