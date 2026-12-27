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
from .business_hours import DEFAULT_SCHEDULE, DEFAULT_TIMEZONE, DAY_NAMES, _get_hours_config, _parse_time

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
    """Returns (schedule_dict, timezone_name) for the user, falling back to tenant config."""
    user_sched = db.scalar(
        select(UserSchedule).where(
            UserSchedule.tenant_id == tenant_id,
            UserSchedule.user_id == user_id,
        )
    )
    if user_sched and user_sched.schedule_json:
        try:
            data = json.loads(user_sched.schedule_json)
            return data.get("schedule", DEFAULT_SCHEDULE), data.get("timezone", DEFAULT_TIMEZONE)
        except (json.JSONDecodeError, TypeError):
            pass

    tenant = db.get(Tenant, tenant_id)
    if tenant:
        config = _get_hours_config(tenant)
        return config.get("schedule", DEFAULT_SCHEDULE), config.get("timezone", DEFAULT_TIMEZONE)

    return DEFAULT_SCHEDULE, DEFAULT_TIMEZONE


def get_available_slots(
    db: Session,
    tenant_id: str,
    user_id: str,
    target_date: date,
    duration_minutes: int = 30,
) -> list[dict]:
    schedule, tz_name = get_effective_schedule(db, tenant_id, user_id)
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo(DEFAULT_TIMEZONE)

    day_name = DAY_NAMES[target_date.weekday()]
    day_config = schedule.get(day_name)
    if not day_config:
        return []

    open_minutes = _parse_time(day_config.get("open", "09:00"))
    close_minutes = _parse_time(day_config.get("close", "18:00"))

    day_start_local = datetime(target_date.year, target_date.month, target_date.day, tzinfo=tz)
    work_start = day_start_local + timedelta(minutes=open_minutes)
    work_end = day_start_local + timedelta(minutes=close_minutes)

    work_start_utc = work_start.astimezone(timezone.utc)
    work_end_utc = work_end.astimezone(timezone.utc)

    now_utc = datetime.now(timezone.utc)
    if work_start_utc < now_utc:
        aligned = now_utc + timedelta(minutes=duration_minutes - 1)
        aligned = aligned.replace(minute=(aligned.minute // duration_minutes) * duration_minutes, second=0, microsecond=0)
        if aligned > work_start_utc:
            work_start_utc = aligned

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

    busy = [(a.start_at, a.end_at) for a in appointments] + [(b.start_at, b.end_at) for b in blocks]
    busy.sort(key=lambda x: x[0])

    slots = []
    cursor = work_start_utc
    duration = timedelta(minutes=duration_minutes)

    while cursor + duration <= work_end_utc:
        slot_end = cursor + duration
        conflict = any(s < slot_end and e > cursor for s, e in busy)
        if not conflict:
            slots.append({"start": cursor, "end": slot_end})
        cursor += duration

    return slots


def get_available_slots_multi_day(
    db: Session,
    tenant_id: str,
    user_id: str,
    start_date: date,
    days: int = 7,
    duration_minutes: int = 30,
) -> dict[str, list[dict]]:
    result = {}
    for i in range(days):
        d = start_date + timedelta(days=i)
        day_slots = get_available_slots(db, tenant_id, user_id, d, duration_minutes)
        if day_slots:
            result[d.isoformat()] = day_slots
    return result


def check_overlap(
    db: Session,
    tenant_id: str,
    user_id: str,
    start_at: datetime,
    end_at: datetime,
    exclude_id: str | None = None,
) -> bool:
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
