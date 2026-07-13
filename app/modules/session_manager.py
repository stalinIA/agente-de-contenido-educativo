"""
Módulo de control de sesión.

Reglas que hace cumplir:
  1. Máximo settings.MAX_VIDEOS_POR_SESION videos por sesión/día.
  2. Ningún tema de ningún PDF se procesa dos veces (registro persistente).

El registro vive en un archivo JSON (data/registro_sesion.json) con esta forma:

{
  "cuota_diaria": {"fecha": "2026-07-07", "procesados": 1},
  "historial": {
    "<pdf_hash>": {
      "pdf": "visa_canada.pdf",
      "temas": {
        "<tema_id>": {"titulo": "...", "fecha": "...", "guion": "output/....txt"}
      }
    }
  }
}
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path
from threading import Lock

from app.config import settings


class LimiteSesionError(Exception):
    """Se alcanzó el máximo de videos permitidos para la sesión/día."""


_lock = Lock()  # el registro se escribe desde un solo proceso; proteger hilos


def _ruta_registro() -> Path:
    return settings.DIR_DATOS / "registro_sesion.json"


def _cargar() -> dict:
    ruta = _ruta_registro()
    if not ruta.exists():
        return {"cuota_diaria": {"fecha": "", "procesados": 0}, "historial": {}}
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        # Registro corrupto: respaldarlo y empezar limpio en vez de romper el flujo
        ruta.rename(ruta.with_suffix(".json.corrupto"))
        return {"cuota_diaria": {"fecha": "", "procesados": 0}, "historial": {}}


def _guardar(registro: dict) -> None:
    ruta = _ruta_registro()
    tmp = ruta.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(registro, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(ruta)  # escritura atómica


def _cuota_de_hoy(registro: dict) -> int:
    """Videos ya procesados hoy (resetea el contador si cambió el día)."""
    hoy = date.today().isoformat()
    cuota = registro.setdefault("cuota_diaria", {"fecha": hoy, "procesados": 0})
    if cuota.get("fecha") != hoy:
        cuota["fecha"] = hoy
        cuota["procesados"] = 0
    return cuota["procesados"]


# --- API pública del módulo ------------------------------------------------------

def cupo_disponible_hoy() -> int:
    """Cuántos videos más se pueden procesar en la sesión de hoy."""
    with _lock:
        registro = _cargar()
        usados = _cuota_de_hoy(registro)
        _guardar(registro)
        return max(0, settings.MAX_VIDEOS_POR_SESION - usados)


def temas_ya_procesados(pdf_hash: str) -> set[str]:
    """IDs de los temas de este PDF que ya fueron procesados."""
    with _lock:
        registro = _cargar()
        return set(registro.get("historial", {}).get(pdf_hash, {}).get("temas", {}).keys())


def registrar_tema_procesado(
    pdf_hash: str,
    pdf_nombre: str,
    tema_id: str,
    titulo: str,
    ruta_guion: str,
    consumir_cuota: bool = True,
) -> None:
    """
    Registra un tema como procesado (evita repetirlo en el futuro).

    Si `consumir_cuota` es True, además descuenta una unidad de la cuota diaria
    y lanza LimiteSesionError si no queda cupo. El pipeline asíncrono llama con
    `consumir_cuota=False` porque la cuota ya se hizo valer al encolar el trabajo
    (ver app/jobs.py), evitando así contar el mismo video dos veces.
    """
    with _lock:
        registro = _cargar()
        usados = _cuota_de_hoy(registro)
        if consumir_cuota and usados >= settings.MAX_VIDEOS_POR_SESION:
            raise LimiteSesionError(
                f"Límite alcanzado: máximo {settings.MAX_VIDEOS_POR_SESION} "
                "videos por sesión/día. Vuelve a intentarlo mañana."
            )

        entrada_pdf = registro.setdefault("historial", {}).setdefault(
            pdf_hash, {"pdf": pdf_nombre, "temas": {}}
        )
        entrada_pdf["temas"][tema_id] = {
            "titulo": titulo,
            "fecha": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "guion": ruta_guion,
        }
        if consumir_cuota:
            registro["cuota_diaria"]["procesados"] = usados + 1
        _guardar(registro)


def resumen_estado() -> dict:
    """Estado general del sistema para el endpoint /estado."""
    with _lock:
        registro = _cargar()
        usados = _cuota_de_hoy(registro)
        historial = []
        for pdf_hash, datos in registro.get("historial", {}).items():
            historial.append({
                "pdf": datos.get("pdf"),
                "pdf_hash": pdf_hash,
                "temas_procesados": len(datos.get("temas", {})),
                "temas": [
                    {"id": tid, **info} for tid, info in datos.get("temas", {}).items()
                ],
            })
        return {
            "fecha": date.today().isoformat(),
            "videos_procesados_hoy": usados,
            "maximo_por_sesion": settings.MAX_VIDEOS_POR_SESION,
            "cupo_restante_hoy": max(0, settings.MAX_VIDEOS_POR_SESION - usados),
            "historial": historial,
        }
