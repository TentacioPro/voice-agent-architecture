FROM python:3.11.11-slim-bookworm@sha256:081075da77b2b55c23c088251026fb69a7b2bf92471e491ff5fd75c192fd38e5

ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never PYTHONUNBUFFERED=1
WORKDIR /app
RUN pip install --no-cache-dir uv==0.13.5
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY src/ ./src/
# <package version>+<git sha>, from `python -m voice_runtime.studio_platform.release` on a committed tree.
# Staging and production refuse a release that is empty, unknown, or marked .dirty.
ARG VOICE_RUNTIME_RELEASE=
ENV VOICE_RUNTIME_RELEASE=${VOICE_RUNTIME_RELEASE}
RUN useradd --create-home --uid 10001 voiceworker
USER voiceworker
ENTRYPOINT ["/app/.venv/bin/python", "/app/src/voice_runtime/voice/worker.py", "start"]
