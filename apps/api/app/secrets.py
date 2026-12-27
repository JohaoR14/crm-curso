import base64
import hashlib
import json
import logging
from cryptography.fernet import Fernet
from .config import get_settings

logger = logging.getLogger(__name__)


def _fernet() -> Fernet:
    key = base64.urlsafe_b64encode(hashlib.sha256(get_settings().app_secret.encode()).digest())
    return Fernet(key)


def encrypt_credentials(credentials: dict[str, str]) -> str:
    return _fernet().encrypt(json.dumps(credentials, separators=(",", ":")).encode()).decode()


def decrypt_credentials(value: str | None) -> dict[str, str]:
    if not value:
        return {}
    try:
        return json.loads(_fernet().decrypt(value.encode()).decode())
    except Exception:
        logger.warning(
            "No se pudo descifrar credenciales (¿cambió APP_SECRET?). "
            "Reingresa las credenciales del canal en Ajustes."
        )
        try: return json.loads(value)
        except Exception: return {}
