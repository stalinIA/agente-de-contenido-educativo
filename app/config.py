"""
Configuración central del sistema.

Todas las variables se leen desde el entorno (o un archivo .env en desarrollo).
Las claves de API son opcionales en esta fase: el sistema funciona en modo
"preparación" y reporta exactamente qué falta para activar cada integración.
"""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Raíz del proyecto (carpeta que contiene app/)
BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- Claves de API externas (se entregan al final; hoy pueden estar vacías) ---
    HEYGEN_API_KEY: str = ""
    HEYGEN_AVATAR_ID: str = ""  # ID del avatar de SLVERA en HeyGen

    ELEVENLABS_API_KEY: str = ""
    ELEVENLABS_VOICE_ID: str = ""  # ID de la voz clonada en ElevenLabs

    # Motor opcional de guionización con IA (Claude). Si está vacío, se usa el
    # motor de plantillas incluido, que no requiere ninguna clave.
    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = "claude-opus-4-8"

    # --- Autenticación (protege API y dashboard en despliegue público) ---
    # Si está vacía, la autenticación queda DESACTIVADA (solo para desarrollo
    # local). En Railway DEBES definir APP_API_KEY.
    APP_API_KEY: str = ""

    # URL pública del servicio (para enlaces en notificaciones y para exponer
    # el audio a HeyGen). En Railway se autocompleta con el dominio generado.
    PUBLIC_BASE_URL: str = ""

    # --- Notificaciones por email (SMTP) ---
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = ""              # remitente; por defecto usa SMTP_USER
    NOTIFICAR_EMAIL: str = ""        # destinatario por defecto de los avisos

    # --- Notificaciones por WhatsApp (Twilio, opcional) ---
    TWILIO_ACCOUNT_SID: str = ""
    TWILIO_AUTH_TOKEN: str = ""
    TWILIO_WHATSAPP_FROM: str = ""   # ej. "whatsapp:+14155238886"
    TWILIO_WHATSAPP_TO: str = ""     # ej. "whatsapp:+52155..."

    # --- Módulo de tendencias ---
    TRENDS_INTERVAL_HORAS: int = 12
    TRENDS_PAISES: str = "CA,US,ES,AU"   # códigos ISO para Google Trends
    TRENDS_TERMINOS: str = (
        "visa de estudiante,beca,estudiar en el extranjero,"
        "permiso de estudios,study visa,student visa"
    )

    # --- Procesos en segundo plano (se desactivan en tests) ---
    WORKER_ENABLED: bool = True
    SCHEDULER_ENABLED: bool = True

    # --- Reglas de negocio ---
    MAX_VIDEOS_POR_SESION: int = 2          # máximo de videos por sesión/día
    MINUTOS_MINIMOS_VIDEO: int = 10         # duración mínima de cada video
    PALABRAS_POR_MINUTO: int = 150          # ritmo de narración estimado del avatar
    MINIMO_TEMAS_POR_PDF: int = 5           # segmentación mínima exigida por PDF

    # --- Especificación de salida del video final (formato YouTube estándar) ---
    VIDEO_ANCHO: int = 1920
    VIDEO_ALTO: int = 1080
    VIDEO_FPS: int = 30
    VIDEO_CODEC: str = "h264"
    AUDIO_CODEC: str = "aac"
    VIDEO_CONTENEDOR: str = "mp4"

    # --- Rutas de trabajo ---
    DIR_PDFS: Path = BASE_DIR / "pdfs"          # PDFs de entrada
    DIR_DATOS: Path = BASE_DIR / "data"         # registro de sesión (JSON)
    DIR_SALIDA: Path = BASE_DIR / "output"      # guiones y videos generados

    @property
    def palabras_minimas_guion(self) -> int:
        """Palabras necesarias para cubrir la duración mínima del video."""
        return self.MINUTOS_MINIMOS_VIDEO * self.PALABRAS_POR_MINUTO


settings = Settings()

# Crear los directorios de trabajo si no existen
for _dir in (settings.DIR_PDFS, settings.DIR_DATOS, settings.DIR_SALIDA):
    _dir.mkdir(parents=True, exist_ok=True)
