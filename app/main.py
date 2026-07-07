"""
API REST del sistema de generación automática de videos educativos.

Punto de entrada principal. Endpoints:

  GET  /salud            → verificación de vida (para Railway/Render)
  GET  /pdfs             → PDFs disponibles en la carpeta de entrada
  GET  /estado           → registro de sesión: cuota diaria e historial
  GET  /credenciales     → qué claves faltan para activar cada integración
  POST /procesar         → "procesa el PDF X, genera N videos": analiza,
                           guioniza y registra (máx. 2 videos por sesión/día)
  POST /ensamblar        → (placeholder) combina video HeyGen + audio ElevenLabs
                           y valida la especificación 1920x1080

Ejecución local:  uvicorn app.main:app --reload
"""

from __future__ import annotations

import re

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.config import settings
from app.integrations import informe_credenciales
from app.modules import pdf_analyzer, script_generator, session_manager
from app.modules.pdf_analyzer import PDFAnalysisError
from app.modules.session_manager import LimiteSesionError
from app.modules.video_assembler import (
    ESPECIFICACION,
    EnsamblajeError,
    ensamblar_video,
    validar_video,
)

app = FastAPI(
    title="SLVERA — Agente de Contenido Educativo",
    description=(
        "Convierte PDFs sobre visas de estudiante en guiones de video "
        "educativos listos para avatar de IA (HeyGen) y voz clonada (ElevenLabs)."
    ),
    version="0.1.0",
)


# --- Modelos de petición/respuesta -------------------------------------------------

class PeticionProcesar(BaseModel):
    pdf: str = Field(..., description="Nombre del PDF en la carpeta pdfs/, ej. 'visa_canada.pdf'")
    cantidad_videos: int = Field(
        default=settings.MAX_VIDEOS_POR_SESION,
        ge=1,
        description=f"Cuántos videos generar (máximo {settings.MAX_VIDEOS_POR_SESION} por sesión/día)",
    )


class PeticionEnsamblar(BaseModel):
    video_avatar: str = Field(..., description="Ruta del video generado por HeyGen")
    audio_voz: str = Field(..., description="Ruta del audio generado por ElevenLabs")
    nombre_salida: str = Field(..., description="Nombre del archivo final (sin extensión)")


def _nombre_archivo_seguro(texto: str) -> str:
    limpio = re.sub(r"[^A-Za-z0-9áéíóúüñÁÉÍÓÚÜÑ ]", "", texto).strip()
    return re.sub(r"\s+", "_", limpio)[:60].lower() or "guion"


# --- Endpoints ---------------------------------------------------------------------

@app.get("/salud", tags=["sistema"])
def salud() -> dict:
    return {"estado": "ok", "servicio": app.title, "version": app.version}


@app.get("/pdfs", tags=["contenido"])
def listar_pdfs() -> dict:
    pdfs = sorted(p.name for p in settings.DIR_PDFS.glob("*.pdf"))
    return {"carpeta": str(settings.DIR_PDFS), "pdfs": pdfs}


@app.get("/estado", tags=["sesion"])
def estado() -> dict:
    return session_manager.resumen_estado()


@app.get("/credenciales", tags=["integraciones"])
def credenciales() -> dict:
    return informe_credenciales()


