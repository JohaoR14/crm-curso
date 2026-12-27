"""Business hours check.

Configured per tenant via JSON in settings. Default: Mon-Sat 9:00-18:00 en la zona
horaria del negocio (Tenant.timezone).
"""
import json
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session
from ..models import Tenant
from .timezones import DEFAULT_TIMEZONE, is_valid_timezone

logger = logging.getLogger(__name__)
DEFAULT_SCHEDULE = {
    "monday": {"open": "09:00", "close": "18:00"},
    "tuesday": {"open": "09:00", "close": "18:00"},
    "wednesday": {"open": "09:00", "close": "18:00"},
    "thursday": {"open": "09:00", "close": "18:00"},
    "friday": {"open": "09:00", "close": "18:00"},
    "saturday": {"open": "09:00", "close": "14:00"},
}

DAY_NAMES = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def is_within_hours(db: Session, tenant_id: str) -> bool:
    tenant = db.get(Tenant, tenant_id)
    if not tenant:
        return True

    config = _get_hours_config(tenant)
    tz_name = tenant_timezone(tenant)
    schedule = config.get("schedule", DEFAULT_SCHEDULE)
    holidays = config.get("holidays", [])

    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo(DEFAULT_TIMEZONE)

    now = datetime.now(tz)
    date_str = now.strftime("%Y-%m-%d")

    if date_str in holidays:
        return False

    day_name = DAY_NAMES[now.weekday()]
    day_config = schedule.get(day_name)
    if not day_config:
        return False

    open_time = _parse_time(day_config.get("open", "00:00"))
    close_time = _parse_time(day_config.get("close", "23:59"))
    current = now.hour * 60 + now.minute

    return open_time <= current <= close_time


def get_out_of_hours_message(db: Session, tenant_id: str) -> str:
    tenant = db.get(Tenant, tenant_id)
    if not tenant:
        return ""
    config = _get_hours_config(tenant)
    return config.get("out_of_hours_message", "Estamos fuera de horario. Te responderemos pronto.")


def _get_hours_config(tenant: Tenant) -> dict:
    raw = getattr(tenant, "business_hours_json", None)
    if raw:
        try:
            return json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            pass
    return {"timezone": DEFAULT_TIMEZONE, "schedule": DEFAULT_SCHEDULE}


def tenant_timezone(tenant: Tenant | None) -> str:
    """Zona horaria del negocio: la columna Tenant.timezone manda."""
    name = getattr(tenant, "timezone", None) if tenant else None
    if is_valid_timezone(name):
        return name
    if tenant is not None:
        legacy = _get_hours_config(tenant).get("timezone")
        if is_valid_timezone(legacy):
            return legacy
    return DEFAULT_TIMEZONE


def _parse_time(t: str) -> int:
    parts = t.split(":")
    return int(parts[0]) * 60 + int(parts[1]) if len(parts) == 2 else 0
