# Dependencies

Runtime packages live in `pyproject.toml`. When adding one, append a section below using the template and update this file in the same change.

## Template (new package)

```markdown
### package-name

**Why:** One line vs stdlib / existing project deps.
**Modules:** `module.path`

- `Symbol` — what it does in PaperRead
```

---

## Web API & UI

### fastapi

**Why:** Async REST + file upload; stdlib `http.server` lacks routing, validation, and multipart handling.
**Modules:** `main.py`

- `FastAPI` — app instance, lifespan, routes
- `File`, `UploadFile` — PDF upload endpoint
- `HTTPException`, `Query` — errors and query params
- `FileResponse`, `StaticFiles` — Web UI and asset downloads

### uvicorn

**Why:** ASGI server for FastAPI; stdlib has no ASGI runtime.
**Modules:** `Dockerfile` (API), `mcp/server.py` (MCP HTTP)

- `uvicorn.run` — serve `paperread.main:app` and MCP streamable HTTP app

### python-multipart

**Why:** Required by FastAPI/Starlette for `multipart/form-data` uploads; not in stdlib.
**Modules:** (transitive via FastAPI upload routes in `main.py`)

- Used implicitly by `UploadFile` / `File(...)` on `POST /papers/upload`

---

## Config & schemas

### pydantic

**Why:** Validated request/response and document models; stdlib `dataclasses` lacks JSON schema and coercion.
**Modules:** `models/schemas.py`

- `BaseModel` — job, document, report, and API DTOs
- `Field` — defaults and metadata on model fields

### pydantic-settings

**Why:** Typed env/config loading; stdlib `os.environ` has no validation or `.env` file support.
**Modules:** `config.py`

- `BaseSettings` — app settings from environment
- `SettingsConfigDict` — `.env` file and prefix options

---

## PDF ingestion

### pymupdf (import `fitz`)

**Why:** Fast PDF text/layout/image access; stdlib has no PDF support; chosen over pdfminer for speed and pixmap export.
**Modules:** `ingestion/pdf_parser.py`, `ingestion/asset_extractor.py`

- `fitz.open` — open PDF for page iteration
- `page.get_text("dict")` — structured text blocks with font size and bbox
- `page.get_images` — enumerate embedded images
- `fitz.Pixmap` — rasterize images to PNG assets
- `fitz.csRGB` — convert CMYK/other colorspaces for PNG export

### pymupdf4llm

**Why:** Markdown export tuned for LLM context; layout `picture` regions exported as PNGs for figures.
**Modules:** `ingestion/pdf_parser.py`, `ingestion/pymupdf4llm_figures.py`

- `to_markdown` — page-limited markdown sidecar for agent prompts
- `to_markdown(..., write_images=True, image_path=...)` — layout picture clips on caption pages (`FIGURE_BBOX_BACKEND=pymupdf4llm`)

### pdfplumber

**Why:** Page-object bounding boxes (images, lines, rects, curves) for figure crops; PyMuPDF renders clips. Text stays in `fitz` blocks for overlap filtering.
**Modules:** `ingestion/asset_extractor.py`

- `pdfplumber.open` — second pass on the PDF for geometry only
- `page.within_bbox` — restrict objects to the caption search band
- `page.images` / `page.rects` / `page.lines` / `page.curves` — union non-text visuals into a tight clip rect

Used when `FIGURE_BBOX_BACKEND=heuristic`.

---

## LLM & agents

### litellm

**Why:** Single `completion` API across llama.cpp, OpenAI, and OpenRouter; stdlib `urllib` would duplicate provider adapters.
**Modules:** `llm/router.py`

- `litellm.completion` — chat completion with model name from config

### langgraph

**Why:** Explicit section pipeline (fan-out/fan-in, progress hooks); raw asyncio task groups lack graph state and checkpoint patterns.
**Modules:** `agents/graph.py`

- `StateGraph` — build analysis graph over `PaperAnalysisState`
- `START`, `END` — graph entry/exit markers
- `graph.compile().invoke` — run section nodes then compile

### langchain-core

**Why:** Transitive dependency of LangGraph; pinned in `pyproject.toml` for reproducible installs.
**Modules:** (no direct imports in `src/paperread/`)

---

## MCP service

### mcp

**Why:** Standard MCP tool protocol and HTTP transport; hand-rolling JSON-RPC tool servers is out of scope.
**Modules:** `mcp/server.py`

- `FastMCP` — MCP server, tool registration, stdio/HTTP runners
- `mcp.run` — stdio entry (`paperread-mcp`)
- `mcp.streamable_http_app` — HTTP entry on `:8002`
- `@mcp.tool()` — expose upload, status, and report tools

---

## Storage

### aiosqlite

**Why:** Async SQLite for job status without blocking the event loop; stdlib `sqlite3` is sync-only.
**Modules:** `storage/db.py`

- `aiosqlite.connect` — async connection context manager
- `execute`, `commit`, `fetchone`, `fetchall` — job CRUD and progress JSON

---

## Scripts & dev

### httpx

**Why:** Sync HTTP client for smoke tests; stdlib `urllib` is verbose for multipart upload + polling.
**Modules:** `scripts/smoke_test.py`

- `httpx.Client` — upload PDF and poll job/report endpoints

### pytest / pytest-asyncio

**Why:** Test runner and async test support; stdlib `unittest` lacks asyncio fixtures used by storage/API tests.
**Modules:** `tests/`

- `@pytest.mark.asyncio` — async test functions
- standard `pytest` discovery and assertions