@app.post("/procesar", tags=["contenido"])
def procesar(peticion: PeticionProcesar) -> dict:
    """
    Flujo principal: "procesa el PDF de visa Canadá, genera 2 videos".

    1. Analiza el PDF y lo segmenta en temas (mínimo 5).
    2. Filtra los temas ya procesados (no se repiten nunca).
    3. Respeta el máximo de videos por sesión/día.
    4. Genera el guion completo de cada tema (con marcas de tiempo).
    5. Guarda cada guion en output/ y lo registra en la sesión.
    6. Devuelve los guiones, el estado del proceso y las credenciales faltantes.
    """
    # 1) Análisis del PDF
    try:
        analisis = pdf_analyzer.analizar_pdf(peticion.pdf)
    except PDFAnalysisError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    # 2) Filtrar temas ya procesados
    procesados = session_manager.temas_ya_procesados(analisis.pdf_hash)
    pendientes = [t for t in analisis.temas if t.id not in procesados]
    if not pendientes:
        return {
            "estado": "sin_temas_pendientes",
            "mensaje": (
                f"Todos los temas de '{peticion.pdf}' ya fueron procesados. "
                "Sube un nuevo PDF o consulta /estado para ver el historial."
            ),
            "temas_totales": len(analisis.temas),
            "credenciales": informe_credenciales(),
        }

    # 3) Cuota de la sesión/día
    cupo = session_manager.cupo_disponible_hoy()
    if cupo <= 0:
        raise HTTPException(
            status_code=429,
            detail=(
                f"Límite diario alcanzado: máximo {settings.MAX_VIDEOS_POR_SESION} "
                "videos por sesión/día. Vuelve a intentarlo mañana."
            ),
        )
    a_generar = min(peticion.cantidad_videos, cupo, len(pendientes))

    # 4) y 5) Guionizar, guardar y registrar cada tema
    resultados = []
    for tema in pendientes[:a_generar]:
        guion = script_generator.generar_guion(tema, peticion.pdf)
        texto = guion.texto_completo()

        nombre_archivo = f"guion_{_nombre_archivo_seguro(tema.titulo)}_{tema.id}.txt"
        ruta_guion = settings.DIR_SALIDA / nombre_archivo
        ruta_guion.write_text(texto, encoding="utf-8")

        try:
            session_manager.registrar_tema_procesado(
                pdf_hash=analisis.pdf_hash,
                pdf_nombre=peticion.pdf,
                tema_id=tema.id,
                titulo=tema.titulo,
                ruta_guion=str(ruta_guion),
            )
        except LimiteSesionError as exc:
            # Carrera improbable entre la verificación y el registro: parar limpio
            resultados.append({"tema": tema.titulo, "estado": "omitido", "motivo": str(exc)})
            break

        resultados.append({
            "estado": "guion_generado",
            "tema_id": tema.id,
            "titulo_video": guion.titulo_video,
            "motor_guionizacion": guion.motor,
            "duracion_estimada_min": guion.duracion_estimada_min,
            "palabras": guion.palabras_totales,
            "archivo_guion": str(ruta_guion),
            "guion": texto,
            "siguientes_pasos_pipeline": [
                "1. Generar audio con voz clonada (ElevenLabs) a partir de este guion.",
                "2. Generar video del avatar (HeyGen) sincronizado con ese audio.",
                "3. Ensamblar y validar el video final 1920x1080 con POST /ensamblar.",
            ],
        })

    estado_sesion = session_manager.resumen_estado()
    return {
        "estado": "completado",
        "pdf": peticion.pdf,
        "temas_detectados": len(analisis.temas),
        "temas_pendientes_restantes": len(pendientes) - len(
            [r for r in resultados if r.get("estado") == "guion_generado"]
        ),
        "videos_generados_en_esta_sesion": len(
            [r for r in resultados if r.get("estado") == "guion_generado"]
        ),
        "resultados": resultados,
        "sesion": {
            "videos_procesados_hoy": estado_sesion["videos_procesados_hoy"],
            "cupo_restante_hoy": estado_sesion["cupo_restante_hoy"],
        },
        # Al final de cada sesión: qué falta para activar la integración completa
        "credenciales": informe_credenciales(),
    }


@app.post("/ensamblar", tags=["video"])
def ensamblar(peticion: PeticionEnsamblar) -> dict:
    """
    Placeholder preparado: combina el video del avatar (HeyGen) con el audio
    de voz clonada (ElevenLabs) y valida que el resultado cumpla la
    especificación 1920x1080 antes de entregarlo.
    """
    try:
        return ensamblar_video(peticion.video_avatar, peticion.audio_voz, peticion.nombre_salida)
    except EnsamblajeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/especificacion", tags=["video"])
def especificacion() -> dict:
    """Especificación de salida del video final (formato YouTube estándar)."""
    return ESPECIFICACION.como_dict()


@app.get("/validar", tags=["video"])
def validar(archivo: str) -> dict:
    """Valida un archivo de video existente contra la especificación."""
    try:
        return validar_video(archivo)
    except EnsamblajeError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
