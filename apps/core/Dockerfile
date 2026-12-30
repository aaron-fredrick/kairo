# Core together with the web app. Build from the repository's root:
#   docker build -f apps/core/Dockerfile -t kairo-core .

FROM node:22-alpine AS web
WORKDIR /web
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci
COPY apps/web/ ./
RUN npm run build

FROM python:3.12-slim AS python
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /bin/uv
WORKDIR /app
COPY apps/core/pyproject.toml apps/core/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --extra otel --compile-bytecode

FROM python:3.12-slim
# Renders previews of PDF files.
RUN apt-get update \
    && apt-get install -y --no-install-recommends poppler-utils \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 kairo \
    && install -d -o kairo /data
WORKDIR /app
COPY --from=python /app/.venv ./.venv
COPY apps/core/kairo_core ./kairo_core
COPY apps/core/migrations ./migrations
COPY --from=web /web/dist ./web
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    WEB_DIR=/app/web \
    DATA_DIR=/data \
    DATABASE_URL=sqlite:////data/db/kairo.db
USER kairo
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready')"]
CMD ["python", "-m", "kairo_core"]
