"""Data handlers for dynamic WhatsApp Flows.

Each handler receives the decrypted request data and returns a response dict
to be sent back (encrypted) to WhatsApp. The response must include a `screen`
and `data` key as per Flow JSON v5.0 data exchange spec.

Handlers are registered by `action` name and looked up at request time.
"""
import json
import logging
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

DataHandler = Callable[[Session, str, dict[str, Any]], dict[str, Any]]
_HANDLERS: dict[str, DataHandler] = {}


def register(action: str):
    def decorator(fn: DataHandler):
        _HANDLERS[action] = fn
        return fn
    return decorator


def get_handler(action: str) -> DataHandler | None:
    return _HANDLERS.get(action)


@register("submit_inquiry")
def handle_submit_inquiry(db: Session, tenant_id: str, data: dict[str, Any]) -> dict[str, Any]:
    logger.info("Flow inquiry submitted for tenant %s: %s", tenant_id, json.dumps(data)[:500])
    return {
        "success": True,
        "message": "¡Gracias! Un asesor se comunicará contigo pronto.",
    }


@register("get_available_slots")
def handle_get_available_slots(db: Session, tenant_id: str, data: dict[str, Any]) -> dict[str, Any]:
    """Return available time slots for the scheduling WA Flow."""
    from datetime import date as date_type, timedelta
    from ...models import User
    from ..scheduling import get_available_slots

    fecha_raw = data.get("fecha", "")
    tipo_cita = data.get("tipo_cita", "llamada")

    vendor = db.execute(
        select(User).where(User.tenant_id == tenant_id, User.is_active == True)
        .order_by(User.created_at)
    ).scalars().first()
    if not vendor:
        return {"_next_screen": "SELECT_TIME", "horario": [], "horario_empty": True}

    duration = 30 if tipo_cita == "llamada" else 120

    try:
        fecha = date_type.fromisoformat(fecha_raw) if fecha_raw else date_type.today() + timedelta(days=1)
    except ValueError:
        fecha = date_type.today() + timedelta(days=1)

    slots = get_available_slots(db, tenant_id, vendor.id, fecha, duration)

    options = []
    for s in slots[:10]:
        start_str = s["start"].strftime("%H:%M")
        end_str = s["end"].strftime("%H:%M")
        slot_id = f"slot_{vendor.id}_{s['start'].isoformat()}_{s['end'].isoformat()}"
        options.append({"id": slot_id, "title": f"{start_str} - {end_str}"})

    return {"_next_screen": "SELECT_TIME", "horario": options, "horario_empty": len(options) == 0}


@register("route")
def handle_route(db: Session, tenant_id: str, data: dict[str, Any]) -> dict[str, Any]:
    return {"routed": True}
