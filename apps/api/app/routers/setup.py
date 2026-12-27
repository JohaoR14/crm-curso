"""Configuración inicial (primer arranque).

Mientras no exista ningún usuario, el panel muestra un asistente que crea la empresa
y su usuario propietario. Después de eso, POST /api/setup queda bloqueado para siempre.
"""
import secrets
import threading
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..auth import hash_password
from ..db import get_db
from ..models import Channel, Tenant, User
from ..secrets import encrypt_credentials
from ..schemas import LoginResponse, SetupRequest, SetupStatusOut
from ..seed import ensure_default_profiles
from .auth import login_response

router = APIRouter(prefix="/api/setup", tags=["setup"])
_setup_lock = threading.Lock()


def _has_users(db: Session) -> bool:
    return db.scalar(select(User.id).limit(1)) is not None


@router.get("/status", response_model=SetupStatusOut)
def setup_status(db: Session = Depends(get_db)):
    return SetupStatusOut(needs_setup=not _has_users(db))


@router.post("", response_model=LoginResponse, status_code=201)
def run_setup(data: SetupRequest, db: Session = Depends(get_db)):
    with _setup_lock:
        if _has_users(db):
            raise HTTPException(409, "El CRM ya está configurado. Inicia sesión.")
        tenant = Tenant(name=data.business_name.strip())
        db.add(tenant)
        db.flush()
        profiles = ensure_default_profiles(db, tenant.id)
        user = User(
            tenant_id=tenant.id,
            email=data.email.lower(),
            full_name=data.full_name.strip(),
            password_hash=hash_password(data.password),
            role="owner",
            profile_id=profiles["owner"].id,
        )
        db.add(user)
        # Los tres canales nacen listos (cada uno con su verify token propio) para que
        # el panel muestre sus tarjetas y el alumno solo pegue los datos de Meta.
        for channel_type, name in (("whatsapp", "WhatsApp"), ("instagram", "Instagram"), ("messenger", "Messenger")):
            db.add(Channel(
                tenant_id=tenant.id,
                type=channel_type,
                display_name=name,
                status="pending",
                credentials_encrypted=encrypt_credentials({"verify_token": secrets.token_urlsafe(24)}),
            ))
        db.commit()
        db.refresh(user)
        return login_response(user)
