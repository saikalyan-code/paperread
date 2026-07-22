FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY src ./src
COPY scripts ./scripts

RUN pip install --no-cache-dir \
        "litellm==1.93.0" \
        "mcp==1.28.1" \
    && pip install --no-cache-dir .

RUN useradd -m appuser
RUN mkdir -p /app/uploads /app/data && chown -R appuser:appuser /app
USER appuser

ENV UPLOAD_DIR=/app/uploads
ENV DATA_DIR=/app/data
ENV HOST=0.0.0.0
ENV PORT=8000

EXPOSE 8000

CMD ["uvicorn", "paperread.main:app", "--host", "0.0.0.0", "--port", "8000"]
