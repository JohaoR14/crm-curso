import logging
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload
from ..auth import create_token, get_current_user, verify_password
from ..db import get_db
from ..models import User
from ..permissions import get_permissions
from ..schemas import LoginRequest, LoginResponse, ProfilePermissions, TenantOut, UserOut
from ..services.flow_engine.node_handlers import HANDLERS

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Módulos del panel. Todas las empresas tienen todos (no hay módulos por tipo de negocio).
PANEL_MODULES = ["conversations", "crm", "flows", "automations", "reports", "settings", "scheduling"]


def user_out(user: User) -> UserOut:
    perms = get_permissions(user)
    tenant = user.tenant
    tenant_out = TenantOut(
        name=tenant.name,
        logo_url=tenant.logo_url,
        modules=PANEL_MODULES,
        allowed_node_types=list(HANDLERS),
    )
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        tenant_id=user.tenant_id,
        tenant=tenant_out,
        profile_id=user.profile_id,
        profile_name=user.profile.name if user.profile else None,
        permissions=ProfilePermissions.model_validate(perms),
    )


def login_response(user: User) -> LoginResponse:
    return LoginResponse(access_token=create_token(user), user=user_out(user))


@router.post("/login", response_model=LoginResponse)
def login(data: LoginRequest, db: Session = Depends(get_db)):
    user = db.scalar(
        select(User)
        .options(joinedload(User.profile), joinedload(User.tenant))
        .where(User.email == data.email.lower())
    )
    if not user or not verify_password(data.password, user.password_hash):
        raise HTTPException(401, "Correo o contraseña incorrectos")
    if not user.is_active:
        raise HTTPException(403, "Usuario desactivado")
    if user.tenant and not user.tenant.is_active:
        raise HTTPException(403, "La empresa está suspendida")
    return login_response(user)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    try:
        return user_out(user)
    except Exception:
        logger.exception("Error in /me for user %s (email=%s, profile_id=%s)", user.id, user.email, user.profile_id)
        raise
