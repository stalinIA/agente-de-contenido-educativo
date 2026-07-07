"""
Módulo de guionización.

Convierte un tema extraído del PDF en un guion de video de mínimo 10 minutos,
siguiendo buenas prácticas de retención de audiencia:

  - Gancho en los primeros 15 segundos.
  - Storytelling y transiciones naturales entre bloques.
  - Preguntas retóricas con pausas marcadas.
  - CTA intermedio (~mitad del video) y cierre con llamado a acción.
  - Frases cortas y pausas [pausa] para narración natural del avatar de IA.
  - Marcas de tiempo estimadas por sección (a PALABRAS_POR_MINUTO).

Dispone de dos motores:

  1. "plantillas" (por defecto): determinista, no requiere ninguna clave de API.
  2. "claude" (opcional): si ANTHROPIC_API_KEY está configurada, genera el
     guion con la API de Claude para máxima calidad narrativa. Si la llamada
     falla, se hace fallback automático al motor de plantillas.
"""

from __future__ import annotations

import re
import textwrap
from dataclasses import dataclass, field

from app.config import settings
from app.modules.pdf_analyzer import Tema

# Segundos que consume una palabra al ritmo configurado
_SEG_POR_PALABRA = 60.0 / settings.PALABRAS_POR_MINUTO


# --- Modelo del guion ----------------------------------------------------------

@dataclass
class SeccionGuion:
    nombre: str
    texto: str
    inicio_seg: float = 0.0

    @property
    def palabras(self) -> int:
        return len(self.texto.split())

    @property
    def duracion_seg(self) -> float:
        return self.palabras * _SEG_POR_PALABRA

    @property
    def marca_tiempo(self) -> str:
        m, s = divmod(int(self.inicio_seg), 60)
        return f"{m:02d}:{s:02d}"


@dataclass
class Guion:
    tema_id: str
    titulo_video: str
    motor: str                              # "plantillas" o "claude"
    secciones: list[SeccionGuion] = field(default_factory=list)

    @property
    def palabras_totales(self) -> int:
        return sum(s.palabras for s in self.secciones)

    @property
    def duracion_estimada_min(self) -> float:
        return round(self.palabras_totales / settings.PALABRAS_POR_MINUTO, 1)

    def recalcular_marcas(self) -> None:
        """Asigna la marca de tiempo de inicio a cada sección en orden."""
        t = 0.0
        for seccion in self.secciones:
            seccion.inicio_seg = t
            t += seccion.duracion_seg

    def texto_completo(self) -> str:
        """Guion completo en texto plano, con marcas de tiempo por sección."""
        self.recalcular_marcas()
        lineas = [
            f"GUION DE VIDEO — {self.titulo_video}",
            f"Duración estimada: {self.duracion_estimada_min} minutos "
            f"({self.palabras_totales} palabras a {settings.PALABRAS_POR_MINUTO} ppm)",
            f"Motor de guionización: {self.motor}",
            "=" * 72,
        ]
        for seccion in self.secciones:
            lineas.append("")
            lineas.append(f"[{seccion.marca_tiempo}] ── {seccion.nombre.upper()} ──")
            lineas.append(textwrap.fill(seccion.texto, width=88))
        return "\n".join(lineas)


# --- Utilidades de estilo para narración por avatar -----------------------------

_CONECTORES = {"y", "pero", "porque", "aunque", "mientras", "cuando", "donde"}


def _frases_cortas(texto: str, max_palabras: int = 24) -> str:
    """
    Divide frases demasiado largas en frases más cortas para que el avatar
    las narre con naturalidad. Solo corta en puntos naturales: una coma o
    justo antes de un conector ("y", "pero", "porque"...). Si la frase no
    tiene un punto de corte natural, se deja intacta.
    """
    resultado = []
    for frase in re.split(r"(?<=[.!?])\s+", texto.strip()):
        palabras = frase.split()
        while len(palabras) > max_palabras:
            corte = None
            # 1) Preferir una coma cercana al límite
            for i in range(max_palabras, 5, -1):
                if palabras[i - 1].endswith(","):
                    corte = i
                    break
            # 2) Si no hay coma, cortar antes de un conector
            if corte is None:
                for i in range(max_palabras, 5, -1):
                    if palabras[i].lower() in _CONECTORES:
                        corte = i
                        break
            if corte is None:
                break  # sin punto de corte natural: dejar la frase como está
            trozo = " ".join(palabras[:corte]).rstrip(",")
            resultado.append(trozo + ".")
            resto = palabras[corte:]
            if resto:
                resto[0] = resto[0].capitalize()
            palabras = resto
        if palabras:
            resultado.append(" ".join(palabras))
    return " ".join(resultado)


