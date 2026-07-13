"""
Integración con HeyGen (avatar de IA) — ESQUELETO sin claves aún.

Las funciones están completas a nivel de estructura HTTP: cuando se configure
HEYGEN_API_KEY (y HEYGEN_AVATAR_ID) en el .env, la integración queda activa
sin cambios de código. Mientras tanto, cada función lanza
IntegracionNoConfigurada con el detalle exacto de lo que falta.

Referencia de la API: https://docs.heygen.com/reference
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Callable

import httpx

from app.config import settings
from app.integrations import IntegracionNoConfigurada, credenciales_faltantes_heygen

_BASE_URL = "https://api.heygen.com"
_UPLOAD_URL = "https://upload.heygen.com"
_TIMEOUT = httpx.Timeout(60.0)

# Polling: cada cuánto y hasta cuándo esperar a que HeyGen termine el video
_POLL_INTERVALO_SEG = 15
_POLL_TIMEOUT_SEG = 1800  # 30 minutos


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


def subir_audio(audio_path: str) -> dict:
    """
    Sube un archivo de audio (el generado por ElevenLabs) a HeyGen como asset,
    para que el avatar pueda sincronizar labios con la voz clonada.
    Devuelve el JSON con el id/url del asset.
    """
    _verificar_configuracion()
    datos = Path(audio_path).read_bytes()
    with httpx.Client(timeout=httpx.Timeout(300.0)) as client:
        respuesta = client.post(
            f"{_UPLOAD_URL}/v1/asset",
            content=datos,
            headers={"X-Api-Key": settings.HEYGEN_API_KEY, "Content-Type": "audio/mpeg"},
        )
        respuesta.raise_for_status()
        return respuesta.json()


def _extraer_video_id(respuesta_generar: dict) -> str:
    """El endpoint de generación devuelve el id en data.video_id o video_id."""
    data = respuesta_generar.get("data", respuesta_generar)
    video_id = data.get("video_id") or data.get("id")
    if not video_id:
        raise IntegracionNoConfigurada("HeyGen", ["respuesta sin video_id (revisa la API key)"])
    return video_id


def esperar_video(video_id: str) -> str:
    """
    Hace polling del estado del video hasta que esté 'completed' y devuelve la
    URL del video terminado. Lanza excepción si falla o si expira el tiempo.
    """
    _verificar_configuracion()
    limite = time.monotonic() + _POLL_TIMEOUT_SEG
    while time.monotonic() < limite:
        estado = estado_video(video_id).get("data", {})
        situacion = estado.get("status")
        if situacion == "completed":
            url = estado.get("video_url") or estado.get("video_url_caption")
            if not url:
                raise RuntimeError("HeyGen marcó 'completed' pero no devolvió video_url.")
            return url
        if situacion == "failed":
            raise RuntimeError(f"HeyGen falló al generar el video: {estado.get('error')}")
        time.sleep(_POLL_INTERVALO_SEG)
    raise TimeoutError(f"HeyGen no terminó el video en {_POLL_TIMEOUT_SEG // 60} minutos.")


def generar_video_completo(
    audio_path: str,
    titulo: str,
    nombre_salida: str,
    progreso: Callable[[int, str], None] | None = None,
) -> str:
    """
    Flujo completo con voz clonada: sube el audio de ElevenLabs, genera el video
    del avatar sincronizado con ese audio, espera a que termine y lo descarga.
    Devuelve la ruta local del video del avatar.

    `progreso(porcentaje, mensaje)` es un callback opcional para reportar avance.
    """
    _verificar_configuracion()

    def _avisar(pct: int, msg: str) -> None:
        if progreso:
            progreso(pct, msg)

    _avisar(55, "Subiendo audio a HeyGen")
    asset = subir_audio(audio_path).get("data", {})
    asset_id = asset.get("id")
    asset_url = asset.get("url")

    _avisar(60, "Solicitando video del avatar")
    voz = {"type": "audio"}
    if asset_id:
        voz["audio_asset_id"] = asset_id
    elif asset_url:
        voz["audio_url"] = asset_url
    payload = {
        "title": titulo,
        "video_inputs": [
            {
                "character": {"type": "avatar", "avatar_id": settings.HEYGEN_AVATAR_ID},
                "voice": voz,
            }
        ],
        "dimension": {"width": settings.VIDEO_ANCHO, "height": settings.VIDEO_ALTO},
    }
    with httpx.Client(timeout=_TIMEOUT) as client:
        respuesta = client.post(f"{_BASE_URL}/v2/video/generate", json=payload, headers=_headers())
        respuesta.raise_for_status()
        video_id = _extraer_video_id(respuesta.json())

    _avisar(65, "HeyGen generando el video del avatar (esto puede tardar minutos)")
    url_video = esperar_video(video_id)

    _avisar(80, "Descargando video del avatar")
    return descargar_video(url_video, f"{nombre_salida}_avatar.mp4")
