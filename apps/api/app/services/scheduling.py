"""Scheduling service: availability computation and appointment management."""
import json
import logging
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from ..models import Appointment, TimeBlock, Tenant, User, UserSchedule, utcnow
from ..schemas import AppointmentCreateRequest
from .business_hours import DEFAULT_SCHEDULE, DAY_NAMES, _get_hours_config, _parse_time
from .timezones import as_utc, format_fecha_es, get_tenant_timezone_name

logger = logging.getLogger(__name__)

DEFAULT_DURATIONS = {"call": 30, "visit": 120, "meeting": 60}


def _get_scheduling_config(tenant: Tenant) -> dict:
    raw = getattr(tenant, "scheduling_config_json", None)
    if raw:
        try:
            return json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            pass
    return {}


def get_duration_for_type(db: Session, tenant_id: str, appointment_type: str) -> int:
    tenant = db.get(Tenant, tenant_id)
    config = _get_scheduling_config(tenant) if tenant else {}
    return config.get(f"{appointment_type}_duration", DEFAULT_DURATIONS.get(appointment_type, 30))


def get_effective_schedule(db: Session, tenant_id: str, user_id: str) -> tuple[dict, str]:
    """Returns (schedule_dict, timezone_name) for the user, falling back to tenant config.

    La zona horaria es siempre la del negocio (Tenant.timezone); el horario puede ser
    personalizado por usuario (UserSchedule) o el del negocio / el por defecto.
    """
    tz_name = get_tenant_timezone_name(db, tenant_id)
    user_sched = db.scalar(
        select(UserSchedule).where(
            UserSchedule.tenant_id == tenant_id,
            UserSchedule.user_id == user_id,
        )
    )
    if user_sched and user_sched.schedule_json:
        try:
            data = json.loads(user_sched.schedule_json)
            return data.get("schedule", DEFAULT_SCHEDULE), tz_name
        except (json.JSONDecodeError, TypeError):
            pass

    tenant = db.get(Tenant, tenant_id)
    if tenant:
        config = _get_hours_config(tenant)
        return config.get("schedule", DEFAULT_SCHEDULE), tz_name

    return DEFAULT_SCHEDULE, tz_name


def _slot_step(duration_minutes: int) -> int:
    """Cada cuánto empieza un horario posible: cada 30 min (o menos si la cita dura menos)."""
    return max(5, min(duration_minutes, 30))


def get_available_slots(
    db: Session,
    tenant_id: str,
    user_id: str,
    target_date: date,
    duration_minutes: int = 30,
) -> list[dict]:
    """Horarios libres de un día (en la zona del negocio). Devuelve inicios/fines en UTC."""
    schedule, tz_name = get_effective_schedule(db, tenant_id, user_id)
    tz = ZoneInfo(tz_name)

    day_name = DAY_NAMES[target_date.weekday()]
    day_config = schedule.get(day_name)
    if not day_config:
        return []

    open_minutes = _parse_time(day_config.get("open", "09:00"))
    close_minutes = _parse_time(day_config.get("close", "18:00"))

    day_start_local = datetime(target_date.year, target_date.month, target_date.day, tzinfo=tz)
    work_start_utc = (day_start_local + timedelta(minutes=open_minutes)).astimezone(timezone.utc)
    work_end_utc = (day_start_local + timedelta(minutes=close_minutes)).astimezone(timezone.utc)

    if work_start_utc >= work_end_utc:
        return []

    appointments = db.scalars(
        select(Appointment).where(
            Appointment.tenant_id == tenant_id,
            Appointment.user_id == user_id,
            Appointment.start_at < work_end_utc,
            Appointment.end_at > work_start_utc,
            Appointment.status.notin_(["cancelled"]),
        )
    ).all()

    blocks = db.scalars(
        select(TimeBlock).where(
            TimeBlock.tenant_id == tenant_id,
            TimeBlock.user_id == user_id,
            TimeBlock.start_at < work_end_utc,
            TimeBlock.end_at > work_start_utc,
        )
    ).all()

    busy = [(as_utc(a.start_at), as_utc(a.end_at)) for a in appointments]
    busy += [(as_utc(b.start_at), as_utc(b.end_at)) for b in blocks]

    now_utc = datetime.now(timezone.utc)
    slots = []
    duration = timedelta(minutes=duration_minutes)
    step = timedelta(minutes=_slot_step(duration_minutes))
    cursor = work_start_utc
    while cursor + duration <= work_end_utc:
        slot_end = cursor + duration
        if cursor > now_utc and not any(s < slot_end and e > cursor for s, e in busy):
            slots.append({"start": cursor, "end": slot_end})
        cursor += step

    return slots