def _con_pausa(texto: str) -> str:
    """Añade una marca de pausa natural al final de una pregunta retórica."""
    return f"{texto} [pausa]"


# --- Motor 1: plantillas (sin claves de API) ------------------------------------

_ELABORACIONES = [
    (
        "Consejo del asesor",
        "Mi consejo como asesor educativo es simple: {punto} "
        "No dejes este paso para el final. [pausa] "
        "He acompañado a cientos de estudiantes latinoamericanos en este proceso, "
        "y los que se preparan con tiempo siempre tienen mejores resultados.",
    ),
    (
        "Error común",
        "Ahora, déjame contarte un error que veo constantemente. [pausa] "
        "Muchos estudiantes ignoran este detalle: {punto} "
        "Y cuando se dan cuenta, ya perdieron tiempo y dinero. "
        "Tú no tienes por qué pasar por eso si te preparas desde hoy.",
    ),
    (
        "Ejemplo real",
        "Te pongo un ejemplo real, de esos que veo cada semana en mis asesorías. [pausa] "
        "Imagina a un estudiante que ya tiene todo listo, pero olvida justamente esto: {punto} "
        "Ese pequeño descuido puede retrasar todo el proceso. "
        "Por eso quiero que lo tengas clarísimo antes de continuar.",
    ),
    (
        "Reflexión",
        "Y aquí quiero que te detengas un segundo y pienses. [pausa] "
        "¿Ya tienes resuelto este punto en tu propio proceso? [pausa] "
        "Recuerda: {punto} "
        "Anótalo, porque en la práctica marca la diferencia entre una visa aprobada y una rechazada.",
    ),
]

_PREGUNTAS_RETORICAS = [
    "¿Te habías planteado esto antes? [pausa]",
    "¿Sabías que este punto detiene a muchísimos solicitantes? [pausa]",
    "¿Ya tienes este requisito bajo control? [pausa]",
    "¿Ves por qué este detalle es tan importante? [pausa]",
]


