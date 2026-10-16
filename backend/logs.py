"""JSON-логи в stdout: одна строка — одно событие (фактор XI).

Поля каждой записи: timestamp, level, message, service.name, service.version, logger
и дополнительные поля события (method, path, status, duration_ms, note_id, ...).
"""
import json
import logging
import os
import socket
import sys
from datetime import datetime, timezone

SERVICE_NAME = os.environ.get("SERVICE_NAME", "notes-backend")
SERVICE_VERSION = os.environ.get("SERVICE_VERSION", "dev")
HOST_NAME = socket.gethostname()  # в Kubernetes это имя пода


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(),
            "message": record.getMessage(),
            "service.name": SERVICE_NAME,
            "service.version": SERVICE_VERSION,
            "host.name": HOST_NAME,
            "logger": record.name,
        }
        # Поля события передаются так: log.info("...", extra={"fields": {...}})
        entry.update(getattr(record, "fields", {}))
        if record.exc_info:
            entry["error.type"] = record.exc_info[0].__name__
            entry["error.stack"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False, default=str)


def setup_logging() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(os.environ.get("LOG_LEVEL", "INFO").upper())
    # Служебные сообщения uvicorn идут через наш JSON-обработчик,
    # а его текстовый access-лог отключаем: свой access-лог пишет middleware в main.py.
    for name in ("uvicorn", "uvicorn.error"):
        logging.getLogger(name).handlers = []
        logging.getLogger(name).propagate = True
    logging.getLogger("uvicorn.access").disabled = True
