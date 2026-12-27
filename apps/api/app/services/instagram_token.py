"""Renovación del token de Instagram (API de Instagram con inicio de sesión de Instagram).

El token de larga duración (prefijo "IGAA...") dura 60 días. Se puede renovar por otros 60 días con
GET https://graph.instagram.com/refresh_access_token?grant_type=ig_refresh_token&access_token=...
siempre que tenga al menos 24 horas y no haya vencido. Si vence, ya no se puede renovar y hay que
generar uno nuevo en el panel de Meta.

Datos que se guardan dentro de las credenciales cifradas del canal (sin migraciones):
- token_saved_at:    cuándo se guardó o renovó el token actual (ISO 8601, UTC)
- token_expires_at:  cuándo vence (ISO 8601, UTC), si se conoce

`refresh_expiring_tokens(db)` está pensada para correr una vez al día desde el worker."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Channel
from ..secrets import decrypt_credentials, encrypt_credentials

logger = logging.getLogger(__name__)

REFRESH_URL = "https://graph.instagram.com/refresh_access_token"
RENEW_BEFORE = timedelta(days=15)
MIN_TOKEN_AGE = timedelta(hours=24)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def request_refresh(access_token: str) -> tuple[str, datetime]:
    """Pide un token nuevo a Instagram. Devuelve (token, vence). Lanza si Meta lo rechaza."""
    response = httpx.get(REFRESH_URL, params={"grant_type": "ig_refresh_token", "access_token": access_token}, timeout=20)
    if response.status_code >= 400:
        try:
            detail = (response.json().get("error") or {}).get("message") or response.text[:300]
        except ValueError:
            detail = response.text[:300]
        raise RuntimeError(f"Instagram rechazó la renovación ({response.status_code}): {detail}")
    data = response.json()
    new_token = data.get("access_token")
    if not new_token:
        raise RuntimeError("Instagram no devolvió un token nuevo")
    expires_in = int(data.get("expires_in") or 0) or 60 * 24 * 3600
    return str(new_token), _now() + timedelta(seconds=expires_in)


def try_learn_expiry(values: dict[str, Any]) -> dict[str, Any]:
    """Al guardar un canal de Instagram con token nuevo: intenta renovarlo de inmediato para conocer
    su vencimiento. Funciona si el token ya tiene más de 24 h (lo normal cuando se generó en el
    panel de Meta hace días); si es más nuevo, Instagram lo rechaza y el vencimiento queda sin
    conocer hasta la primera renovación automática. Nunca lanza."""
    values = {**values, "token_saved_at": _now().isoformat()}
    values.pop("token_expires_at", None)
    try:
        token, expires_at = request_refresh(values["access_token"])
    except Exception as exc:  # token de menos de 24 h, o sin conexión
        logger.info("Vencimiento del token de Instagram aún desconocido: %s", exc)
        return values
    values["access_token"] = token
    values["token_expires_at"] = expires_at.isoformat()
    return values


def needs_refresh(creds: dict[str, Any], now: datetime | None = None) -> bool:
    now = now or _now()
    if not creds.get("access_token"):
        return False
    expires_at = _parse(creds.get("token_expires_at"))
    if expires_at:
        if expires_at <= now:
            return False  # ya venció: no se puede renovar
        return expires_at - now < RENEW_BEFORE
    saved_at = _parse(creds.get("token_saved_at"))
    # Vencimiento desconocido: renovar si el token tiene más de 24 h (o si no se sabe su edad,
    # p. ej. canales guardados antes de esta versión).
    return saved_at is None or now - saved_at >= MIN_TOKEN_AGE


def refresh_expiring_tokens(db: Session) -> int:
    """Renueva los tokens de los canales de Instagram que vencen en menos de 15 días o cuyo
    vencimiento no se conoce y tienen más de 24 h. Guarda el token nuevo y su vencimiento en las
    credenciales cifradas. Devuelve cuántos renovó. Los errores se registran y no cortan el resto."""
    renewed = 0
    now = _now()
    channels = db.scalars(select(Channel).where(Channel.type == "instagram")).all()
    for channel in channels:
        try:
            creds = decrypt_credentials(channel.credentials_encrypted) if channel.credentials_encrypted else {}
            expires_at = _parse(creds.get("token_expires_at"))
            if creds.get("access_token") and expires_at and expires_at <= now:
                logger.error(
                    "Canal de Instagram %s (%s): el token venció el %s y ya no se puede renovar. "
                    "Genera uno nuevo en Meta y pégalo en Ajustes > Canales.",
                    channel.id, channel.display_name, expires_at.date(),
                )
                continue
            if not needs_refresh(creds, now):
                continue
            token, new_expiry = request_refresh(creds["access_token"])
            creds.update({"access_token": token, "token_expires_at": new_expiry.isoformat(), "token_saved_at": _now().isoformat()})
            channel.credentials_encrypted = encrypt_credentials(creds)
            db.commit()
            renewed += 1
            logger.info("Token de Instagram renovado para el canal %s (%s); vence el %s", channel.id, channel.display_name, new_expiry.date())
        except Exception:
            db.rollback()
            logger.exception("No se pudo renovar el token de Instagram del canal %s (%s)", channel.id, channel.display_name)
    return renewed
