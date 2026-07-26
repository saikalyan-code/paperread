from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # llama.cpp server (OpenAI-compatible) for local inference
    llama_cpp_api_base: str = "http://llama-cpp:8080/v1"
    llama_cpp_api_key: str = "EMPTY"
    llama_cpp_hf_repo: str = "ggml-org/gemma-4-E2B-it-GGUF"
    llama_cpp_model: str = "gemma-4-E2B-it"

    openrouter_api_key: str = ""
    openai_api_key: str = ""

    llm_light_model: str = "openai/gemma-4-E2B-it"
    llm_heavy_model: str = "openai/gemma-4-E2B-it"
    llm_fallback_to_heavy: bool = False

    storage_backend: str = "local"
    upload_dir: Path = Path("uploads")
    data_dir: Path = Path("data")
    database_url: str = "sqlite+aiosqlite:///data/paperread.db"

    host: str = "0.0.0.0"
    port: int = 8000
    mcp_host: str = "0.0.0.0"
    mcp_port: int = 8002
    max_pdf_pages: int = 100
    job_concurrency: int = 1

    # Ingestion: local (Docling in this process) or mcp (delegate to paperread-mcp)
    ingestion_mode: str = "local"
    mcp_service_url: str = "http://paperread-mcp:8002"
    mcp_ingest_timeout: float = 600.0
    paperread_api_url: str = "http://paperread:8000"

    # PDF text/structure: docling (default) or pymupdf (local heuristic)
    pdf_parser_backend: str = "docling"
    docling_do_ocr: bool = False
    docling_fallback_pymupdf: bool = True

    # Figure crops: heuristic (PyMuPDF/pdfplumber) or pymupdf4llm layout pictures
    figure_bbox_backend: str = "heuristic"
    # Overview figures only (1–2 when present in front matter; cap via MAX_OVERVIEW_FIGURES)
    max_overview_figures: int = 2
    # LLM classifies overview vs results from figure captions (local llama.cpp by default)
    overview_figure_use_llm: bool = True

    # Results agent (section g): cap LLM calls for local inference
    max_result_agent_units: int = 8
    max_result_agent_loops: int = 1

    # When false, upload jobs stop after Docling ingestion (no local LLM report).
    run_report_after_ingest: bool = False
    summarize_pdf_sections: bool = True
    reading_note_web_search: bool = True

    report_pipeline: str = "section"
    staging_batch_max_tokens: int = 3500
    staging_max_tool_turns: int = 2
    keep_report_staging: bool = False

    # LLM context budget (match llama-server -c / slot size; default fits 4096 ctx)
    llm_max_context_tokens: int = 4096
    llm_max_output_tokens: int = 2048


settings = Settings()
