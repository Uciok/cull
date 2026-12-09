# syntax=docker/dockerfile:1
# One image for api, worker and migrations (ADR 0007). No models, no photos inside.

FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS build
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=0
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-editable

FROM python:3.12-slim-bookworm
# exiftool: capture time + orientation; EGL/GLES/GL/glib: loaded by MediaPipe and OpenCV
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libimage-exiftool-perl libegl1 libgles2 libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 cull
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY alembic.ini ./
COPY migrations ./migrations
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1
USER cull
EXPOSE 8000
CMD ["uvicorn", "cull.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
