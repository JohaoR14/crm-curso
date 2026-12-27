from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..auth import get_current_user, hash_password
from ..db import get_db
from ..models import Profile, User
from ..permissions import get_level, require_level, LEVEL_HIERARCHY
from ..schemas import PasswordResetRequest, PasswordResetResponse, UserCreateRequest, UserCreateResponse, UserListItem, UserUpdateRequest

router = APIRouter(prefix="/api/users", tags=["users"])


def _get_target_user(db: Session, tenant_id: str, user_id: str) -> User:
    target = db.scalar(select(User).where(User.id == user_id, User.tenant_id == tenant_id))
    if not target:
        raise HTTPException(404, "Usuario no encontrado")
    return target


def _user_list_item(u: User) -> UserListItem:
    return UserListItem(
        id=u.id,
        email=u.email,
        role=u.role,
        is_active=u.is_active,
        profile_id=u.profile_id,
        profile_name=u.profile.name if u.profile else None,
        created_at=u.created_at,
    )


@router.get("", response_model=list[UserListItem])
def list_users(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_level(user, "owner", "admin")
    rows = db.scalars(select(User).where(User.tenant_id == user.tenant_id).order_by(User.created_at)).all()
    return [_user_list_item(u) for u in rows]


@router.post("", response_model=UserCreateResponse)
def create_user(data: UserCreateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_level(user, "owner", "admin")
    profile = db.scalar(select(Profile).where(Profile.id == data.profile_id, Profile.tenant_id == user.tenant_id))
    if not profile:
        raise HTTPException(404, "Perfil no encontrado")
    actor_level = get_level(user)
    if LEVEL_HIERARCHY.get(profile.level, 99) <= LEVEL_HIERARCHY.get(actor_level, 99):
        raise HTTPException(403, "No puedes asignar un perfil de nivel igual o superior al tuyo")
    if db.scalar(select(User).where(User.email == data.email.lower())):
        raise HTTPException(409, "Ya existe un usuario con ese correo")
    if len(data.password) < 4:
        raise HTTPException(422, "La contraseña debe tener al menos 4 caracteres")
    new_user = User(
        tenant_id=user.tenant_id,
        email=data.email.lower(),
        password_hash=hash_password(data.password),
        role=profile.level,
        profile_id=profile.id,
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    new_user.profile = profile
    return UserCreateResponse(user=_user_list_item(new_user))


@router.patch("/{user_id}", response_model=UserListItem)
def update_user(user_id: str, data: UserUpdateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_level(user, "owner", "admin")
    target = _get_target_user(db, user.tenant_id, user_id)
    changes = data.model_dump(exclude_unset=True)

    new_profile = None
    if "profile_id" in changes and changes["profile_id"] is not None:
        new_profile = db.scalar(select(Profile).where(Profile.id == changes["profile_id"], Profile.tenant_id == user.tenant_id))
        if not new_profile:
            raise HTTPException(404, "Perfil no encontrado")
        actor_level = get_level(user)
        if LEVEL_HIERARCHY.get(new_profile.level, 99) <= LEVEL_HIERARCHY.get(actor_level, 99):
            raise HTTPException(403, "No puedes asignar un perfil de nivel igual o superior al tuyo")

    was_active_admin = target.role in {"owner", "admin"} and target.is_active
    new_role = new_profile.level if new_profile else target.role
    new_active = changes.get("is_active", target.is_active)
    will_be_active_admin = new_role in {"owner", "admin"} and new_active
    if was_active_admin and not will_be_active_admin:
        other_admins = db.scalar(
            select(User.id)
            .where(User.tenant_id == user.tenant_id, User.role.in_(["owner", "admin"]), User.is_active.is_(True), User.id != target.id)
            .limit(1)
        )
        if not other_admins:
            raise HTTPException(422, "No puedes dejar al tenant sin ningún administrador activo")

    if new_profile:
        target.profile_id = new_profile.id
        target.role = new_profile.level
        target.profile = new_profile
    if "is_active" in changes:
        target.is_active = changes["is_active"]
    db.commit()
    db.refresh(target)
    return _user_list_item(target)


@router.post("/{user_id}/reset-password", response_model=PasswordResetResponse)
def reset_password(user_id: str, data: PasswordResetRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_level(user, "owner", "admin")
    target = _get_target_user(db, user.tenant_id, user_id)
    if len(data.password) < 4:
        raise HTTPException(422, "La contraseña debe tener al menos 4 caracteres")
    target.password_hash = hash_password(data.password)
    db.commit()
    return PasswordResetResponse()
