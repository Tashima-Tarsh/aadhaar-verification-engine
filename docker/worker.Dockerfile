FROM python:3.11-slim AS builder
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends build-essential && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml ./
COPY src/ ./src/
RUN pip install --no-cache-dir .

FROM python:3.11-slim
RUN useradd --create-home --uid 10001 appuser
WORKDIR /app
COPY --from=builder /usr/local/lib/python3.11/site-packages /usr/local/lib/python3.11/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin
COPY src/ ./src/
COPY certs/ ./certs/
ENV PYTHONPATH=/app PYTHONUNBUFFERED=1
USER appuser
HEALTHCHECK --interval=30s --timeout=5s --retries=3 --start-period=30s CMD python3 -c "import os,time; age=time.time()-os.path.getmtime('/tmp/worker_healthy'); raise SystemExit(0 if age<45 else 1)"
CMD ["celery", "-A", "src.workers.tasks", "worker", "--loglevel=info", "-Q", "aadhaar_verification,aadhaar_webhook", "--concurrency=4"]
