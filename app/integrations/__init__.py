"""
Paquete de integraciones externas (HeyGen, ElevenLabs, Claude).

Incluye el reporte central de credenciales: al final de cada sesión, el
sistema indica exactamente qué claves o configuraciones faltan para activar
la integración completa.
"""

from __future__ import annotations

from app.config import settings


class IntegracionNoConfigurada(Exception):
    """La integración aún no tiene sus credenciales configuradas."""

    def __init__(self, servicio: str, faltantes: list[str]):
        self.servicio = servicio
        self.faltantes = faltantes
        super().__init__(f"{servicio} no configurado. Faltan: {', '.join(faltantes)}")


def credenciales_faltantes_heygen() -> list[str]:
    faltantes = []
    if not settings.HEYGEN_API_KEY:
        faltantes.append("HEYGEN_API_KEY")
    if not settings.HEYGEN_AVATAR_ID:
        faltantes.append("HEYGEN_AVATAR_ID")
    return faltantes


def credenciales_faltantes_elevenlabs() -> list[str]:
    faltantes = []
    if not settings.ELEVENLABS_API_KEY:
        faltantes.append("ELEVENLABS_API_KEY")
    if not settings.ELEVENLABS_VOICE_ID:
        faltantes.append("ELEVENLABS_VOICE_ID")
    return faltantes


def informe_credenciales() -> dict:
    """
    Informe completo del estado de las integraciones. Se incluye en la
    respuesta de cada sesión de procesamiento para que sepas exactamente
    qué falta para activar el pipeline completo.
    """
    heygen = credenciales_faltantes_heygen()
    eleven = credenciales_faltantes_elevenlabs()
    claude_activo = bool(settings.ANTHROPIC_API_KEY)

    return {
        "heygen": {
            "activo": not heygen,
            "faltante": heygen,
            "instrucciones": (
                "Obtén tu API key en https://app.heygen.com (Settings > API) y el "
                "avatar_id de tu avatar. Añádelos al archivo .env como "
                "HEYGEN_API_KEY y HEYGEN_AVATAR_ID."
            ) if heygen else "Listo para generar videos de avatar.",
        },
        "elevenlabs": {
            "activo": not eleven,
            "faltante": eleven,
            "instrucciones": (
                "Obtén tu API key en https://elevenlabs.io (Profile > API Keys) y el "
                "voice_id de tu voz clonada (endpoint /v1/voices). Añádelos al .env "
                "como ELEVENLABS_API_KEY y ELEVENLABS_VOICE_ID."
            ) if eleven else "Listo para generar audio con voz clonada.",
        },
        "claude_guionizacion": {
            "activo": claude_activo,
            "faltante": [] if claude_activo else ["ANTHROPIC_API_KEY (opcional)"],
            "instrucciones": (
                "Opcional: con una API key de https://console.anthropic.com los guiones "
                "se generan con IA (mayor calidad narrativa). Sin ella, se usa el motor "
                "de plantillas incluido."
            ) if not claude_activo else "Guionización con IA activa.",
        },
        "autenticacion": {
            "activo": bool(settings.APP_API_KEY),
            "faltante": [] if settings.APP_API_KEY else ["APP_API_KEY"],
            "instrucciones": (
                "⚠️ Define APP_API_KEY antes de desplegar públicamente para proteger "
                "la API y el panel. Sin ella, cualquiera puede usar el servicio."
            ) if not settings.APP_API_KEY else "API y panel protegidos con API key.",
        },
        "pipeline_completo_activo": not heygen and not eleven,
    }
