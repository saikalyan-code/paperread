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

- `grobid_parser.py` / `grobid_client.py` — GROBID TEI full text (default)
- `pdf_parser.py` — dispatches to GROBID; PyMuPDF fallback + pymupdf4llm markdown
- `section_mapper.py` — heading heuristics → canonical sections
- `reference_extractor.py` — bibliography + in-text cites; `references_cited_in_sections()` for section b
- `asset_extractor.py` — figures (caption-guided page render PNG), pseudocode
- `equation_extractor.py` — numbered/math blocks

### Agent pipeline

LangGraph fan-out: all section nodes run from `START`, fan-in to `compile`, then `attach_assets_to_sections()` in compiler.

State: `PaperAnalysisState` in `agents/state.py`.

### External services

- **GROBID** — optional separate stack (`deploy/grobid/docker-compose.yml`); PaperRead calls it via `GROBID_URL`. MCP exposes parse/ingest tools alongside upload/analyze.

- SQLite: `data/paperread.db` — job status/progress
- Files: `uploads/{paper_id}/`, `data/artifacts/{paper_id}/`

### MCP vs API

Both share storage. MCP can upload (path/base64), analyze, poll jobs, fetch reports. HTTP MCP runs as separate container on port 8002.

## Environment variables

See `.env.example`. Critical: `LLAMA_CPP_API_BASE`, `LLM_LIGHT_MODEL`, `LLM_HEAVY_MODEL`, `MCP_PORT`.
