"""
Módulo de análisis de PDF.

Lee un PDF sobre visas de estudiante, extrae el texto y lo segmenta en
temas/subtemas. Estrategia de segmentación en dos niveles:

1. Detección de encabezados: líneas numeradas ("1. Requisitos..."), líneas en
   mayúsculas o líneas cortas tipo título marcan el inicio de un tema.
2. Respaldo por bloques: si el documento no tiene encabezados detectables,
   el texto se divide en bloques de párrafos de tamaño similar hasta alcanzar
   el mínimo de temas configurado.

Cada tema devuelto incluye una estimación de si su contenido, una vez
expandido por el módulo de guionización, alcanza para un video de la duración
mínima configurada.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

from pypdf import PdfReader

from app.config import settings


class PDFAnalysisError(Exception):
    """Error controlado durante el análisis del PDF."""


@dataclass
class Tema:
    """Un tema/subtema extraído del PDF, listo para guionizar."""

    id: str                 # identificador estable (hash de pdf + título)
    numero: int             # posición dentro del PDF (1..N)
    titulo: str
    parrafos: list[str] = field(default_factory=list)

    @property
    def contenido(self) -> str:
        return "\n\n".join(self.parrafos)

    @property
    def palabras(self) -> int:
        return len(self.contenido.split())


@dataclass
class ResultadoAnalisis:
    pdf: str                # nombre del archivo
    pdf_hash: str           # hash del contenido (detecta versiones distintas)
    paginas: int
    palabras_totales: int
    temas: list[Tema] = field(default_factory=list)


# --- Detección de encabezados -------------------------------------------------

# "1. Título", "2) Título", "III. Título", "CAPÍTULO 2: ..."
_PATRON_NUMERADO = re.compile(
    r"^\s*(?:(?:\d{1,2}|[IVXLC]{1,5})[\.\)\-:]\s+|cap[ií]tulo\s+\d+|secci[oó]n\s+\d+|tema\s+\d+)",
    re.IGNORECASE,
)


def _es_encabezado(linea: str) -> bool:
    """Heurística: ¿esta línea parece el título de una sección?"""
    linea = linea.strip()
    if not linea or len(linea) > 90:
        return False
    # Los títulos rara vez terminan en puntuación de oración
    if linea.endswith((".", ",", ";", ":")) and not _PATRON_NUMERADO.match(linea):
        return False
    if _PATRON_NUMERADO.match(linea):
        return True
    # Línea corta toda en mayúsculas (mínimo dos palabras con letras)
    letras = re.sub(r"[^A-Za-zÁÉÍÓÚÜÑáéíóúüñ ]", "", linea)
    if len(letras.split()) >= 2 and letras.upper() == letras and len(linea) <= 70:
        return True
    return False


# --- Extracción y segmentación ------------------------------------------------

def _extraer_texto(ruta: Path) -> tuple[str, int]:
    """Devuelve (texto completo, número de páginas) del PDF."""
    try:
        lector = PdfReader(str(ruta))
    except Exception as exc:  # PDF corrupto, cifrado, etc.
        raise PDFAnalysisError(f"No se pudo abrir el PDF '{ruta.name}': {exc}") from exc

    paginas = []
    for pagina in lector.pages:
        try:
            paginas.append(pagina.extract_text() or "")
        except Exception:
            paginas.append("")  # página ilegible: continuar con el resto
    texto = "\n".join(paginas)
    if not texto.strip():
        raise PDFAnalysisError(
            f"El PDF '{ruta.name}' no contiene texto extraíble "
            "(puede ser un escaneo sin OCR)."
        )
    return texto, len(lector.pages)


def _limpiar_parrafos(texto: str) -> list[str]:
    """Normaliza el texto en una lista de párrafos limpios."""
    # Unir palabras cortadas por guion al final de línea
    texto = re.sub(r"-\n(\w)", r"\1", texto)
    bloques = re.split(r"\n\s*\n", texto)
    parrafos = []
    for bloque in bloques:
        limpio = " ".join(bloque.split())
        if len(limpio.split()) >= 3:
            parrafos.append(limpio)
    return parrafos


def _segmentar_por_encabezados(texto: str) -> list[tuple[str, list[str]]]:
    """Divide el texto en (título, párrafos) usando encabezados detectados."""
    secciones: list[tuple[str, list[str]]] = []
    titulo_actual = None
    lineas_actuales: list[str] = []

    for linea in texto.splitlines():
        if _es_encabezado(linea):
            if titulo_actual is not None and lineas_actuales:
                secciones.append((titulo_actual, _limpiar_parrafos("\n".join(lineas_actuales))))
            titulo_actual = re.sub(r"^\s*[\d\.\)\-:IVXLC]+\s*", "", linea.strip()) or linea.strip()
            lineas_actuales = []
        elif titulo_actual is not None:
            lineas_actuales.append(linea)

    if titulo_actual is not None and lineas_actuales:
        secciones.append((titulo_actual, _limpiar_parrafos("\n".join(lineas_actuales))))

    # Descartar secciones vacías
    return [(t, p) for t, p in secciones if p]


def _segmentar_por_bloques(parrafos: list[str], n_temas: int) -> list[tuple[str, list[str]]]:
    """Respaldo: divide los párrafos en n bloques de tamaño similar."""
    n_temas = min(n_temas, len(parrafos)) or 1
    tamano = max(1, len(parrafos) // n_temas)
    secciones = []
    for i in range(0, len(parrafos), tamano):
        bloque = parrafos[i : i + tamano]
        # El título del bloque es el inicio de su primer párrafo
        titulo = " ".join(bloque[0].split()[:8]) + "…"
        secciones.append((titulo, bloque))
    return secciones[:n_temas] if len(secciones) > n_temas else secciones


def analizar_pdf(nombre_pdf: str) -> ResultadoAnalisis:
    """
    Punto de entrada del módulo: analiza un PDF de la carpeta de entrada y
    devuelve sus temas segmentados (mínimo settings.MINIMO_TEMAS_POR_PDF,
    siempre que el documento tenga contenido suficiente).
    """
    ruta = settings.DIR_PDFS / nombre_pdf
    if not ruta.exists():
        disponibles = [p.name for p in settings.DIR_PDFS.glob("*.pdf")]
        raise PDFAnalysisError(
            f"No existe el PDF '{nombre_pdf}' en {settings.DIR_PDFS}. "
            f"PDFs disponibles: {disponibles or 'ninguno'}"
        )

    texto, paginas = _extraer_texto(ruta)
    pdf_hash = hashlib.sha256(ruta.read_bytes()).hexdigest()[:16]

    secciones = _segmentar_por_encabezados(texto)
    if len(secciones) < settings.MINIMO_TEMAS_POR_PDF:
        # No hay suficientes encabezados: usar segmentación por bloques
        parrafos = _limpiar_parrafos(texto)
        secciones = _segmentar_por_bloques(parrafos, settings.MINIMO_TEMAS_POR_PDF)

    temas = []
    for i, (titulo, parrafos) in enumerate(secciones, start=1):
        tema_id = hashlib.sha256(f"{pdf_hash}:{i}:{titulo}".encode()).hexdigest()[:12]
        temas.append(Tema(id=tema_id, numero=i, titulo=titulo, parrafos=parrafos))

    if not temas:
        raise PDFAnalysisError(f"No se pudo segmentar contenido útil de '{nombre_pdf}'.")

    return ResultadoAnalisis(
        pdf=nombre_pdf,
        pdf_hash=pdf_hash,
        paginas=paginas,
        palabras_totales=len(texto.split()),
        temas=temas,
    )
