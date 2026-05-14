# syntax=docker/dockerfile:1.7
FROM node:20-slim AS web-build

WORKDIR /web

COPY web/package.json web/package-lock.json* ./
RUN npm install

COPY web/ ./
RUN npm run build

FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    NWS_MCP_HOST=0.0.0.0 \
    NWS_MCP_PORT=9595

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY src ./src
COPY server.py ./
COPY --from=web-build /web/dist ./web/dist

RUN pip install --upgrade pip && pip install .

RUN useradd --system --uid 1000 --home-dir /app --shell /usr/sbin/nologin mcp \
    && chown -R mcp:mcp /app
USER mcp

EXPOSE 9595

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fsS -o /dev/null -w '%{http_code}' http://127.0.0.1:9595/mcp | grep -E '^(200|202|400|404|405|406)$' || exit 1

CMD ["python", "server.py"]
