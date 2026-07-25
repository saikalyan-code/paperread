# Architecture

## Data flow

```
PDF upload
    → ingestion/pipeline.py (parse, sections, refs, assets, equations)
    → data/artifacts/{paper_id}/document.json

Background job (service.py)
    → agents/graph.py (parallel section nodes a–j)
    → llm/router.py (LiteLLM → llama.cpp or OpenRouter)
    → report/compiler.py (attach assets, compile Markdown)
    → data/artifacts/{paper_id}/report.md + report.json

Client
    → Web UI (static/) or REST API (main.py) or MCP (mcp/server.py)
```

## Components

### Ingestion (no LLM)

- `docling_parser.py` — Docling PDF → blocks + markdown (default)
- `pdf_parser.py` — dispatches to Docling; PyMuPDF fallback
- `section_mapper.py` — heading heuristics → canonical sections
- `reference_extractor.py` — bibliography + in-text cites; `references_cited_in_sections()` for section b
- `asset_extractor.py` — figures (caption-guided page render PNG), pseudocode
- `equation_extractor.py` — numbered/math blocks

### Agent pipeline

LangGraph fan-out: all section nodes run from `START`, fan-in to `compile`, then `attach_assets_to_sections()` in compiler.

State: `PaperAnalysisState` in `agents/state.py`.

### Ingestion split

- **`paperread-mcp`** — Docling parse (`POST /ingest`), MCP tools; writes `document.json` to shared storage.
- **`paperread`** — delegates ingest to MCP; LangGraph report on `:8000` (`POST /papers/{id}/analyze` after ingest).

- SQLite: `data/paperread.db` — job status/progress
- Files: `uploads/{paper_id}/`, `data/artifacts/{paper_id}/`

### MCP vs API

Both share storage. MCP can upload (path/base64), analyze, poll jobs, fetch reports. HTTP MCP runs as separate container on port 8002.

## Environment variables

See `.env.example`. Critical: `LLAMA_CPP_API_BASE`, `LLM_LIGHT_MODEL`, `LLM_HEAVY_MODEL`, `MCP_PORT`.
