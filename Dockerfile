FROM python:3.11-slim

WORKDIR /app

# System deps for lxml/bs4 parsing
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV PYTHONUNBUFFERED=1
ENV DB_PATH=/app/data/marketpulse.db
ENV PENDING_DIR=/app/data/pending

RUN mkdir -p /app/data/pending /app/data/logs

# Default: serve the webhook/approval API. Override CMD to run
# `python -m src.run --trigger manual` for a one-shot pipeline run instead.
EXPOSE 8000
CMD ["uvicorn", "src.webhook_server:app", "--host", "0.0.0.0", "--port", "8000"]
