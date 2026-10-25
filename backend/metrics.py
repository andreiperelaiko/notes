"""Метрики приложения в формате Prometheus / OpenMetrics (pull-модель).

Что отдаётся на http://<pod>:$METRICS_PORT/metrics:
- рантайм Python — стандартные коллекторы prometheus_client: process_* (CPU, память, файловые
  дескрипторы, время старта) и python_gc_*, python_info;
- HTTP-фреймворк — prometheus-fastapi-instrumentator: http_requests_total,
  http_request_duration_seconds и др. по каждому эндпоинту;
- бизнес-метрики сервиса заметок — объявлены ниже.

Метрики слушают отдельный порт (по умолчанию 9100): nginx его наружу не проксирует,
поэтому /metrics доступен только изнутри кластера — системе мониторинга.
"""
import math
import os
from typing import Callable

from fastapi import FastAPI
from prometheus_client import Counter, Gauge, Histogram, start_http_server
from prometheus_fastapi_instrumentator import Instrumentator

METRICS_PORT = int(os.environ.get("METRICS_PORT", "9100"))

# --- Бизнес-метрики (Counter получает суффикс _total автоматически) ---
NOTES_CREATED = Counter("notes_created", "Сколько заметок создано")
NOTES_UPDATED = Counter("notes_updated", "Сколько раз заметки изменяли")
NOTES_DELETED = Counter("notes_deleted", "Сколько заметок удалено")
NOTES_NOT_FOUND = Counter(
    "notes_not_found", "Обращения к несуществующей заметке", ["operation"]
)
NOTE_CONTENT_LENGTH = Histogram(
    "note_content_length_chars",
    "Длина текста заметки при сохранении, символов",
    ["operation"],
    buckets=(0, 50, 100, 250, 500, 1000, 5000, 20000),
)
NOTES_STORED = Gauge("notes_stored", "Сколько заметок сейчас хранится в БД")

# Заранее создаём серии с метками, чтобы они были видны с нулём ещё до первого события.
for _op in ("get", "update", "delete"):
    NOTES_NOT_FOUND.labels(operation=_op)
for _op in ("create", "update"):
    NOTE_CONTENT_LENGTH.labels(operation=_op)


def setup_metrics(app: FastAPI, count_notes: Callable[[], int]) -> None:
    # Метрики фреймворка: middleware считает запросы и время ответа по каждому эндпоинту.
    # Пробы Kubernetes (/api/health) не считаем — они искажали бы статистику.
    Instrumentator(excluded_handlers=["/api/health"]).instrument(app)

    # notes_stored вычисляется в момент опроса: SELECT count(*) при каждом скрейпе.
    def safe_count() -> float:
        try:
            return float(count_notes())
        except Exception:
            return math.nan  # БД недоступна — отдаём NaN, а не роняем весь /metrics

    NOTES_STORED.set_function(safe_count)

    # Отдельный HTTP-сервер только для /metrics.
    start_http_server(METRICS_PORT)
