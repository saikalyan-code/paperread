from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # vLLM (OpenAI-compatible) for local light tasks
    vllm_api_base: str = "http://vllm:8000/v1"
    vllm_api_key: str = "EMPTY"
    vllm_model: str = "meta-llama/Llama-3.2-3B-Instruct"

    # Legacy Ollama (optional fallback)
    ollama_base_url: str = ""

    openrouter_api_key: str = ""
    openai_api_key: str = ""

    llm_light_model: str = "openai/meta-llama/Llama-3.2-3B-Instruct"
    llm_heavy_model: str = "openai/meta-llama/Llama-3.2-3B-Instruct"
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


settings = Settings()
