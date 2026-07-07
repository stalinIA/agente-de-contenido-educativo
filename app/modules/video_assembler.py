"""
Módulo de especificaciones de salida y ensamblaje del video final.

Fase actual: PLACEHOLDER preparado. Define la especificación 1920x1080
(formato YouTube estándar) y deja listas las funciones para:

  1. Recibir el video del avatar generado por HeyGen.
  2. Recibir el audio de voz clonada de ElevenLabs.
  3. Combinarlos en un archivo final (vía ffmpeg) que cumpla la especificación.
  4. Validar el archivo final antes de entregarlo (resolución, códecs, duración).

Si ffmpeg/ffprobe no están instalados en el entorno, las funciones devuelven
un estado "pendiente" con instrucciones, en lugar de fallar.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

from app.config import settings


@dataclass(frozen=True)
class EspecificacionSalida:
    """Especificación del video final (formato YouTube estándar)."""

    ancho: int = settings.VIDEO_ANCHO            # 1920
    alto: int = settings.VIDEO_ALTO              # 1080
    fps: int = settings.VIDEO_FPS                # 30
    codec_video: str = settings.VIDEO_CODEC      # h264
    codec_audio: str = settings.AUDIO_CODEC      # aac
    contenedor: str = settings.VIDEO_CONTENEDOR  # mp4
    duracion_minima_seg: int = settings.MINUTOS_MINIMOS_VIDEO * 60

    def como_dict(self) -> dict:
        return asdict(self)


ESPECIFICACION = EspecificacionSalida()


class EnsamblajeError(Exception):
    """Error controlado durante el ensamblaje o la validación."""


def _ffmpeg_disponible() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


# --- Ensamblaje -------------------------------------------------------------------

def ensamblar_video(video_avatar: str, audio_voz: str, nombre_salida: str) -> dict:
    """
    Combina el video del avatar (HeyGen) con el audio de voz clonada
    (ElevenLabs) en un archivo final que cumple la especificación.

    Devuelve un dict con el estado del proceso. En esta fase, si faltan los
    archivos de entrada o ffmpeg, devuelve estado "pendiente" con el detalle.
    """
    ruta_video = Path(video_avatar)
    ruta_audio = Path(audio_voz)
    ruta_salida = settings.DIR_SALIDA / f"{nombre_salida}.{ESPECIFICACION.contenedor}"

    pendientes = []
    if not ruta_video.exists():
        pendientes.append(f"Falta el video del avatar (HeyGen): {ruta_video}")
    if not ruta_audio.exists():
        pendientes.append(f"Falta el audio de voz clonada (ElevenLabs): {ruta_audio}")
    if not _ffmpeg_disponible():
        pendientes.append(
            "ffmpeg/ffprobe no están instalados en este entorno. "
            "En Railway/Render se instalan con un buildpack o apt (ver README)."
        )
    if pendientes:
        return {
            "estado": "pendiente",
            "detalle": pendientes,
            "especificacion_objetivo": ESPECIFICACION.como_dict(),
        }

    # Reescalar a 1920x1080 (rellenando con barras si la relación difiere),
    # normalizar fps y códecs, y reemplazar la pista de audio por la voz clonada.
    comando = [
        "ffmpeg", "-y",
        "-i", str(ruta_video),
        "-i", str(ruta_audio),
        "-map", "0:v:0", "-map", "1:a:0",
        "-vf",
        (
            f"scale={ESPECIFICACION.ancho}:{ESPECIFICACION.alto}:"
            f"force_original_aspect_ratio=decrease,"
            f"pad={ESPECIFICACION.ancho}:{ESPECIFICACION.alto}:(ow-iw)/2:(oh-ih)/2"
        ),
        "-r", str(ESPECIFICACION.fps),
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-c:a", ESPECIFICACION.codec_audio, "-b:a", "192k",
        "-shortest",
        str(ruta_salida),
    ]
    proceso = subprocess.run(comando, capture_output=True, text=True)
    if proceso.returncode != 0:
        raise EnsamblajeError(f"ffmpeg falló: {proceso.stderr[-800:]}")

    validacion = validar_video(str(ruta_salida))
    return {
        "estado": "completado" if validacion["cumple_especificacion"] else "rechazado",
        "archivo": str(ruta_salida),
        "validacion": validacion,
    }


# --- Validación -------------------------------------------------------------------

def validar_video(ruta: str) -> dict:
    """
    Valida que un archivo de video cumpla la especificación de salida:
    resolución 1920x1080, códecs correctos y duración mínima.
    """
    archivo = Path(ruta)
    if not archivo.exists():
        raise EnsamblajeError(f"El archivo no existe: {ruta}")
    if not _ffmpeg_disponible():
        return {
            "cumple_especificacion": False,
            "detalle": ["ffprobe no disponible: no se puede validar en este entorno."],
        }

    proceso = subprocess.run(
        [
            "ffprobe", "-v", "error", "-print_format", "json",
            "-show_streams", "-show_format", str(archivo),
        ],
        capture_output=True, text=True,
    )
    if proceso.returncode != 0:
        raise EnsamblajeError(f"ffprobe falló: {proceso.stderr[-500:]}")

    datos = json.loads(proceso.stdout)
    v = next((s for s in datos.get("streams", []) if s.get("codec_type") == "video"), {})
    a = next((s for s in datos.get("streams", []) if s.get("codec_type") == "audio"), {})
    duracion = float(datos.get("format", {}).get("duration", 0.0))

    problemas = []
    if v.get("width") != ESPECIFICACION.ancho or v.get("height") != ESPECIFICACION.alto:
        problemas.append(
            f"Resolución {v.get('width')}x{v.get('height')} "
            f"(esperada {ESPECIFICACION.ancho}x{ESPECIFICACION.alto})"
        )
    if v.get("codec_name") != ESPECIFICACION.codec_video:
        problemas.append(f"Códec de video {v.get('codec_name')} (esperado {ESPECIFICACION.codec_video})")
    if a.get("codec_name") != ESPECIFICACION.codec_audio:
        problemas.append(f"Códec de audio {a.get('codec_name')} (esperado {ESPECIFICACION.codec_audio})")
    if duracion < ESPECIFICACION.duracion_minima_seg:
        problemas.append(
            f"Duración {round(duracion / 60, 1)} min "
            f"(mínima {ESPECIFICACION.duracion_minima_seg // 60} min)"
        )

    return {
        "cumple_especificacion": not problemas,
        "resolucion": f"{v.get('width')}x{v.get('height')}",
        "codec_video": v.get("codec_name"),
        "codec_audio": a.get("codec_name"),
        "duracion_seg": round(duracion, 1),
        "detalle": problemas or ["OK: el archivo cumple la especificación."],
    }
