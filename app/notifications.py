"""
Notificaciones cuando un video termina o falla.

Canales:
  1. Email (SMTP)   — canal por defecto, solo librería estándar.
  2. WhatsApp (Twilio, opcional) — si se configuran las credenciales de Twilio.

Decisión de arquitectura: se eligió EMAIL vía SMTP como canal principal por ser
el más simple y universal (funciona con Gmail + contraseña de aplicación, o con
cualquier proveedor SMTP como SendGrid/Mailgun) y sin dependencias extra.
WhatsApp queda como opción secundaria vía Twilio porque requiere una cuenta de
Twilio y un número aprobado, algo más laborioso de activar.

Todas las funciones degradan con elegancia: si el canal no está configurado,
no fallan; registran el motivo y devuelven False.
"""

from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage

import httpx

from app.config import settings

log = logging.getLogger("notificaciones")


def _email_configurado() -> bool:
    return bool(settings.SMTP_HOST and settings.SMTP_USER and settings.SMTP_PASSWORD)


def _whatsapp_configurado() -> bool:
    return bool(
        settings.TWILIO_ACCOUNT_SID
        and settings.TWILIO_AUTH_TOKEN
        and settings.TWILIO_WHATSAPP_FROM
        and settings.TWILIO_WHATSAPP_TO
    )


def enviar_email(asunto: str, cuerpo: str, destinatario: str | None = None) -> bool:
    """Envía un email por SMTP. Devuelve True si se envió."""
    destinatario = destinatario or settings.NOTIFICAR_EMAIL
    if not _email_configurado() or not destinatario:
        log.info("Email no enviado (SMTP o destinatario sin configurar): %s", asunto)
        return False

    mensaje = EmailMessage()
    mensaje["Subject"] = asunto
    mensaje["From"] = settings.SMTP_FROM or settings.SMTP_USER
    mensaje["To"] = destinatario
    mensaje.set_content(cuerpo)

    try:
        contexto = ssl.create_default_context()
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=30) as servidor:
            servidor.starttls(context=contexto)
            servidor.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            servidor.send_message(mensaje)
        log.info("Email enviado a %s: %s", destinatario, asunto)
        return True
    except Exception as exc:  # no romper el pipeline por un fallo de correo
        log.warning("Fallo al enviar email: %s", exc)
        return False


def enviar_whatsapp(cuerpo: str) -> bool:
    """Envía un WhatsApp por Twilio. Devuelve True si se envió."""
    if not _whatsapp_configurado():
        return False
    url = f"https://api.twilio.com/2010-04-01/Accounts/{settings.TWILIO_ACCOUNT_SID}/Messages.json"
    try:
        respuesta = httpx.post(
            url,
            auth=(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN),
            data={
                "From": settings.TWILIO_WHATSAPP_FROM,
                "To": settings.TWILIO_WHATSAPP_TO,
                "Body": cuerpo,
            },
            timeout=30.0,
        )
        respuesta.raise_for_status()
        log.info("WhatsApp enviado.")
        return True
    except Exception as exc:
        log.warning("Fallo al enviar WhatsApp: %s", exc)
        return False


def notificar_job(job: dict) -> dict:
    """
    Notifica el desenlace de un job (listo o error) por todos los canales
    configurados. Devuelve por qué canales se envió.
    """
    titulo = job.get("titulo") or job.get("pdf")
    base = settings.PUBLIC_BASE_URL.rstrip("/")
    enlace = f"{base}/panel" if base else "(configura PUBLIC_BASE_URL para el enlace)"

    if job.get("estado") == "listo":
        asunto = f"✅ Video listo: {titulo}"
        cuerpo = (
            f"Tu video sobre '{titulo}' terminó de generarse.\n\n"
            f"Archivo: {job.get('video_final_path')}\n"
            f"Panel: {enlace}\n\n"
            "— Agente de Contenido Educativo (SLVERA)"
        )
    else:
        asunto = f"❌ Falló la generación: {titulo}"
        cuerpo = (
            f"La generación del video sobre '{titulo}' falló.\n\n"
            f"Detalle: {job.get('error')}\n"
            f"Panel: {enlace}\n\n"
            "— Agente de Contenido Educativo (SLVERA)"
        )

    destinatario = job.get("notificar_email") or settings.NOTIFICAR_EMAIL
    return {
        "email": enviar_email(asunto, cuerpo, destinatario),
        "whatsapp": enviar_whatsapp(f"{asunto}\n{cuerpo}"),
    }


def estado_notificaciones() -> dict:
    """Estado de configuración de los canales (para /credenciales y el panel)."""
    return {
        "email": {
            "activo": _email_configurado(),
            "faltante": [] if _email_configurado() else [
                v for v in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD")
                if not getattr(settings, v)
            ],
        },
        "whatsapp": {
            "activo": _whatsapp_configurado(),
            "faltante": [] if _whatsapp_configurado() else [
                "TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN",
                "TWILIO_WHATSAPP_FROM", "TWILIO_WHATSAPP_TO",
            ],
        },
    }
