FROM python:3.12-slim-trixie AS base
# PrusaSlicer runs headless through its CLI. libgl/libglu/libxrender/libxext are needed by the
# OpenCascade wheels. DejaVu gives the PDF export full Unicode text.
RUN apt-get update \
 && apt-get install -y --no-install-recommends prusa-slicer fonts-dejavu-core libgl1 libglu1-mesa libxrender1 libxext6 \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
ENV DATA_DIR=/data PYTHONUNBUFFERED=1
EXPOSE 8000

# Production: the app only, as a non-root user, one worker (rate limits live in memory).
FROM base AS prod
RUN useradd --system --uid 10001 --home-dir /tmp printready && mkdir -p /data && chown printready /data
COPY app ./app
ENV HOME=/tmp
USER printready
VOLUME /data
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-server-header"]

# Development (the default, last stage): dev dependencies and tests; compose mounts the source.
FROM base AS dev
COPY requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY app ./app
COPY tests ./tests
VOLUME /data
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
