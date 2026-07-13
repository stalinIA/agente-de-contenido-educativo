"""
Planificador de tareas periódicas (investigación de tendencias).

Decisión de arquitectura: un hilo con espera temporizada en vez de APScheduler
o un cron externo. Motivo: cero dependencias e infraestructura; se ejecuta
dentro del mismo proceso de FastAPI y funciona igual en local y en Railway.
El intervalo se controla con TRENDS_INTERVAL_HORAS.

Hace una primera ejecución poco después de arrancar y luego repite en intervalo.
"""

from __future__ import annotations

import logging
import threading

from app.config import settings
from app.modules import trends

log = logging.getLogger("scheduler")

_hilo: threading.Thread | None = None
_detener = threading.Event()

# Retraso antes de la primera investigación (deja que la app arranque del todo)
_RETRASO_INICIAL_SEG = 30


def _bucle() -> None:
    log.info("Planificador de tendencias iniciado (cada %d h).", settings.TRENDS_INTERVAL_HORAS)
    # Primera ejecución tras un breve retraso
    if _detener.wait(_RETRASO_INICIAL_SEG):
        return
    intervalo_seg = max(1, settings.TRENDS_INTERVAL_HORAS) * 3600
    while not _detener.is_set():
        try:
            trends.investigar_tendencias()
        except Exception:
            log.exception("Fallo en la investigación programada de tendencias")
        _detener.wait(intervalo_seg)
    log.info("Planificador de tendencias detenido.")


def iniciar_scheduler() -> None:
    """Arranca el hilo del planificador (idempotente)."""
    global _hilo
    if _hilo and _hilo.is_alive():
        return
    _detener.clear()
    _hilo = threading.Thread(target=_bucle, name="scheduler-trends", daemon=True)
    _hilo.start()


def detener_scheduler() -> None:
    _detener.set()
