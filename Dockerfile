# Cloud Run service image. Small base, no model weights — this service orchestrates
# Vertex; it does not run BirdNET itself (that's the separate model container).
FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

# Cloud Run sets $PORT; default 8080 for local.
ENV PORT=8080
CMD exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT}
