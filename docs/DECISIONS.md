# Design decisions

Record of intentional choices — avoid reversing without discussion.

| Decision | Rationale |
|----------|-----------|
| llama.cpp + Gemma 4 E2B for local inference | CPU-friendly, GGUF, OpenAI-compatible `/v1` API |
| Same local model for light + heavy (default) | Local test without API keys |
| Separate MCP Docker service | Isolate agent tools from API/Web UI; port 8002 |
| Custom PyMuPDF ingestion | Control over assets/equations; no hidden LLM in parse step |
| Section b = prior work overview | Only studies cited in intro/background/methods — not every bibliography entry |
| Assets inline in sections | No standalone section K in reports |
| SQLite + file artifacts | Simple local/cloud deploy; no Redis in v1 |
| Docker-first docs | User may not install Python locally |
| In-process async jobs | Sufficient for single-user; upgrade to queue later if needed |

## Future (not implemented)

- S3 storage backend (`STORAGE_BACKEND=s3`)
- OCR backend for scanned PDFs
- Redis/Celery job queue
- OpenRouter required for production-quality heavy sections
