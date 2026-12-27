"""Claves de servicios externos (Anthropic, Deepgram) configurables desde el panel.

Se guardan cifradas por empresa en `ai_settings.api_keys_encrypted` (mismo cifrado
que las credenciales de los canales). Si no hay clave en el panel se usa la variable
de entorno (ANTHROPIC_API_KEY / DEEPGRAM_API_KEY) como respaldo.
"""
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import SessionLocal
from ..models import AiSettings
from ..secrets import decrypt_credentials, encrypt_credentials

KEY_NAMES = ("anthropic", "deepgram")


def _stored_keys(db: Session, tenant_id: str) -> dict[str, str]:
    row = db.get(AiSettings, tenant_id)
    if not row or not row.api_keys_encrypted:
        return {}
    return decrypt_credentials(row.api_keys_encrypted)


def _env_key(name: str) -> str:
    s = get_settings()
    return {"anthropic": s.anthropic_api_key, "deepgram": s.deepgram_api_key}.get(name, "") or ""


def get_api_key(db: Session | None, tenant_id: str | None, name: str) -> str:
    """Clave efectiva: la del panel si existe, si no la del entorno."""
    if tenant_id:
        if db is None:
            with SessionLocal() as own:
                own.info["tenant_id"] = tenant_id
                stored = _stored_keys(own, tenant_id)
        else:
            stored = _stored_keys(db, tenant_id)
        if stored.get(name):
            return stored[name]
    return _env_key(name)


def set_api_key(row: AiSettings, name: str, value: str | None) -> None:
    """Guarda (o borra, si value es "") una clave en la fila de ajustes IA. None = no tocar."""
    if value is None:
        return
    keys = decrypt_credentials(row.api_keys_encrypted) if row.api_keys_encrypted else {}
    value = value.strip()
    if value:
        keys[name] = value
    else:
        keys.pop(name, None)
    row.api_keys_encrypted = encrypt_credentials(keys) if keys else None


def key_status(db: Session, tenant_id: str, name: str) -> dict:
    """Estado para el panel: nunca devuelve la clave, solo si existe y sus últimos 4 caracteres."""
    stored = _stored_keys(db, tenant_id).get(name, "")
    env = _env_key(name)
    if stored:
        return {"configured": True, "source": "panel", "last4": stored[-4:]}
    if env:
        return {"configured": True, "source": "env", "last4": env[-4:]}
    return {"configured": False, "source": None, "last4": None}