def _generar_con_plantillas(tema: Tema, pdf_nombre: str) -> Guion:
    """Genera el guion completo con el motor de plantillas."""
    objetivo_palabras = settings.palabras_minimas_guion
    titulo_video = tema.titulo.rstrip("…").strip().capitalize()

    guion = Guion(tema_id=tema.id, titulo_video=titulo_video, motor="plantillas")

    # 1) GANCHO — primeros 15 segundos
    guion.secciones.append(SeccionGuion(
        nombre="Gancho",
        texto=_frases_cortas(
            f"Detente un momento antes de seguir con tu día. [pausa] "
            f"Lo que voy a contarte sobre {titulo_video.lower()} puede ser la diferencia "
            f"entre lograr tu sueño de estudiar en el extranjero, o quedarte en el intento. "
            f"Y lo mejor: te lo voy a explicar paso a paso, sin tecnicismos. Quédate conmigo."
        ),
    ))

    # 2) INTRODUCCIÓN
    guion.secciones.append(SeccionGuion(
        nombre="Introducción",
        texto=_frases_cortas(
            "Hola, bienvenido a un nuevo video de SLVERA Education Advisor. "
            "Soy tu asesor educativo internacional, y mi misión es ayudarte a estudiar "
            "en el extranjero con información clara y verificada. [pausa] "
            f"Hoy vamos a profundizar en un tema clave: {titulo_video.lower()}. "
            "Al final del video vas a tener una idea muy clara de qué necesitas, "
            "cómo prepararlo, y qué errores evitar. [pausa] "
            "Y quédate hasta el final, porque voy a compartirte un consejo "
            "que casi nadie menciona y que puede ahorrarte semanas de trámites."
        ),
    ))

    # 3) BLOQUES DE CONTENIDO a partir de los párrafos del PDF
    parrafos = tema.parrafos or [tema.titulo]
    n_bloques = max(3, min(6, len(parrafos)))
    tamano = max(1, len(parrafos) // n_bloques)
    bloques = [parrafos[i : i + tamano] for i in range(0, len(parrafos), tamano)]

    transiciones = [
        "Empecemos por lo primero.",
        "Ahora vamos con el siguiente punto, y presta atención porque aquí está el corazón del tema.",
        "Sigamos avanzando, que esto se pone cada vez más interesante.",
        "Muy bien. El siguiente punto es de los que más dudas generan en mis asesorías.",
        "Vamos con otro aspecto que no puedes pasar por alto.",
        "Y llegamos a un punto que muchos descubren demasiado tarde.",
    ]

    for i, bloque in enumerate(bloques):
        contenido = _frases_cortas(" ".join(bloque))
        pregunta = _PREGUNTAS_RETORICAS[i % len(_PREGUNTAS_RETORICAS)]
        texto = (
            f"{transiciones[i % len(transiciones)]} [pausa] "
            f"{contenido} [pausa] {pregunta}"
        )
        guion.secciones.append(SeccionGuion(nombre=f"Bloque {i + 1}", texto=texto))

    # 4) CTA INTERMEDIO — insertarlo hacia la mitad de los bloques
    cta_intermedio = SeccionGuion(
        nombre="CTA intermedio",
        texto=_frases_cortas(
            "Antes de continuar, un favor rápido. [pausa] "
            "Si esta información te está sirviendo, dale me gusta al video y suscríbete al canal. "
            "Eso me ayuda a seguir creando contenido gratuito para estudiantes como tú. [pausa] "
            "Y si quieres ir un paso más allá, en la descripción encuentras el enlace "
            "a nuestra comunidad en Skool, donde resolvemos dudas todos los días. "
            "Ahora sí, sigamos."
        ),
    )
    mitad = 2 + max(1, len(bloques) // 2)  # después del gancho + intro + mitad de bloques
    guion.secciones.insert(mitad + 1, cta_intermedio)

    # 5) EXPANSIÓN: añadir elaboraciones hasta alcanzar la duración mínima
    puntos_clave = [
        " ".join(p.split()[:20]).rstrip(".,;") + "."
        for p in parrafos
    ]
    i = 0
    # Índice para insertar antes del cierre (que aún no existe: al final actual)
    while guion.palabras_totales < objetivo_palabras and puntos_clave:
        nombre, plantilla = _ELABORACIONES[i % len(_ELABORACIONES)]
        punto = puntos_clave[i % len(puntos_clave)]
        # Minúscula inicial para integrarlo en la frase de la plantilla
        punto_integrado = punto[0].lower() + punto[1:] if punto else punto
        guion.secciones.append(SeccionGuion(
            nombre=f"Profundización — {nombre}",
            texto=_frases_cortas(plantilla.format(punto=punto_integrado)),
        ))
        i += 1
        if i > 60:  # tope de seguridad contra bucles infinitos
            break

    # 6) RECAPITULACIÓN
    resumen_titulos = ", ".join(f"punto {n}" for n in range(1, len(bloques) + 1))
    guion.secciones.append(SeccionGuion(
        nombre="Recapitulación",
        texto=_frases_cortas(
            f"Hagamos un repaso rápido de lo que vimos hoy sobre {titulo_video.lower()}. [pausa] "
            f"Recorrimos {resumen_titulos}, y te compartí consejos prácticos, "
            "errores comunes y ejemplos reales de mis asesorías. [pausa] "
            "¿Cuál de estos puntos te pareció más útil? [pausa] "
            "Déjamelo en los comentarios, porque leo cada uno y me ayuda a preparar los próximos videos."
        ),
    ))

    # 7) CIERRE CON LLAMADO A ACCIÓN
    guion.secciones.append(SeccionGuion(
        nombre="Cierre y CTA final",
        texto=_frases_cortas(
            "Y el consejo final que te prometí al inicio es este. [pausa] "
            "No esperes a tener todo perfecto para empezar tu proceso. "
            "Empieza hoy con lo que tienes, y ajusta en el camino con acompañamiento profesional. [pausa] "
            "Si quieres que te acompañe personalmente, agenda tu asesoría con SLVERA Education Advisor "
            "en el enlace de la descripción, y únete a nuestra comunidad en Skool. [pausa] "
            "Suscríbete, activa la campanita, y nos vemos en el próximo video. "
            "Recuerda: tu futuro académico empieza con una buena decisión hoy. ¡Hasta pronto!"
        ),
    ))

    guion.recalcular_marcas()
    return guion


# --- Motor 2: Claude (opcional, requiere ANTHROPIC_API_KEY) ---------------------

_PROMPT_CLAUDE = """\
Eres el guionista principal de SLVERA Education Advisor, un asesor educativo
internacional que ayuda a estudiantes latinoamericanos a estudiar en el extranjero.

Escribe un guion COMPLETO de video de YouTube en español, para ser narrado por un
avatar de IA, sobre el siguiente tema extraído de un documento oficial:

TÍTULO: {titulo}

CONTENIDO FUENTE (usa esta información como base factual, no inventes requisitos):
{contenido}

REQUISITOS DEL GUION:
- Duración mínima: {minutos} minutos de narración (~{palabras} palabras a 150 ppm). NO menos.
- Gancho potente en los primeros 15 segundos.
- Storytelling: ejemplos y mini-historias de estudiantes (sin nombres reales).
- Preguntas retóricas seguidas de la marca [pausa].
- Un CTA intermedio hacia la mitad (like, suscripción, comunidad en Skool).
- Cierre con recapitulación y llamado a acción (asesoría SLVERA, Skool, suscripción).
- Frases cortas (máximo ~22 palabras) y marcas [pausa] para narración natural del avatar.
- Estructura el guion en secciones con encabezados: Gancho, Introducción, Bloque 1..N,
  CTA intermedio, Recapitulación, Cierre y CTA final.

FORMATO DE SALIDA: para cada sección escribe una línea "### <nombre de la sección>"
seguida del texto de narración de esa sección. No incluyas nada más.
"""


def _generar_con_claude(tema: Tema, pdf_nombre: str) -> Guion:
    """
    Genera el guion con la API de Claude (streaming, por la longitud del texto).
    Lanza excepción si la clave no está configurada o la llamada falla:
    el llamador decide el fallback.
    """
    import anthropic  # import local: solo se usa si hay clave configurada

    client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY)
    prompt = _PROMPT_CLAUDE.format(
        titulo=tema.titulo,
        contenido=tema.contenido[:30000],
        minutos=settings.MINUTOS_MINIMOS_VIDEO,
        palabras=settings.palabras_minimas_guion,
    )

    with client.messages.stream(
        model=settings.ANTHROPIC_MODEL,
        max_tokens=16000,
        thinking={"type": "adaptive"},
        messages=[{"role": "user", "content": prompt}],
    ) as stream:
        respuesta = stream.get_final_message()

    texto = next((b.text for b in respuesta.content if b.type == "text"), "")
    if not texto.strip():
        raise RuntimeError("La API de Claude devolvió una respuesta vacía.")

    # Parsear las secciones "### Nombre"
    guion = Guion(tema_id=tema.id, titulo_video=tema.titulo, motor="claude")
    partes = re.split(r"^###\s*(.+)$", texto, flags=re.MULTILINE)
    # partes = [preambulo, nombre1, texto1, nombre2, texto2, ...]
    for i in range(1, len(partes) - 1, 2):
        nombre, cuerpo = partes[i].strip(), " ".join(partes[i + 1].split())
        if cuerpo:
            guion.secciones.append(SeccionGuion(nombre=nombre, texto=cuerpo))

    if not guion.secciones:
        raise RuntimeError("No se pudieron parsear secciones del guion generado por Claude.")

    guion.recalcular_marcas()
    return guion


# --- Punto de entrada del módulo -------------------------------------------------

def generar_guion(tema: Tema, pdf_nombre: str) -> Guion:
    """
    Genera el guion de un tema. Usa Claude si hay ANTHROPIC_API_KEY configurada;
    en caso contrario (o si Claude falla), usa el motor de plantillas.
    """
    if settings.ANTHROPIC_API_KEY:
        try:
            return _generar_con_claude(tema, pdf_nombre)
        except Exception:
            # Fallback silencioso pero registrado en el campo `motor` del guion
            pass
    return _generar_con_plantillas(tema, pdf_nombre)
