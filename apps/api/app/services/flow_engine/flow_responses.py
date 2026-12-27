"""Copia las respuestas de un WhatsApp Flow a la ficha del contacto.

Cada campo que llenó el cliente queda como atributo del contacto (se crea la
definición de atributo si no existe). Lo de las citas lo sigue manejando el
motor de automatizaciones (engine._create_appointment_from_state).
"""
import json
import logging
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import AttributeDefinition, ContactAttribute

logger = logging.getLogger(__name__)

SKIP_KEYS = {"flow_token", "flow_token_signature"}


def humanize_key(key: str) -> str:
    text = str(key).replace("_", " ").replace("-", " ").strip()
    return (text[:1].upper() + text[1:])[:80] if text else str(key)[:80]


def format_value(value: Any) -> str:
    if isinstance(value, bool):
        return "Sí" if value else "No"
    if isinstance(value, list):
        return ", ".join(format_value(v) for v in value)
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    text = "" if value is None else str(value)
    # Horarios del flow de citas: "slot_<usuario>_<inicio ISO>_<fin ISO>"
    if text.startswith("slot_"):
        parts = text.split("_", 3)
        if len(parts) == 4:
            try:
                start = datetime.fromisoformat(parts[2])
                return start.strftime("%d/%m/%Y %H:%M")
            except ValueError:
                pass
    return text


def readable_fields(flow_response: dict[str, Any]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for key, value in (flow_response or {}).items():
        if key in SKIP_KEYS or str(key).startswith("_"):
            continue
        formatted = format_value(value).strip()
        if formatted:
            out.append((humanize_key(key), formatted))
    return out


def save_flow_response_to_contact(db: Session, tenant_id: str, contact_id: str, flow_response: dict[str, Any]) -> int:
    """Guarda cada campo como atributo del contacto. Devuelve cuántos guardó."""
    saved = 0
    for name, value in readable_fields(flow_response):
        definition = db.scalar(select(AttributeDefinition).where(
            AttributeDefinition.tenant_id == tenant_id, AttributeDefinition.name == name,
        ))
        if not definition:
            definition = AttributeDefinition(tenant_id=tenant_id, name=name, type="text")
            db.add(definition)
            db.flush()
        existing = db.scalar(select(ContactAttribute).where(
            ContactAttribute.contact_id == contact_id, ContactAttribute.definition_id == definition.id,
        ))
        if existing:
            existing.value = value[:300]
        else:
            db.add(ContactAttribute(tenant_id=tenant_id, contact_id=contact_id, definition_id=definition.id, value=value[:300]))
        saved += 1
    return saved
