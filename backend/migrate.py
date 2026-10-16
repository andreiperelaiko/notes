# Разовый админ-процесс: создаёт схему БД. Запуск: python migrate.py
import logging
import os
from pathlib import Path

import psycopg

from logs import setup_logging

setup_logging()

schema = (Path(__file__).parent / "schema.sql").read_text()
with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
    conn.execute(schema)
logging.getLogger("migrate").info("schema is up to date")
