FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libzbar0 libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml requirements.lock ./
COPY src/ ./src/
RUN pip install --no-cache-dir -r requirements.lock && pip install --no-cache-dir --no-deps .

COPY certs/ ./certs/

RUN addgroup --system app && adduser --system --ingroup app app \
    && chown -R app:app /app
USER app

HEALTHCHECK --interval=30s --timeout=5s --retries=3 --start-period=30s \
  CMD python3 -c "import os,time; age=time.time()-os.path.getmtime('/tmp/worker_healthy'); exit(0 if age<45 else 1)"

CMD ["celery", "-A", "src.workers.tasks", "worker", "--loglevel=info", "-Q", "aadhaar_verification", "--concurrency=4"]
