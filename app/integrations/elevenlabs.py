"""
Integración con ElevenLabs (clonación de voz) — ESQUELETO sin claves aún.

Cuando se configuren ELEVENLABS_API_KEY y ELEVENLABS_VOICE_ID en el .env,
la integración queda activa sin cambios de código. Mientras tanto, cada
función lanza IntegracionNoConfigurada con el detalle exacto de lo que falta.

Referencia de la API: https://elevenlabs.io/docs/api-reference
"""

from __future__ import annotations

import re

import httpx

from app.config import settings
from app.integrations import IntegracionNoConfigurada, credenciales_faltantes_elevenlabs

_BASE_URL = "https://api.elevenlabs.io"
_TIMEOUT = httpx.Timeout(120.0)

# Límite práctico de caracteres por solicitud TTS; los guiones largos se trocean.
_MAX_CARACTERES_POR_SOLICITUD = 4500


def _verificar_configuracion() -> None:
    faltantes = credenciales_faltantes_elevenlabs()
    if faltantes:
        raise IntegracionNoConfigurada("ElevenLabs", faltantes)


def _headers() -> dict:
    return {"xi-api-key": settings.ELEVENLABS_API_KEY, "Content-Type": "application/json"}


def _preparar_texto(texto_guion: str) -> str:
    """
    Adapta el guion para TTS: convierte las marcas [pausa] en puntos suspensivos
    (pausa natural en ElevenLabs) y elimina los encabezados de sección.
    """
    texto = re.sub(r"\[\d{2}:\d{2}\].*?──.*?──", "", texto_guion)  # encabezados con marca de tiempo
    texto = texto.replace("[pausa]", "...")
    return " ".join(texto.split())


def _trocear(texto: str) -> list[str]:
    """Divide el texto en fragmentos por frases, respetando el límite por solicitud."""
    frases = re.split(r"(?<=[.!?])\s+", texto)
    fragmentos, actual = [], ""
    for frase in frases:
        if len(actual) + len(frase) + 1 > _MAX_CARACTERES_POR_SOLICITUD and actual:
            fragmentos.append(actual.strip())
            actual = ""
        actual += " " + frase
    if actual.strip():
        fragmentos.append(actual.strip())
    return fragmentos


def generar_audio_voz(texto_guion: str, nombre_archivo: str) -> str:
    """
    Genera el audio del guion completo con la voz clonada y lo guarda en la
    carpeta de salida como MP3. Los guiones largos se generan por fragmentos
    y se concatenan en un solo archivo.
    """
    _verificar_configuracion()
    destino = settings.DIR_SALIDA / f"{nombre_archivo}.mp3"
    texto = _preparar_texto(texto_guion)

    with httpx.Client(timeout=_TIMEOUT) as client, open(destino, "wb") as salida:
        for fragmento in _trocear(texto):
            respuesta = client.post(
                f"{_BASE_URL}/v1/text-to-speech/{settings.ELEVENLABS_VOICE_ID}",
                headers=_headers(),
                json={
                    "text": fragmento,
                    "model_id": "eleven_multilingual_v2",  # soporta español
                    "voice_settings": {"stability": 0.55, "similarity_boost": 0.8},
                },
            )
            respuesta.raise_for_status()
            salida.write(respuesta.content)

    return str(destino)


def listar_voces() -> dict:
    """Lista las voces disponibles en la cuenta (útil para obtener el VOICE_ID)."""
    _verificar_configuracion()
    with httpx.Client(timeout=_TIMEOUT) as client:
        respuesta = client.get(f"{_BASE_URL}/v1/voices", headers=_headers())
        respuesta.raise_for_status()
        return respuesta.json()
