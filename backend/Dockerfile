FROM python:3.12-slim

ARG APP_VERSION=v1
ENV APP_VERSION=$APP_VERSION SERVICE_VERSION=$APP_VERSION
LABEL org.opencontainers.image.version=$APP_VERSION

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY main.py logs.py metrics.py migrate.py schema.sql ./

ENV PORT=8000 \
    PROMETHEUS_DISABLE_CREATED_SERIES=True \
    METRICS_PORT=9100
EXPOSE 8000 9100
# exec — чтобы uvicorn стал PID 1 и сам получал SIGTERM для корректного завершения.
CMD exec uvicorn main:app --host 0.0.0.0 --port $PORT
