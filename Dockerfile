# syntax=docker/dockerfile:1.7
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    NWS_MCP_HOST=0.0.0.0 \
    NWS_MCP_PORT=7412

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY src ./src
COPY server.py ./

RUN pip install --upgrade pip && pip install .

RUN useradd --system --uid 1000 --home-dir /app --shell /usr/sbin/nologin mcp \
    && chown -R mcp:mcp /app
USER mcp

EXPOSE 7412

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fsS -o /dev/null -w '%{http_code}' http://127.0.0.1:7412/mcp | grep -E '^(200|202|400|404|405|406)$' || exit 1

CMD ["python", "server.py"]
