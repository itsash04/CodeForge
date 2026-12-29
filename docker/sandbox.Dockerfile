FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir pytest==8.3.5 ruff==0.11.0

WORKDIR /workspace
ENTRYPOINT []
