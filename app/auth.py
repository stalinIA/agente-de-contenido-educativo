"""
Autenticación por API key.

Protege la API y el panel para el despliegue público. Diseño:

  * Si `APP_API_KEY` está definida, se EXIGE en cada petición protegida. Se
    acepta por tres vías (en este orden): cabecera `X-API-Key`, parámetro de
    consulta `?api_key=` (cómodo para enlaces de descarga y el panel) o cookie
    `api_key` (que fija el panel tras el login).
  * Si `APP_API_KEY` está vacía, la autenticación queda DESACTIVADA. Es útil en
    desarrollo local, pero en producción DEBES definirla; el sistema lo advierte
    en los logs de arranque y en el endpoint /credenciales.

Uso: añadir `dependencies=[Depends(requiere_api_key)]` a los routers protegidos.
"""

from __future__ import annotations

import secrets

from fastapi import Cookie, Header, HTTPException, Query, status

from app.config import settings


def auth_activa() -> bool:
    return bool(settings.APP_API_KEY)


def requiere_api_key(
    x_api_key: str | None = Header(default=None),
    api_key: str | None = Query(default=None),
    api_key_cookie: str | None = Cookie(default=None, alias="api_key"),
) -> None:
    """Dependencia FastAPI: valida la API key si la autenticación está activa."""
    if not auth_activa():
        return  # autenticación desactivada (solo desarrollo)

    provista = x_api_key or api_key or api_key_cookie or ""
    # Comparación en tiempo constante para no filtrar la clave por temporización
    if not secrets.compare_digest(provista, settings.APP_API_KEY):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key inválida o ausente. Envíala en la cabecera X-API-Key.",
        )


def verificar_credencial(clave: str) -> bool:
    """Comprueba una API key (para el endpoint de login del panel)."""
    if not auth_activa():
        return True
    return secrets.compare_digest(clave or "", settings.APP_API_KEY)
