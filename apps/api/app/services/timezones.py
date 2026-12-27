"""Zona horaria del negocio y fechas en español.

La zona horaria es un ajuste del negocio (columna ``Tenant.timezone``). Toda la
agenda, la IA, las automatizaciones y Google Calendar la usan desde aquí.
"""
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

DEFAULT_TIMEZONE = "America/Lima"

# Zonas ofrecidas en el panel (Latinoamérica y España), con etiqueta en español.
SUPPORTED_TIMEZONES: list[tuple[str, str]] = [
    ("America/Lima", "Perú (Lima)"),
    ("America/Bogota", "Colombia (Bogotá)"),
    ("America/Guayaquil", "Ecuador (Guayaquil)"),
    ("America/Mexico_City", "México (Ciudad de México)"),
    ("America/Cancun", "México (Cancún)"),
    ("America/Tijuana", "México (Tijuana)"),
    ("America/Guatemala", "Guatemala"),
    ("America/El_Salvador", "El Salvador"),
    ("America/Tegucigalpa", "Honduras"),
    ("America/Managua", "Nicaragua"),
    ("America/Costa_Rica", "Costa Rica"),
    ("America/Panama", "Panamá"),
    ("America/Havana", "Cuba (La Habana)"),
    ("America/Santo_Domingo", "República Dominicana"),
    ("America/Puerto_Rico", "Puerto Rico"),
    ("America/Caracas", "Venezuela (Caracas)"),
    ("America/La_Paz", "Bolivia (La Paz)"),
    ("America/Santiago", "Chile (Santiago)"),
    ("America/Asuncion", "Paraguay (Asunción)"),
    ("America/Montevideo", "Uruguay (Montevideo)"),
    ("America/Argentina/Buenos_Aires", "Argentina (Buenos Aires)"),
    ("America/Sao_Paulo", "Brasil (São Paulo)"),
    ("America/New_York", "Estados Unidos (Nueva York / Miami)"),
    ("America/Los_Angeles", "Estados Unidos (Los Ángeles)"),
    ("Europe/Madrid", "España (Madrid)"),
    ("Atlantic/Canary", "España (Islas Canarias)"),
]

DIAS_ES = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES_ES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]


def is_valid_timezone(name: str | None) -> bool:
    if not name:
        return False
    try:
        ZoneInfo(name)
        return True
    except Exception:
        return False


def get_tenant_timezone_name(db: Session, tenant_id: str) -> str:
    from ..models import Tenant

    tenant = db.get(Tenant, tenant_id)
    name = getattr(tenant, "timezone", None) if tenant else None
    return name if is_valid_timezone(name) else DEFAULT_TIMEZONE


def get_tenant_tz(db: Session, tenant_id: str) -> ZoneInfo:
    return ZoneInfo(get_tenant_timezone_name(db, tenant_id))


def as_utc(dt: datetime) -> datetime:
    """Datetime con zona en UTC. Las fechas sin zona (SQLite) se asumen UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def format_fecha_es(d: date | datetime, with_time: bool = True) -> str:
    """'jueves 31 de diciembre de 2026, 16:00' (la hora en 24 h)."""
    base = f"{DIAS_ES[d.weekday()]} {d.day} de {MESES_ES[d.month - 1]} de {d.year}"
    if with_time and isinstance(d, datetime):
        return f"{base}, {d.strftime('%H:%M')}"
    return base
