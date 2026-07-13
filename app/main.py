"""
API REST + panel del sistema de generación automática de videos educativos.

Arquitectura (Fase 2):
  * Cola asíncrona (SQLite + worker en hilo): generar un video NO bloquea la
    petición HTTP. Se encola un trabajo y se consulta su estado por ID.
  * Panel web mobile-first servido por el propio FastAPI (app/web/panel.html).
  * Notificaciones (email/WhatsApp) al terminar o fallar un trabajo.
  * Investigación de tendencias periódica (Google Trends + RSS).
  * Autenticación por API key (X-API-Key) para API y panel.

Autoridad de la cuota diaria: el límite de 2 videos/día se hace valer AL ENCOLAR
un trabajo (app/jobs.py), porque el trabajo es la unidad de "un video". El viejo
endpoint /procesar queda como VISTA PREVIA de guion (no consume cuota ni marca el
tema como procesado); la garantía de "no repetir" vive en el pipeline de video.

Ejecución local:  uvicorn app.main:app --reload
"""

from __future__ import annotations

import logging
import re
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import (
    Depends, FastAPI, File, Header, HTTPException, UploadFile, status,
)
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field

from app import auth, jobs, notifications, scheduler, worker
from app.config import settings
from app.db import init_db
from app.integrations import informe_credenciales
from app.modules import pdf_analyzer, script_generator, session_manager, trends
from app.modules.pdf_analyzer import PDFAnalysisError
from app.modules.video_assembler import (
    ESPECIFICACION, EnsamblajeError, ensamblar_video, validar_video,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("main")

_PANEL_HTML = Path(__file__).resolve().parent / "web" / "panel.html"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Arranque y apagado: inicializa la BD y lanza worker + planificador."""
    init_db()
    if not settings.APP_API_KEY:
        log.warning(
            "⚠️  APP_API_KEY sin definir: autenticación DESACTIVADA. "
            "Defínela antes de desplegar públicamente."
        )
    if settings.WORKER_ENABLED:
        worker.iniciar_worker()
    if settings.SCHEDULER_ENABLED:
        scheduler.iniciar_scheduler()
    yield
    worker.detener_worker()
    scheduler.detener_scheduler()


app = FastAPI(
    title="SLVERA — Agente de Contenido Educativo",
    description=(
        "Convierte PDFs sobre visas de estudiante en videos educativos: guion → "
        "voz clonada (ElevenLabs) → avatar (HeyGen) → ensamblaje 1920x1080."
    ),
    version="0.2.0",
    lifespan=lifespan,
)


# --- Modelos ----------------------------------------------------------------------

class PeticionProcesar(BaseModel):
    pdf: str = Field(..., description="Nombre del PDF en pdfs/, ej. 'visa_canada.pdf'")
    cantidad_videos: int = Field(default=settings.MAX_VIDEOS_POR_SESION, ge=1)


class PeticionTrabajo(BaseModel):
    pdf: str = Field(..., description="PDF de origen")
    tema_id: str | None = Field(default=None, description="Tema específico; si se omite, el siguiente pendiente")
    modo: str = Field(default="real", description="'real' o 'simulacion'")
    notificar_email: str | None = Field(default=None, description="Email para el aviso al terminar")


class PeticionEnsamblar(BaseModel):
    video_avatar: str
    audio_voz: str
    nombre_salida: str


def _nombre_archivo_seguro(texto: str) -> str:
    limpio = re.sub(r"[^A-Za-z0-9áéíóúüñÁÉÍÓÚÜÑ ]", "", texto).strip()
    return re.sub(r"\s+", "_", limpio)[:60].lower() or "guion"


# ==================================================================================
#  Rutas públicas (sin autenticación)
# ==================================================================================

@app.get("/salud", tags=["sistema"])
def salud() -> dict:
    return {"estado": "ok", "servicio": app.title, "version": app.version}


@app.get("/auth/config", tags=["auth"])
def auth_config() -> dict:
    return {"auth_activa": auth.auth_activa()}


@app.get("/auth/verificar", tags=["auth"])
def auth_verificar(x_api_key: str | None = Header(default=None)) -> dict:
    if not auth.verificar_credencial(x_api_key or ""):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="API key inválida")
    return {"ok": True}


@app.get("/", include_in_schema=False)
def raiz() -> RedirectResponse:
    return RedirectResponse(url="/panel")


@app.get("/panel", response_class=HTMLResponse, tags=["panel"])
def panel() -> HTMLResponse:
    """Panel web responsivo (mobile-first). Los datos que carga van protegidos."""
    return HTMLResponse(_PANEL_HTML.read_text(encoding="utf-8"))


# ==================================================================================
#  Rutas protegidas (requieren API key si APP_API_KEY está definida)
# ==================================================================================

protegido = [Depends(auth.requiere_api_key)]


@app.get("/pdfs", tags=["contenido"], dependencies=protegido)
def listar_pdfs() -> dict:
    pdfs = sorted(p.name for p in settings.DIR_PDFS.glob("*.pdf"))
    return {"carpeta": str(settings.DIR_PDFS), "pdfs": pdfs}


@app.post("/pdfs/subir", tags=["contenido"], dependencies=protegido)
async def subir_pdf(archivo: UploadFile = File(...)) -> dict:
    """Sube un nuevo PDF a la carpeta de entrada."""
    if not (archivo.filename or "").lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="El archivo debe ser un PDF.")
    nombre = re.sub(r"[^A-Za-z0-9._-]", "_", Path(archivo.filename).name)
    destino = settings.DIR_PDFS / nombre
    contenido = await archivo.read()
    if not contenido:
        raise HTTPException(status_code=400, detail="El archivo está vacío.")
    destino.write_bytes(contenido)
    return {"estado": "subido", "pdf": nombre, "bytes": len(contenido)}


@app.get("/estado", tags=["sesion"], dependencies=protegido)
def estado() -> dict:
    """Cuota diaria (basada en la cola) + historial de temas procesados."""
    return {
        "fecha": session_manager.resumen_estado()["fecha"],
        "videos_procesados_hoy": jobs.videos_encolados_hoy(),
        "maximo_por_sesion": settings.MAX_VIDEOS_POR_SESION,
        "cupo_restante_hoy": jobs.cupo_disponible_hoy(),
        "jobs_por_estado": jobs.contar_por_estado(),
        "temas_procesados": session_manager.resumen_estado()["historial"],
    }


@app.get("/credenciales", tags=["integraciones"], dependencies=protegido)
def credenciales() -> dict:
    informe = informe_credenciales()
    informe["notificaciones"] = notifications.estado_notificaciones()
    return informe


@app.post("/procesar", tags=["contenido"], dependencies=protegido)
def procesar(peticion: PeticionProcesar) -> dict:
    """
    VISTA PREVIA de guiones (síncrona, sin claves externas). Genera y devuelve
    los guiones de los primeros temas del PDF. NO consume la cuota diaria de
    video ni marca los temas como procesados: para eso usa POST /trabajos.
    """
    try:
        analisis = pdf_analyzer.analizar_pdf(peticion.pdf)
    except PDFAnalysisError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    resultados = []
    for tema in analisis.temas[: peticion.cantidad_videos]:
        guion = script_generator.generar_guion(tema, peticion.pdf)
        texto = guion.texto_completo()
        ruta = settings.DIR_SALIDA / f"guion_{_nombre_archivo_seguro(tema.titulo)}_{tema.id}.txt"
        ruta.write_text(texto, encoding="utf-8")
        resultados.append({
            "tema_id": tema.id,
            "titulo_video": guion.titulo_video,
            "motor_guionizacion": guion.motor,
            "duracion_estimada_min": guion.duracion_estimada_min,
            "palabras": guion.palabras_totales,
            "archivo_guion": str(ruta),
            "guion": texto,
        })
    return {
        "estado": "vista_previa",
        "pdf": peticion.pdf,
        "temas_detectados": len(analisis.temas),
        "resultados": resultados,
        "nota": "Para generar el video completo usa POST /trabajos.",
        "credenciales": informe_credenciales(),
    }


# --- Cola de trabajos (pipeline completo, asíncrono) ------------------------------

@app.post("/trabajos", tags=["cola"], dependencies=protegido)
def encolar_trabajo(peticion: PeticionTrabajo) -> dict:
    """
    Encola la generación completa de UN video. Respeta el máximo de 2 videos por
    día. Devuelve el ID del trabajo para consultar su estado en /trabajos/{id}.
    """
    if not (settings.DIR_PDFS / peticion.pdf).exists():
        raise HTTPException(status_code=404, detail=f"No existe el PDF '{peticion.pdf}'.")
    if peticion.modo not in ("real", "simulacion"):
        raise HTTPException(status_code=400, detail="modo debe ser 'real' o 'simulacion'.")
    if jobs.cupo_disponible_hoy() <= 0:
        raise HTTPException(
            status_code=429,
            detail=(f"Límite diario alcanzado: máximo {settings.MAX_VIDEOS_POR_SESION} "
                    "videos por sesión/día. Vuelve a intentarlo mañana."),
        )
    job_id = jobs.crear_job(
        pdf=peticion.pdf, tema_id=peticion.tema_id, modo=peticion.modo,
        notificar_email=peticion.notificar_email,
    )
    return {"estado": "encolado", "job_id": job_id, "trabajo": jobs.obtener_job(job_id)}


@app.get("/trabajos", tags=["cola"], dependencies=protegido)
def listar_trabajos(limite: int = 50) -> list[dict]:
    return jobs.listar_jobs(limite)


@app.get("/trabajos/{job_id}", tags=["cola"], dependencies=protegido)
def estado_trabajo(job_id: str) -> dict:
    job = jobs.obtener_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Trabajo no encontrado.")
    return job


@app.get("/trabajos/{job_id}/descargar", tags=["cola"], dependencies=protegido)
def descargar_trabajo(job_id: str) -> FileResponse:
    """Descarga el video final si existe; si no, el guion generado."""
    job = jobs.obtener_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Trabajo no encontrado.")
    ruta = job.get("video_final_path") or job.get("guion_path")
    if not ruta or not Path(ruta).exists():
        raise HTTPException(status_code=404, detail="Todavía no hay archivo para descargar.")
    return FileResponse(ruta, filename=Path(ruta).name)


# --- Ensamblaje y validación de video ---------------------------------------------

@app.post("/ensamblar", tags=["video"], dependencies=protegido)
def ensamblar(peticion: PeticionEnsamblar) -> dict:
    try:
        return ensamblar_video(peticion.video_avatar, peticion.audio_voz, peticion.nombre_salida)
    except EnsamblajeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/especificacion", tags=["video"], dependencies=protegido)
def especificacion() -> dict:
    return ESPECIFICACION.como_dict()


@app.get("/validar", tags=["video"], dependencies=protegido)
def validar(archivo: str) -> dict:
    try:
        return validar_video(archivo)
    except EnsamblajeError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# --- Tendencias -------------------------------------------------------------------

@app.get("/tendencias", tags=["tendencias"], dependencies=protegido)
def listar_tendencias(limite: int = 30) -> list[dict]:
    return trends.tendencias_recientes(limite)


@app.post("/tendencias/investigar", tags=["tendencias"], dependencies=protegido)
def investigar_tendencias() -> dict:
    """Ejecuta la investigación de tendencias bajo demanda (Google Trends + RSS)."""
    return trends.investigar_tendencias()


@app.get("/tendencias/temas", tags=["tendencias"], dependencies=protegido)
def temas_sugeridos(limite: int = 10) -> dict:
    return {"temas_sugeridos": trends.temas_sugeridos(limite)}
