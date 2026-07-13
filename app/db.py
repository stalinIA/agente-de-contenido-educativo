"""
Capa de persistencia con SQLite.

Se eligió SQLite (y no Redis) por ser la opción MÁS SIMPLE y sin infraestructura
adicional: no requiere un servicio aparte en Railway, solo un volumen montado
para conservar los datos entre despliegues. Guarda dos cosas:

  1. `jobs`  — la cola de trabajos de generación de video (asíncrona).
  2. `trends` — los hallazgos del módulo de investigación de tendencias.

Se abre una conexión por operación (con modo WAL) para ser seguro entre hilos:
el worker de la cola corre en un hilo distinto al de las peticiones HTTP.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from app.config import settings

DB_PATH: Path = settings.DIR_DATOS / "app.db"


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    """Abre una conexión SQLite con filas tipo dict y modo WAL."""
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    """Crea las tablas si no existen. Idempotente: seguro llamarla al arrancar."""
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                id                  TEXT PRIMARY KEY,
                pdf                 TEXT NOT NULL,
                tema_id             TEXT,
                titulo              TEXT,
                estado              TEXT NOT NULL DEFAULT 'pendiente',
                fase                TEXT,
                progreso            INTEGER NOT NULL DEFAULT 0,
                modo                TEXT NOT NULL DEFAULT 'real',
                guion_path          TEXT,
                audio_path          TEXT,
                video_avatar_path   TEXT,
                video_final_path    TEXT,
                notificar_email     TEXT,
                error               TEXT,
                created_at          TEXT NOT NULL,
                updated_at          TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_jobs_estado ON jobs(estado);

            CREATE TABLE IF NOT EXISTS trends (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                fuente        TEXT NOT NULL,
                pais          TEXT,
                termino       TEXT,
                titulo        TEXT NOT NULL,
                valor         REAL,
                url           TEXT,
                capturado_at  TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_trends_capturado ON trends(capturado_at);
            """
        )
