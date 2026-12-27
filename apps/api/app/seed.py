"""Datos iniciales: perfiles (roles) por defecto de cada empresa.

No se crean usuarios ni datos de demo: el primer usuario se crea desde el asistente
de configuración inicial (POST /api/setup).
"""
import json
import logging
from sqlalchemy import select
from sqlalchemy.orm import Session
from .db import get_db
from .models import Profile, Tenant, User
from .permissions import DEFAULT_PROFILES

logger = logging.getLogger(__name__)


def ensure_default_profiles(db: Session, tenant_id: str) -> dict[str, Profile]:
    """Crea los perfiles por defecto que falten en la empresa. Devuelve {nivel: perfil}."""
    existing = {p.level: p for p in db.scalars(select(Profile).where(Profile.tenant_id == tenant_id)).all()}
    for key, data in DEFAULT_PROFILES.items():
        if key not in existing:
            profile = Profile(
                tenant_id=tenant_id,
                name=data["name"],
                level=key,
                is_default=True,
                permissions=json.dumps(data["permissions"]),
            )
            db.add(profile)
            existing[key] = profile
            logger.info("Created default profile '%s' for tenant %s", data["name"], tenant_id)
    db.flush()
    return existing


def seed_profiles() -> None:
    db = next(get_db())
    try:
        for tenant in db.scalars(select(Tenant)).all():
            profiles_by_level = ensure_default_profiles(db, tenant.id)
            users_without_profile = db.scalars(
                select(User).where(User.tenant_id == tenant.id, User.profile_id.is_(None))
            ).all()
            for u in users_without_profile:
                profile = profiles_by_level.get(u.role)
                if profile:
                    u.profile_id = profile.id
        db.commit()
    finally:
        db.close()
