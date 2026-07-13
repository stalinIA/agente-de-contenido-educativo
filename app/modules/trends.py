"""
Módulo de investigación de tendencias.

Detecta temas de tendencia en educación internacional / visas de estudiante /
becas desde dos tipos de fuente y los guarda en la tabla `trends`, para que
luego alimenten la generación de guiones:

  1. Google Trends (vía pytrends, sin API key) — interés de búsqueda por término
     y por país.
  2. Fuentes públicas por RSS/Atom — noticias oficiales y del sector migratorio/
     educativo. Se parsean con la librería estándar (xml.etree), sin dependencias.

Todas las consultas degradan con elegancia: si la red está restringida o una
fuente falla (Google Trends suele limitar por tasa), se registra y se continúa
con las demás; el módulo nunca lanza excepción hacia el llamador.

Las fuentes RSS de abajo son ejemplos verificables y editables. Ajusta la lista
`FUENTES_RSS` a los sitios oficiales .gov de los países que te interesen.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from xml.etree import ElementTree as ET

import httpx

from app.config import settings
from app.db import get_conn

log = logging.getLogger("trends")

# Fuentes públicas de noticias migratorias/educativas (RSS o Atom).
# Editable: reemplaza o amplía con los feeds oficiales que necesites.
FUENTES_RSS = [
    ("Canadá — IRCC (inmigración)",
     "https://api.io.canada.ca/io-server/gc/news/en/v2?dept=departmentofcitizenshipandimmigration&type=newsreleases&sort=publishedDate&orderBy=desc&format=atom"),
    ("Sector — The PIE News (estudiantes internacionales)",
     "https://thepienews.com/feed/"),
    ("Sector — ICEF Monitor (educación internacional)",
     "https://monitor.icef.com/feed/"),
]


def _ahora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _guardar_tendencia(fuente: str, titulo: str, *, pais="", termino="", valor=None, url="") -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO trends (fuente, pais, termino, titulo, valor, url, capturado_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (fuente, pais, termino, titulo[:300], valor, url, _ahora()),
        )


# --- Fuente 1: Google Trends -----------------------------------------------------

def _investigar_google_trends() -> int:
    """Consulta el interés de los términos configurados por país. Devuelve nº guardados."""
    try:
        from pytrends.request import TrendReq  # import local: dependencia pesada
    except Exception as exc:
        log.warning("pytrends no disponible: %s", exc)
        return 0

    terminos = [t.strip() for t in settings.TRENDS_TERMINOS.split(",") if t.strip()]
    paises = [p.strip() for p in settings.TRENDS_PAISES.split(",") if p.strip()]
    guardados = 0

    try:
        pytrends = TrendReq(hl="es", tz=360, timeout=(10, 25))
    except Exception as exc:
        log.warning("No se pudo inicializar pytrends: %s", exc)
        return 0

    for pais in paises:
        # Google Trends acepta hasta 5 términos por consulta
        for i in range(0, len(terminos), 5):
            lote = terminos[i : i + 5]
            try:
                pytrends.build_payload(lote, timeframe="now 7-d", geo=pais)
                df = pytrends.interest_over_time()
                if df is None or df.empty:
                    continue
                for termino in lote:
                    if termino in df.columns:
                        valor = float(df[termino].tail(3).mean())
                        _guardar_tendencia(
                            "google_trends", termino, pais=pais,
                            termino=termino, valor=round(valor, 1),
                        )
                        guardados += 1
            except Exception as exc:
                log.warning("Google Trends falló (%s, %s): %s", pais, lote, exc)
    return guardados


# --- Fuente 2: RSS/Atom públicos --------------------------------------------------

def _parsear_feed(contenido: bytes) -> list[dict]:
    """Extrae (titulo, url) de un feed RSS 2.0 o Atom con la librería estándar."""
    entradas: list[dict] = []
    try:
        raiz = ET.fromstring(contenido)
    except ET.ParseError:
        return entradas

    # RSS 2.0: <rss><channel><item><title/><link/>
    for item in raiz.iter("item"):
        titulo = item.findtext("title") or ""
        enlace = item.findtext("link") or ""
        if titulo:
            entradas.append({"titulo": titulo.strip(), "url": enlace.strip()})

    # Atom: <feed><entry><title/><link href=.../>
    ns = "{http://www.w3.org/2005/Atom}"
    for entry in raiz.iter(f"{ns}entry"):
        titulo_el = entry.find(f"{ns}title")
        titulo = titulo_el.text if titulo_el is not None and titulo_el.text else ""
        enlace = ""
        for link in entry.findall(f"{ns}link"):
            if link.get("rel") in (None, "alternate"):
                enlace = link.get("href", "")
                break
        if titulo:
            entradas.append({"titulo": titulo.strip(), "url": enlace.strip()})

    return entradas


def _investigar_rss(max_por_fuente: int = 8) -> int:
    """Descarga y guarda titulares de las fuentes RSS/Atom. Devuelve nº guardados."""
    guardados = 0
    with httpx.Client(timeout=20.0, follow_redirects=True,
                      headers={"User-Agent": "SLVERA-TrendsBot/1.0"}) as client:
        for nombre, url in FUENTES_RSS:
            try:
                respuesta = client.get(url)
                respuesta.raise_for_status()
                for entrada in _parsear_feed(respuesta.content)[:max_por_fuente]:
                    _guardar_tendencia(
                        "rss", entrada["titulo"], termino=nombre, url=entrada["url"],
                    )
                    guardados += 1
            except Exception as exc:
                log.warning("Fuente RSS '%s' falló: %s", nombre, exc)
    return guardados


# --- API pública del módulo ------------------------------------------------------

def investigar_tendencias() -> dict:
    """
    Ejecuta la investigación completa (Google Trends + RSS) y persiste los
    hallazgos. Pensada para llamarse desde el planificador o bajo demanda.
    """
    google = _investigar_google_trends()
    rss = _investigar_rss()
    log.info("Investigación de tendencias: %d de Google Trends, %d de RSS.", google, rss)
    return {"google_trends": google, "rss": rss, "total": google + rss, "capturado_at": _ahora()}


def tendencias_recientes(limite: int = 30) -> list[dict]:
    """Devuelve las tendencias capturadas más recientes."""
    with get_conn() as conn:
        filas = conn.execute(
            "SELECT * FROM trends ORDER BY capturado_at DESC, id DESC LIMIT ?", (limite,)
        ).fetchall()
        return [dict(f) for f in filas]


def temas_sugeridos(limite: int = 10) -> list[str]:
    """
    Deriva ideas de temas de video a partir de las tendencias más recientes,
    listas para inspirar la generación de guiones.
    """
    ideas: list[str] = []
    for t in tendencias_recientes(limite * 3):
        titulo = t["titulo"]
        if t["fuente"] == "google_trends":
            ideas.append(f"Todo sobre \"{titulo}\": lo que un estudiante latino debe saber")
        else:
            ideas.append(titulo)
        if len(ideas) >= limite:
            break
    return ideas
