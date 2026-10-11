# Claim triage API / worker image (CPU). GPU model servers (PaddleOCR-VL, vLLM) run as separate services.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DATA_DIR=/data

# libgl/libglib for OpenCV + ONNX Runtime; exiftool for photo metadata forensics (CL-FR-40)
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libimage-exiftool-perl curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv
COPY pyproject.toml alembic.ini ./
COPY app ./app
COPY migrations ./migrations
RUN pip install --upgrade pip && pip install ".[temporal]"
# warm the PP-OCRv6 ONNX models into the image so containers start offline
RUN python -c "from rapidocr import RapidOCR; RapidOCR()" > /dev/null 2>&1 || true

RUN useradd --create-home --uid 10001 claims && mkdir -p /data && chown -R claims /data /srv
USER claims
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s CMD curl -fsS http://localhost:8000/api/v1/health || exit 1
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--proxy-headers"]
