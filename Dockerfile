# Multi-stage: dependency layers (paperread-base, paperread-mcp-base) then app targets.
# Tag bases only: docker compose --profile build-base build
# App rebuilds reuse cached base stages: docker compose build paperread paperread-mcp

FROM python:3.12-slim AS paperread-base

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*

ENV PIP_DEFAULT_TIMEOUT=600

COPY pyproject.toml README.md ./
COPY scripts ./scripts
RUN mkdir -p src/paperread \
    && printf '__version__ = "0.0.0"\n' > src/paperread/__init__.py

RUN pip install --no-cache-dir .


FROM paperread-base AS paperread-mcp-base

RUN apt-get update && apt-get install -y --no-install-recommends \
        libgl1 libglib2.0-0 libsm6 libxcb1 libxext6 libxrender1 \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir "docling>=2.0.0"


FROM paperread-base AS paperread

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
COPY scripts ./scripts

RUN pip install --no-cache-dir --no-deps .

RUN useradd -m appuser \
    && mkdir -p /app/uploads /app/data \
    && chown -R appuser:appuser /app
USER appuser

ENV UPLOAD_DIR=/app/uploads
ENV DATA_DIR=/app/data
ENV HOST=0.0.0.0
ENV PORT=8000
ENV QT_QPA_PLATFORM=offscreen

EXPOSE 8000

CMD ["uvicorn", "paperread.main:app", "--host", "0.0.0.0", "--port", "8000"]


FROM paperread-mcp-base AS paperread-mcp

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
COPY scripts ./scripts

RUN pip install --no-cache-dir --no-deps .

RUN useradd -m appuser \
    && mkdir -p /app/uploads /app/data \
    && chown -R appuser:appuser /app
USER appuser

ENV UPLOAD_DIR=/app/uploads
ENV DATA_DIR=/app/data
ENV HOST=0.0.0.0
ENV PORT=8000
ENV QT_QPA_PLATFORM=offscreen

EXPOSE 8000

CMD ["uvicorn", "paperread.main:app", "--host", "0.0.0.0", "--port", "8000"]
