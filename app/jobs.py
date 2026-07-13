"""
Acceso a datos de la cola de trabajos (tabla `jobs`).

Un "job" representa la generación completa de UN video a partir de un tema de
un PDF. Estados posibles:

  pendiente   → en cola, aún no tomado por el worker
  procesando  → el worker lo está ejecutando (ver `fase` y `progreso`)
  listo       → terminó correctamente (ver `video_final_path`)
  error       → falló (ver `error`)

El worker (app/worker.py) consume esta cola en un hilo aparte.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from app.config import settings
from app.db import get_conn

_CAMPOS = (
    "id", "pdf", "tema_id", "titulo", "estado", "fase", "progreso", "modo",
    "guion_path", "audio_path", "video_avatar_path", "video_final_path",
    "notificar_email", "error", "created_at", "updated_at",
)


def _ahora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def crear_job(
    pdf: str,
    tema_id: str | None = None,
    titulo: str | None = None,
    modo: str = "real",
    notificar_email: str | None = None,
) -> str:
    """Encola un nuevo trabajo y devuelve su ID."""
    job_id = uuid.uuid4().hex[:12]
    ahora = _ahora()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO jobs (id, pdf, tema_id, titulo, estado, fase, progreso,
                              modo, notificar_email, created_at, updated_at)
            VALUES (?, ?, ?, ?, 'pendiente', 'En cola', 0, ?, ?, ?, ?)
            """,
            (job_id, pdf, tema_id, titulo, modo, notificar_email, ahora, ahora),
        )
    return job_id


def actualizar_job(job_id: str, **campos) -> None:
    """Actualiza campos arbitrarios de un job (siempre refresca updated_at)."""
    campos = {k: v for k, v in campos.items() if k in _CAMPOS}
    if not campos:
        return
    campos["updated_at"] = _ahora()
    asignaciones = ", ".join(f"{k} = ?" for k in campos)
    with get_conn() as conn:
        conn.execute(
            f"UPDATE jobs SET {asignaciones} WHERE id = ?",
            (*campos.values(), job_id),
        )


def obtener_job(job_id: str) -> dict | None:
    with get_conn() as conn:
        fila = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return dict(fila) if fila else None


def listar_jobs(limite: int = 50) -> list[dict]:
    with get_conn() as conn:
        filas = conn.execute(
            "SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limite,)
        ).fetchall()
        return [dict(f) for f in filas]


def tomar_siguiente_pendiente() -> dict | None:
    """
    Toma atómicamente el job pendiente más antiguo y lo marca 'procesando'.
    Devuelve el job tomado, o None si no hay pendientes. Seguro entre hilos
    gracias a la transacción IMMEDIATE.
    """
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE;")
        fila = conn.execute(
            "SELECT * FROM jobs WHERE estado = 'pendiente' ORDER BY created_at ASC LIMIT 1"
        ).fetchone()
        if fila is None:
            return None
        conn.execute(
            "UPDATE jobs SET estado = 'procesando', fase = 'Iniciando', updated_at = ? WHERE id = ?",
            (_ahora(), fila["id"]),
        )
        return dict(fila)


def contar_por_estado() -> dict:
    with get_conn() as conn:
        filas = conn.execute(
            "SELECT estado, COUNT(*) AS n FROM jobs GROUP BY estado"
        ).fetchall()
        return {f["estado"]: f["n"] for f in filas}


def videos_encolados_hoy() -> int:
    """
    Cuenta los trabajos creados hoy que cuentan para la cuota diaria
    (todos menos los que terminaron en error). Un video = un trabajo.
    """
    hoy = date.today().isoformat()
    with get_conn() as conn:
        fila = conn.execute(
            "SELECT COUNT(*) AS n FROM jobs "
            "WHERE substr(created_at, 1, 10) = ? AND estado != 'error'",
            (hoy,),
        ).fetchone()
        return fila["n"]


def cupo_disponible_hoy() -> int:
    """Cuántos videos más se pueden encolar hoy (máx. MAX_VIDEOS_POR_SESION)."""
    return max(0, settings.MAX_VIDEOS_POR_SESION - videos_encolados_hoy())
