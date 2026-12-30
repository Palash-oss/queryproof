FROM node:24-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim
WORKDIR /app/backend
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY backend/ ./
RUN uv sync --frozen --no-dev
COPY --from=web /web/dist /app/web

RUN useradd --create-home app && mkdir /data && chown app /data
USER app
ENV QUERYPROOF_DATA_DIR=/data QUERYPROOF_WEB_DIR=/app/web PORT=8000
EXPOSE 8000
CMD ["sh", "-c", "exec .venv/bin/uvicorn queryproof.api:app --host 0.0.0.0 --port $PORT"]
