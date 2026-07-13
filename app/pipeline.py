"""
Orquestador del pipeline completo de generación de un video.

Encadena:  PDF → guion → audio (ElevenLabs) → video avatar (HeyGen)
           → ensamblaje 1920x1080 (ffmpeg) → validación → guardado

Diseño clave — degradación elegante:
  * Si faltan las claves de ElevenLabs/HeyGen, el pipeline NO falla: genera el
    guion y marca el trabajo como "listo (simulación)", indicando exactamente
    qué falta. Así la cola, el panel y las notificaciones son 100% demostrables
    hoy, y el mismo código produce el video real en cuanto se cargan las claves.

La función `ejecutar_pipeline(job)` reporta avance con `_progreso`, que persiste
`fase` y `progreso` en la tabla de trabajos para que el panel los muestre en vivo.
"""

from __future__ import annotations

import logging
import re

from app import jobs
from app.config import settings
from app.integrations import (
    credenciales_faltantes_elevenlabs,
    credenciales_faltantes_heygen,
)
from app.modules import pdf_analyzer, script_generator, session_manager, video_assembler

log = logging.getLogger("pipeline")


def _nombre_seguro(texto: str) -> str:
    limpio = re.sub(r"[^A-Za-z0-9áéíóúüñÁÉÍÓÚÜÑ ]", "", texto).strip()
    return re.sub(r"\s+", "_", limpio)[:50].lower() or "video"


def _seleccionar_tema(analisis, tema_id: str | None):
    """Elige el tema por id, o el primer tema aún no procesado del PDF."""
    if tema_id:
        for t in analisis.temas:
            if t.id == tema_id:
                return t
        raise ValueError(f"El tema '{tema_id}' no existe en '{analisis.pdf}'.")
    procesados = session_manager.temas_ya_procesados(analisis.pdf_hash)
    for t in analisis.temas:
        if t.id not in procesados:
            return t
    raise ValueError(f"Todos los temas de '{analisis.pdf}' ya fueron procesados.")


def ejecutar_pipeline(job: dict) -> dict:
    """
    Ejecuta el pipeline de un trabajo. Devuelve el job actualizado (dict).
    No lanza excepciones: cualquier fallo se refleja en estado='error'.
    """
    job_id = job["id"]

    def _progreso(pct: int, fase: str) -> None:
        jobs.actualizar_job(job_id, progreso=pct, fase=fase)
        log.info("[%s] %d%% — %s", job_id, pct, fase)

    try:
        # 1) Analizar el PDF y elegir el tema
        _progreso(5, "Analizando el PDF")
        analisis = pdf_analyzer.analizar_pdf(job["pdf"])
        tema = _seleccionar_tema(analisis, job.get("tema_id"))
        jobs.actualizar_job(job_id, tema_id=tema.id, titulo=tema.titulo)
        base = f"{_nombre_seguro(tema.titulo)}_{tema.id}"

        # 2) Generar el guion (siempre; no requiere claves externas)
        _progreso(20, "Generando el guion")
        guion = script_generator.generar_guion(tema, job["pdf"])
        texto = guion.texto_completo()
        ruta_guion = settings.DIR_SALIDA / f"guion_{base}.txt"
        ruta_guion.write_text(texto, encoding="utf-8")
        jobs.actualizar_job(job_id, guion_path=str(ruta_guion))

        # ¿Tenemos claves para producir el video real?
        falta_eleven = credenciales_faltantes_elevenlabs()
        falta_heygen = credenciales_faltantes_heygen()
        modo_real = job.get("modo") == "real" and not falta_eleven and not falta_heygen

        if not modo_real:
            # --- Modo simulación: entregable = guion, con nota de lo que falta ---
            faltantes = falta_eleven + falta_heygen
            nota = (
                "Simulación: guion generado. Faltan claves para producir el video real: "
                + ", ".join(faltantes) if faltantes else
                "Simulación solicitada explícitamente."
            )
            session_manager.registrar_tema_procesado(
                analisis.pdf_hash, job["pdf"], tema.id, tema.titulo,
                str(ruta_guion), consumir_cuota=False,
            )
            jobs.actualizar_job(
                job_id, estado="listo", progreso=100, modo="simulacion", fase=nota,
            )
            return jobs.obtener_job(job_id)

        # 3) Audio con voz clonada (ElevenLabs)
        _progreso(40, "Generando audio con voz clonada (ElevenLabs)")
        from app.integrations import elevenlabs
        audio_path = elevenlabs.generar_audio_voz(texto, f"audio_{base}")
        jobs.actualizar_job(job_id, audio_path=audio_path)

        # 4) Video del avatar sincronizado con ese audio (HeyGen)
        from app.integrations import heygen
        video_avatar = heygen.generar_video_completo(
            audio_path, tema.titulo, base, progreso=_progreso,
        )
        jobs.actualizar_job(job_id, video_avatar_path=video_avatar)

        # 5) Ensamblaje final 1920x1080 + validación
        _progreso(85, "Ensamblando y validando el video final (1920x1080)")
        resultado = video_assembler.ensamblar_video(video_avatar, audio_path, f"final_{base}")
        if resultado.get("estado") == "completado":
            video_final = resultado["archivo"]
        elif resultado.get("estado") == "pendiente":
            # ffmpeg no disponible en el entorno: el video del avatar ya trae la
            # voz clonada, así que se entrega ese como final.
            video_final = video_avatar
        else:
            raise RuntimeError(f"El video final no cumple la especificación: {resultado}")

        jobs.actualizar_job(job_id, video_final_path=video_final)

        # 6) Registrar el tema (dedup; la cuota ya se consumió al encolar)
        session_manager.registrar_tema_procesado(
            analisis.pdf_hash, job["pdf"], tema.id, tema.titulo,
            str(ruta_guion), consumir_cuota=False,
        )

        _progreso(100, "Video final listo")
        jobs.actualizar_job(job_id, estado="listo")
        return jobs.obtener_job(job_id)

    except Exception as exc:  # cualquier fallo → estado error, sin tumbar el worker
        log.exception("Fallo en el pipeline del job %s", job_id)
        jobs.actualizar_job(job_id, estado="error", error=str(exc), fase="Error")
        return jobs.obtener_job(job_id)
