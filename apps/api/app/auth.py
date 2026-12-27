import base64, hashlib, hmac, json, time
from fastapi import Depends, HTTPException, Header
from argon2 import PasswordHasher
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload
from .config import get_settings
from .db import get_db
from .models import User, Tenant

password_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return password_hasher.verify(password_hash, password)
    except Exception:
        return False


def create_token(user: User) -> str:
    payload = {"sub": user.id, "tenant_id": user.tenant_id, "exp": int(time.time()) + 86400}
    raw = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode().rstrip("=")
    sig = hmac.new(get_settings().app_secret.encode(), raw.encode(), hashlib.sha256).hexdigest()
    return f"{raw}.{sig}"


def get_user_by_token(token: str, db: Session) -> User:
    if not token:
        raise HTTPException(401, "Autenticación requerida")
    try:
        raw, sig = token.split(".", 1)
        expected = hmac.new(get_settings().app_secret.encode(), raw.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            raise ValueError()
        payload = json.loads(base64.urlsafe_b64decode(raw + "=="))
        if payload["exp"] < time.time():
            raise ValueError()
    except Exception as exc:
        raise HTTPException(401, "Sesión inválida o vencida") from exc
    user = db.scalar(
        select(User)
        .options(joinedload(User.profile), joinedload(User.tenant))
        .where(User.id == payload["sub"])
    )
    if not user or not user.is_active or user.tenant_id != payload["tenant_id"]:
        raise HTTPException(401, "Usuario no disponible")
    # Empresa suspendida → rechazar
    if user.tenant and not user.tenant.is_active:
        raise HTTPException(403, "La empresa está suspendida")
    return user


def get_current_user(authorization: str | None = Header(default=None), db: Session = Depends(get_db)) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Autenticación requerida")
    user = get_user_by_token(authorization.split(" ", 1)[1], db)
    # Fijar tenant_id en la sesión para la guarda del ORM (Fase 2)
    db.info["tenant_id"] = user.tenant_id
    return user
