"""
Worker de la cola de trabajos.

Corre en un hilo aparte (iniciado al arrancar FastAPI) que consulta la tabla
`jobs` cada pocos segundos, toma el trabajo pendiente más antiguo, ejecuta el
pipeline completo y envía la notificación de desenlace.

Decisión de arquitectura: un worker in-process (hilo) en vez de Celery/RQ.
Motivo: es lo más simple y no requiere infraestructura extra (ni broker de
mensajes ni proceso aparte) en Railway. Para el volumen esperado (máximo 2
videos por día) es más que suficiente. Si en el futuro crece, se puede migrar
la misma tabla a un worker dedicado sin cambiar el pipeline.
"""

from __future__ import annotations

import logging
import threading
import time

from app import jobs, notifications, pipeline

log = logging.getLogger("worker")

_INTERVALO_SONDEO_SEG = 5
_hilo: threading.Thread | None = None
_detener = threading.Event()


def _bucle() -> None:
    log.info("Worker de la cola iniciado.")
    while not _detener.is_set():
        try:
            job = jobs.tomar_siguiente_pendiente()
            if job is None:
                _detener.wait(_INTERVALO_SONDEO_SEG)
                continue
            log.info("Procesando job %s (%s)", job["id"], job["pdf"])
            resultado = pipeline.ejecutar_pipeline(job)
            try:
                notifications.notificar_job(resultado)
            except Exception:  # nunca dejar que una notificación tumbe el worker
                log.exception("Fallo notificando el job %s", job["id"])
        except Exception:
            log.exception("Error inesperado en el bucle del worker")
            _detener.wait(_INTERVALO_SONDEO_SEG)
    log.info("Worker de la cola detenido.")


def iniciar_worker() -> None:
    """Arranca el hilo del worker (idempotente)."""
    global _hilo
    if _hilo and _hilo.is_alive():
        return
    _detener.clear()
    _hilo = threading.Thread(target=_bucle, name="cola-worker", daemon=True)
    _hilo.start()


def detener_worker() -> None:
    """Señala al worker que termine (para apagado limpio)."""
    _detener.set()
