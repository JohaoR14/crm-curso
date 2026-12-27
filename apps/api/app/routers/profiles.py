import json
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from ..auth import get_current_user
from ..db import get_db
from ..models import Profile, User
from ..permissions import fill_default_permissions, get_level, require_level, LEVEL_HIERARCHY
from ..schemas import ProfileCreateRequest, ProfileOut, ProfilePermissions, ProfileUpdateRequest

router = APIRouter(prefix="/api/profiles", tags=["profiles"])


def _to_out(profile: Profile, user_count: int) -> ProfileOut:
    perms = profile.permissions
    if isinstance(perms, str):
        perms = json.loads(perms)
    perms = fill_default_permissions(perms, profile.level)
    return ProfileOut(
        id=profile.id,
        name=profile.name,
        level=profile.level,
        is_default=profile.is_default,
        permissions=ProfilePermissions.model_validate(perms),
        user_count=user_count,
    )


@router.get("", response_model=list[ProfileOut])
def list_profiles(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_level(user, "owner", "admin")
    counts_q = (
        select(User.profile_id, func.count(User.id))
        .where(User.tenant_id == user.tenant_id)
        .group_by(User.profile_id)
    )
    counts = dict(db.execute(counts_q).all())
    profiles = db.scalars(
        select(Profile).where(Profile.tenant_id == user.tenant_id).order_by(Profile.created_at)
    ).all()
    return [_to_out(p, counts.get(p.id, 0)) for p in profiles]


@router.post("", response_model=ProfileOut, status_code=201)
def create_profile(data: ProfileCreateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_level(user, "owner", "admin")
    actor_level = get_level(user)
    if LEVEL_HIERARCHY.get(data.level, 99) <= LEVEL_HIERARCHY.get(actor_level, 99):
        raise HTTPException(403, "No puedes crear un perfil de nivel igual o superior al tuyo")
    existing = db.scalar(select(Profile).where(Profile.tenant_id == user.tenant_id, Profile.name == data.name))
    if existing:
        raise HTTPException(409, "Ya existe un perfil con ese nombre")
    profile = Profile(
        tenant_id=user.tenant_id,
        name=data.name,
        level=data.level,
        permissions=json.dumps(data.permissions.model_dump()),
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return _to_out(profile, 0)


@router.patch("/{profile_id}", response_model=ProfileOut)
def update_profile(profile_id: str, data: ProfileUpdateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_level(user, "owner", "admin")
    profile = db.scalar(select(Profile).where(Profile.id == profile_id, Profile.tenant_id == user.tenant_id))
    if not profile:
        raise HTTPException(404, "Perfil no encontrado")
    if data.name is not None:
        dup = db.scalar(select(Profile).where(Profile.tenant_id == user.tenant_id, Profile.name == data.name, Profile.id != profile_id))
        if dup:
            raise HTTPException(409, "Ya existe un perfil con ese nombre")
        profile.name = data.name
    if data.permissions is not None:
        profile.permissions = json.dumps(data.permissions.model_dump())
    db.commit()
    db.refresh(profile)
    count = db.scalar(select(func.count(User.id)).where(User.profile_id == profile.id)) or 0
    return _to_out(profile, count)


@router.delete("/{profile_id}")
def delete_profile(profile_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_level(user, "owner", "admin")
    profile = db.scalar(select(Profile).where(Profile.id == profile_id, Profile.tenant_id == user.tenant_id))
    if not profile:
        raise HTTPException(404, "Perfil no encontrado")
    if profile.is_default:
        raise HTTPException(422, "No se puede eliminar un perfil por defecto")
    count = db.scalar(select(func.count(User.id)).where(User.profile_id == profile.id)) or 0
    if count > 0:
        raise HTTPException(422, "No se puede eliminar un perfil que tiene usuarios asignados")
    db.delete(profile)
    db.commit()
    return {"ok": True}