def spread_slots(slots: list[dict], max_count: int) -> list[dict]:
    """Elige hasta `max_count` horarios repartidos en el día (mañana, mediodía y tarde)."""
    if max_count <= 0:
        return []
    if len(slots) <= max_count:
        return list(slots)
    if max_count == 1:
        return [slots[0]]
    last = len(slots) - 1
    idx = sorted({round(i * last / (max_count - 1)) for i in range(max_count)})
    return [slots[i] for i in idx]


def get_available_slots_multi_day(
    db: Session,
    tenant_id: str,
    user_id: str,
    start_date: date,
    days: int = 7,
    duration_minutes: int = 30,
) -> dict[str, list[dict]]:
    """{'2026-12-31': [{'start': datetime UTC, 'end': datetime UTC}, ...], ...} (solo días con horarios)."""
    result = {}
    for i in range(days):
        d = start_date + timedelta(days=i)
        day_slots = get_available_slots(db, tenant_id, user_id, d, duration_minutes)
        if day_slots:
            result[d.isoformat()] = day_slots
    return result


def validate_within_schedule(
    db: Session,
    tenant_id: str,
    user_id: str,
    start_at: datetime,
    end_at: datetime,
) -> str | None:
    """Devuelve un mensaje de error si la cita no cae dentro del horario de atención."""
    start_utc = as_utc(start_at)
    end_utc = as_utc(end_at)
    if start_utc <= datetime.now(timezone.utc):
        return "Esa fecha y hora ya pasó. Ofrece un horario futuro de los que devuelve check_availability."

    schedule, tz_name = get_effective_schedule(db, tenant_id, user_id)
    tz = ZoneInfo(tz_name)
    local_start = start_utc.astimezone(tz)
    local_end = end_utc.astimezone(tz)
    fecha = format_fecha_es(local_start, with_time=False)

    day_config = schedule.get(DAY_NAMES[local_start.weekday()])
    if not day_config:
        return (
            f"El {fecha} no es un día de atención. "
            "Usa check_availability para ver los días y horarios disponibles."
        )

    open_min = _parse_time(day_config.get("open", "09:00"))
    close_min = _parse_time(day_config.get("close", "18:00"))
    start_min = local_start.hour * 60 + local_start.minute
    end_min = (local_end - local_start.replace(hour=0, minute=0, second=0, microsecond=0)).total_seconds() / 60
    if start_min < open_min or end_min > close_min:
        return (
            f"Ese horario está fuera del horario de atención del {fecha} "
            f"({day_config.get('open', '09:00')} a {day_config.get('close', '18:00')}). "
            "Usa check_availability para ver los horarios libres."
        )
    return None


def check_overlap(
    db: Session,
    tenant_id: str,
    user_id: str,
    start_at: datetime,
    end_at: datetime,
    exclude_id: str | None = None,
) -> bool:
    start_at = as_utc(start_at)
    end_at = as_utc(end_at)
    query = select(Appointment).where(
        Appointment.tenant_id == tenant_id,
        Appointment.user_id == user_id,
        Appointment.start_at < end_at,
        Appointment.end_at > start_at,
        Appointment.status.notin_(["cancelled"]),
    )
    if exclude_id:
        query = query.where(Appointment.id != exclude_id)
    existing = db.scalar(query)

    if existing:
        return True

    block = db.scalar(
        select(TimeBlock).where(
            TimeBlock.tenant_id == tenant_id,
            TimeBlock.user_id == user_id,
            TimeBlock.start_at < end_at,
            TimeBlock.end_at > start_at,
        )
    )
    return block is not None


def create_appointment(
    db: Session,
    tenant_id: str,
    data: AppointmentCreateRequest,
    booked_via: str = "panel",
) -> Appointment:
    if data.end_at <= data.start_at:
        raise HTTPException(422, "La hora de fin debe ser posterior a la de inicio")

    user = db.get(User, data.user_id)
    if not user or user.tenant_id != tenant_id:
        raise HTTPException(404, "Usuario no encontrado")

    data.start_at = as_utc(data.start_at)
    data.end_at = as_utc(data.end_at)

    if check_overlap(db, tenant_id, data.user_id, data.start_at, data.end_at):
        raise HTTPException(409, "El horario seleccionado ya está ocupado")

    appointment = Appointment(
        tenant_id=tenant_id,
        user_id=data.user_id,
        contact_id=data.contact_id,
        conversation_id=data.conversation_id,
        title=data.title,
        appointment_type=data.appointment_type,
        start_at=data.start_at,
        end_at=data.end_at,
        notes=data.notes,
        location=data.location,
        booked_via=booked_via,
    )
    db.add(appointment)
    db.commit()
    db.refresh(appointment)
    return appointment
