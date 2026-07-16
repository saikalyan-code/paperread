# Copilot instructions

Read [AGENTS.md](../AGENTS.md) before making changes.

- Stack: Python, FastAPI, LangGraph, LiteLLM, PyMuPDF, Docker
- Run via `docker compose`; do not assume local pip install
- MCP is a separate service on port 8002 — not mounted on FastAPI
- Report has sections a–j; assets go inline, not a separate section
- Section b summarizes prior work cited in intro/background/methods only
- Never commit `.env`, `uploads/`, or `data/`
