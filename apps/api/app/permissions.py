import json
from fastapi import Depends, HTTPException, Request
from .models import User

MODULES = ["conversations", "crm", "settings", "scheduling", "automations"]
ACTIONS = ["view", "create", "edit", "delete"]

ProfileLevel = str  # "owner" | "admin" | "agent"

DEFAULT_PROFILES: dict[str, dict] = {
    "owner": {
        "name": "Propietario",
        "level": "owner",
        "permissions": {m: {a: True for a in ACTIONS} for m in MODULES},
    },
    "admin": {
        "name": "Administrador",
        "level": "admin",
        "permissions": {m: {a: True for a in ACTIONS} for m in MODULES},
    },
    "agent": {
        "name": "Vendedor",
        "level": "agent",
        "permissions": {
            "conversations": {"view": True, "create": False, "edit": True, "delete": False},
            "crm": {"view": True, "create": False, "edit": False, "delete": False},
            "settings": {"view": False, "create": False, "edit": False, "delete": False},
            "scheduling": {"view": True, "create": True, "edit": True, "delete": False},
            # Automatizaciones y WhatsApp Flows: el Vendedor no las ve ni las edita.
            "automations": {"view": False, "create": False, "edit": False, "delete": False},
        },
    },
}

LEVEL_HIERARCHY = {"owner": 0, "admin": 1, "agent": 2}


def _raw_permissions(user: User) -> dict:
    if user.profile and user.profile.permissions:
        perms = user.profile.permissions
        return json.loads(perms) if isinstance(perms, str) else dict(perms)
    return {m: dict(a) for m, a in DEFAULT_PROFILES.get(user.role, DEFAULT_PROFILES["agent"])["permissions"].items()}


def fill_default_permissions(perms: dict, level: str) -> dict:
    """Completa los módulos que falten (perfiles creados antes de que existiera
    un módulo, p. ej. "automations") con los valores por defecto del nivel."""
    perms = dict(perms or {})
    defaults = DEFAULT_PROFILES.get(level, DEFAULT_PROFILES["agent"])["permissions"]
    for resource in MODULES:
        if resource not in perms:
            perms[resource] = dict(defaults.get(resource, {}))
    return perms


def get_permissions(user: User) -> dict:
    """Permisos del perfil, completados con los valores por defecto del nivel
    (perfiles creados antes de que existiera un módulo)."""
    perms = fill_default_permissions(_raw_permissions(user), get_level(user))
    return {k: v for k, v in perms.items() if k in MODULES}


def has_permission(user: User, module: str, action: str) -> bool:
    perms = get_permissions(user)
    mod = perms.get(module, {})
    return bool(mod.get(action, False))


def require_permission(user: User, module: str, action: str) -> None:
    if not has_permission(user, module, action):
        raise HTTPException(403, "No tienes permiso para esta acción")


_METHOD_ACTION = {"GET": "view", "HEAD": "view", "OPTIONS": "view", "POST": "create", "PUT": "edit", "PATCH": "edit", "DELETE": "delete"}


def module_gate(resource: str):
    """Dependencia a nivel de router: TODA ruta del módulo exige que el perfil permita
    la acción (GET=view, POST=create, PUT/PATCH=edit, DELETE=delete)."""
    from .auth import get_current_user  # import tardío: auth no depende de permissions

    def _gate(request: Request, user: User = Depends(get_current_user)) -> None:
        require_permission(user, resource, _METHOD_ACTION.get(request.method, "view"))

    return _gate


def get_level(user: User) -> str:
    if user.profile:
        return user.profile.level
    return user.role


def require_level(user: User, *allowed_levels: str) -> None:
    level = get_level(user)
    if level not in allowed_levels:
        raise HTTPException(403, "No tienes permiso para esta acción")


def can_manage_level(actor: User, target_level: str) -> bool:
    actor_rank = LEVEL_HIERARCHY.get(get_level(actor), 99)
    target_rank = LEVEL_HIERARCHY.get(target_level, 99)
    return actor_rank < target_rank
