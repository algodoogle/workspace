# --- 1. build the SvelteKit PWA ------------------------------------------------------
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json* ./
RUN if [ -f package-lock.json ]; then npm ci; else npm install; fi
COPY frontend/ ./
RUN npm run build

# --- 2. python runtime --------------------------------------------------------------------
FROM python:3.12-slim
# Set by the GitHub Actions build (the commit SHA); shown in Settings > Version.
ARG APP_VERSION=local
ENV APP_VERSION=${APP_VERSION} \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    DATA_DIR=/data \
    FRONTEND_DIR=/app/frontend \
    PORT=8080

WORKDIR /app
COPY backend/pyproject.toml ./
RUN pip install --no-cache-dir \
      "fastapi>=0.115" "uvicorn[standard]>=0.30" "sqlalchemy>=2.0" "alembic>=1.13" \
      "pydantic-settings>=2.4" "mcp>=2.3,<3" "sse-starlette>=2.1" tzdata \
      "anthropic>=1.17,<2"

COPY backend/app ./app
COPY backend/alembic ./alembic
COPY backend/alembic.ini ./
COPY --from=web /web/build ./frontend

COPY docker/entrypoint.sh /entrypoint.sh

# Unraid convention: the app runs as nobody:users (99:100, override with PUID/PGID).
# The entrypoint starts as root only to make /data writable, then drops to that user.
RUN mkdir -p /data && chown -R 99:100 /data
VOLUME ["/data"]
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,os; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8080\")}/healthz', timeout=4)"

ENTRYPOINT ["/bin/sh", "/entrypoint.sh"]
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
