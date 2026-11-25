FROM python:3.12-slim-trixie
# PrusaSlicer runs headless through its CLI. libgl/libglu/libxrender/libxext are needed by the
# OpenCascade wheels. DejaVu gives the PDF export full Unicode text.
RUN apt-get update \
 && apt-get install -y --no-install-recommends prusa-slicer fonts-dejavu-core libgl1 libglu1-mesa libxrender1 libxext6 \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY requirements.txt requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY app ./app
COPY tests ./tests
ENV DATA_DIR=/data PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
