import asyncio
import json
import random
from pathlib import Path

import logging
import os
import socket
import time

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from pydantic import BaseModel, Field

from logs import setup_logging
from metrics import (NOTE_CONTENT_LENGTH, NOTES_CREATED, NOTES_DELETED, NOTES_NOT_FOUND,
                     NOTES_UPDATED, setup_metrics)

setup_logging()
log = logging.getLogger("notes")

# Конфигурация — только из переменных окружения.
DATABASE_URL = os.environ["DATABASE_URL"]
# Имя контейнера, чтобы видеть, какой экземпляр ответил (пригодится для балансировки).
INSTANCE = socket.gethostname()
APP_VERSION = os.getenv("APP_VERSION", "v1")

async def demo_behavior(request: Request):
    """Fault injection is opt-in, only for tagged synthetic requests in a lab."""
    if os.getenv("SLO_DEMO_ENABLED") != "true" or request.headers.get("X-SLO-Demo") != "1":
        return
    if not request.url.path.startswith("/api/notes"):
        return
    try:
        mode = json.loads(Path("/tmp/notes-demo.json").read_text())
    except (OSError, ValueError):
        return
    await asyncio.sleep(min(max(float(mode.get("delay_seconds", 0)), 0), 2))
    if random.random() < min(max(float(mode.get("error_rate", 0)), 0), 1):
        raise HTTPException(503, "Synthetic SLO demonstration failure")


app = FastAPI(title="Notes", dependencies=[Depends(demo_behavior)])


class NoteIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = ""


def db():
    # Соединение на каждый запрос; при выходе из with — COMMIT (или ROLLBACK при ошибке) и закрытие.
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


def count_notes() -> int:
    with db() as conn:
        return conn.execute("SELECT count(*) AS n FROM notes").fetchone()["n"]


setup_metrics(app, count_notes)


@app.middleware("http")
async def access_log(request: Request, call_next):
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        log.exception("unhandled error", extra={"fields": {"method": request.method, "path": request.url.path}})
        response = JSONResponse({"detail": "Internal server error"}, status_code=500)
    response.headers["X-Instance"] = INSTANCE
    response.headers["X-App-Version"] = APP_VERSION

    status = response.status_code
    level = logging.ERROR if status >= 500 else logging.WARNING if status >= 400 else logging.INFO
    if request.url.path == "/api/health" and status < 400:
        level = logging.DEBUG  # пробы Kubernetes приходят каждые 5 с — не засоряем ими логи
    route = request.scope.get("route")
    log.log(level, f"{request.method} {request.url.path} {status}", extra={"fields": {
        "method": request.method,
        "path": request.url.path,
        "route": route.path if route else request.url.path,  # /api/notes/{note_id} вместо /api/notes/42
        "status": status,
        "duration_ms": round((time.perf_counter() - started) * 1000, 1),
        "client_ip": request.client.host if request.client else None,
    }})
    return response


@app.get("/api/health")
def health():
    with db() as conn:
        conn.execute("SELECT 1")
    return {"status": "ok", "instance": INSTANCE, "version": APP_VERSION}


@app.get("/api/notes")
def list_notes():
    with db() as conn:
        return conn.execute("SELECT * FROM notes ORDER BY id DESC").fetchall()


@app.get("/api/notes/{note_id}")
def get_note(note_id: int):
    with db() as conn:
        note = conn.execute("SELECT * FROM notes WHERE id = %s", (note_id,)).fetchone()
    if note is None:
        NOTES_NOT_FOUND.labels(operation="get").inc()
        raise HTTPException(404, "Note not found")
    return note


@app.post("/api/notes", status_code=201)
def create_note(body: NoteIn):
    with db() as conn:
        note = conn.execute(
            "INSERT INTO notes (title, content) VALUES (%s, %s) RETURNING *",
            (body.title, body.content),
        ).fetchone()
    NOTES_CREATED.inc()
    NOTE_CONTENT_LENGTH.labels(operation="create").observe(len(body.content))
    log.info("note created", extra={"fields": {"note_id": note["id"]}})
    return note


@app.put("/api/notes/{note_id}")
def update_note(note_id: int, body: NoteIn):
    with db() as conn:
        note = conn.execute(
            "UPDATE notes SET title = %s, content = %s, updated_at = now() WHERE id = %s RETURNING *",
            (body.title, body.content, note_id),
        ).fetchone()
    if note is None:
        NOTES_NOT_FOUND.labels(operation="update").inc()
        raise HTTPException(404, "Note not found")
    NOTES_UPDATED.inc()
    NOTE_CONTENT_LENGTH.labels(operation="update").observe(len(body.content))
    log.info("note updated", extra={"fields": {"note_id": note_id}})
    return note


@app.delete("/api/notes/{note_id}", status_code=204)
def delete_note(note_id: int):
    with db() as conn:
        deleted = conn.execute("DELETE FROM notes WHERE id = %s", (note_id,)).rowcount
    if deleted == 0:
        NOTES_NOT_FOUND.labels(operation="delete").inc()
        raise HTTPException(404, "Note not found")
    NOTES_DELETED.inc()
    log.info("note deleted", extra={"fields": {"note_id": note_id}})


@app.get("/api/version")
def version():
    return {
        "version": APP_VERSION,
        "instance": INSTANCE,
        "message": "Notes: canary release" if APP_VERSION == "v2" else "Notes: stable release",
    }
