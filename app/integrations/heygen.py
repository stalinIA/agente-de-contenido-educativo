"""
Integración con HeyGen (avatar de IA) — ESQUELETO sin claves aún.

Las funciones están completas a nivel de estructura HTTP: cuando se configure
HEYGEN_API_KEY (y HEYGEN_AVATAR_ID) en el .env, la integración queda activa
sin cambios de código. Mientras tanto, cada función lanza
IntegracionNoConfigurada con el detalle exacto de lo que falta.

Referencia de la API: https://docs.heygen.com/reference
"""

from __future__ import annotations

import httpx

from app.config import settings
from app.integrations import IntegracionNoConfigurada, credenciales_faltantes_heygen

_BASE_URL = "https://api.heygen.com"
_TIMEOUT = httpx.Timeout(60.0)


def _verificar_configuracion() -> None:
    faltantes = credenciales_faltantes_heygen()
    if faltantes:
        raise IntegracionNoConfigurada("HeyGen", faltantes)


def _headers() -> dict:
    return {"X-Api-Key": settings.HEYGEN_API_KEY, "Content-Type": "application/json"}


def generar_video_avatar(texto_guion: str, titulo: str) -> dict:
    """
    Solicita a HeyGen la generación de un video del avatar narrando el guion.
    Devuelve {"video_id": ...} para consultar el estado con estado_video().

    NOTA: HeyGen limita la longitud del texto por solicitud; para guiones de
    10+ minutos normalmente se usa el audio de ElevenLabs como pista de voz
    (audio_url) en lugar de texto TTS. Ambas variantes quedan preparadas.
    """
    _verificar_configuracion()
    payload = {
        "title": titulo,
        "video_inputs": [
            {
                "character": {"type": "avatar", "avatar_id": settings.HEYGEN_AVATAR_ID},
                "voice": {"type": "text", "input_text": texto_guion},
            }
        ],
        "dimension": {"width": settings.VIDEO_ANCHO, "height": settings.VIDEO_ALTO},
    }
    with httpx.Client(timeout=_TIMEOUT) as client:
        respuesta = client.post(f"{_BASE_URL}/v2/video/generate", json=payload, headers=_headers())
        respuesta.raise_for_status()
        return respuesta.json()


def generar_video_avatar_con_audio(audio_url: str, titulo: str) -> dict:
    """
    Variante recomendada: el avatar sincroniza labios con un audio ya generado
    por ElevenLabs (voz clonada), en lugar de usar el TTS de HeyGen.
    """
    _verificar_configuracion()
    payload = {
        "title": titulo,
        "video_inputs": [
            {
                "character": {"type": "avatar", "avatar_id": settings.HEYGEN_AVATAR_ID},
                "voice": {"type": "audio", "audio_url": audio_url},
            }
        ],
        "dimension": {"width": settings.VIDEO_ANCHO, "height": settings.VIDEO_ALTO},
    }
    with httpx.Client(timeout=_TIMEOUT) as client:
        respuesta = client.post(f"{_BASE_URL}/v2/video/generate", json=payload, headers=_headers())
        respuesta.raise_for_status()
        return respuesta.json()


def estado_video(video_id: str) -> dict:
    """Consulta el estado de generación de un video (processing/completed/failed)."""
    _verificar_configuracion()
    with httpx.Client(timeout=_TIMEOUT) as client:
        respuesta = client.get(
            f"{_BASE_URL}/v1/video_status.get",
            params={"video_id": video_id},
            headers=_headers(),
        )
        respuesta.raise_for_status()
        return respuesta.json()


def descargar_video(url_video: str, nombre_archivo: str) -> str:
    """Descarga el video terminado de HeyGen a la carpeta de salida."""
    _verificar_configuracion()
    destino = settings.DIR_SALIDA / nombre_archivo
    with httpx.Client(timeout=httpx.Timeout(300.0)) as client:
        with client.stream("GET", url_video) as respuesta:
            respuesta.raise_for_status()
            with open(destino, "wb") as f:
                for chunk in respuesta.iter_bytes():
                    f.write(chunk)
    return str(destino)
