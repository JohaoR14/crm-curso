"""Scheduling / Agenda endpoints."""
import json
import logging
from datetime import date, datetime, timedelta, timezone as dt_timezone
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..db import get_db
from pydantic import BaseModel

from ..models import Appointment, GoogleCalendarConnection, Tenant, TimeBlock, User, UserSchedule, utcnow

logger = logging.getLogger(__name__)
from ..permissions import module_gate, get_level
from ..schemas import (
    AppointmentCreateRequest, AppointmentOut, AppointmentUpdateRequest,
    AvailableSlotOut, TimeBlockCreateRequest, TimeBlockOut, UserScheduleUpdate,
)
from ..services.scheduling import (
    check_overlap, create_appointment, get_available_slots_multi_day, get_effective_schedule,
)
from ..services.timezones import (
    SUPPORTED_TIMEZONES, as_utc, get_tenant_timezone_name, get_tenant_tz, is_valid_timezone,
)
from ..services.google_calendar import (
    delete_google_event, get_auth_url, exchange_code, sync_appointment_to_google, sync_from_google,
)

router = APIRouter(prefix="/api/scheduling", tags=["scheduling"], dependencies=[Depends(module_gate("scheduling"))])
public_router = APIRouter(prefix="/api/scheduling", tags=["scheduling"])


def _appointment_out(appt: Appointment) -> AppointmentOut:
    return AppointmentOut(
        id=appt.id,
        user_id=appt.user_id,
        user_email=appt.user.email if appt.user else None,
        contact_id=appt.contact_id,
        contact_name=appt.contact.name if appt.contact else None,
        contact_phone=appt.contact.phone or appt.contact.phone_e164 if appt.contact else None,
        title=appt.title,
        appointment_type=appt.appointment_type,
        start_at=as_utc(appt.start_at),
        end_at=as_utc(appt.end_at),
        status=appt.status,
        notes=appt.notes,
        location=appt.location,
        booked_via=appt.booked_via,
        created_at=appt.created_at,
    )


def _block_out(block: TimeBlock) -> TimeBlockOut:
    out = TimeBlockOut.model_validate(block)
    out.start_at = as_utc(out.start_at)
    out.end_at = as_utc(out.end_at)
    return out


def _day_start_utc(db: Session, tenant_id: str, d: date) -> datetime:
    """Medianoche del día `d` en la zona horaria del negocio, expresada en UTC."""
    tz = get_tenant_tz(db, tenant_id)
    return datetime(d.year, d.month, d.day, tzinfo=tz).astimezone(dt_timezone.utc)


# --- Ajustes de la agenda (zona horaria del negocio) ---

class BusinessSettingsUpdate(BaseModel):
    timezone: str


def _business_settings(db: Session, tenant_id: str) -> dict:
    return {
        "timezone": get_tenant_timezone_name(db, tenant_id),
        "timezones": [{"value": v, "label": l} for v, l in SUPPORTED_TIMEZONES],
    }


@router.get("/business-settings")
def get_business_settings(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    return _business_settings(db, user.tenant_id)


@router.put("/business-settings")
def update_business_settings(
    data: BusinessSettingsUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    if get_level(user) not in ("owner", "admin"):
        raise HTTPException(403, "Solo el dueño o un administrador puede cambiar la zona horaria")
    if not is_valid_timezone(data.timezone):
        raise HTTPException(422, "Zona horaria no válida")
    tenant = db.get(Tenant, user.tenant_id)
    if not tenant:
        raise HTTPException(404, "Negocio no encontrado")
    tenant.timezone = data.timezone
    db.commit()
    return _business_settings(db, user.tenant_id)


# --- Appointments ---

@router.get("/appointments")
def list_appointments(
    user_id: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    status: str | None = None,
    contact_id: str | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AppointmentOut]:
    query = select(Appointment).where(Appointment.tenant_id == user.tenant_id)
    if get_level(user) == "agent":
        query = query.where(Appointment.user_id == user.id)
    elif user_id:
        query = query.where(Appointment.user_id == user_id)
    if date_from:
        query = query.where(Appointment.start_at >= _day_start_utc(db, user.tenant_id, date_from))
    if date_to:
        query = query.where(Appointment.start_at < _day_start_utc(db, user.tenant_id, date_to + timedelta(days=1)))
    if status:
        query = query.where(Appointment.status == status)
    if contact_id:
        query = query.where(Appointment.contact_id == contact_id)
    query = query.order_by(Appointment.start_at)
    return [_appointment_out(a) for a in db.scalars(query).all()]


@router.post("/appointments", status_code=201)
def create(
    data: AppointmentCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AppointmentOut:
    if get_level(user) == "agent":
        data.user_id = user.id
    appt = create_appointment(db, user.tenant_id, data, booked_via="panel")
    try:
        sync_appointment_to_google(db, appt)
    except Exception:
        pass
    return _appointment_out(appt)


@router.get("/appointments/{appointment_id}")
def get_appointment(
    appointment_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AppointmentOut:
    appt = db.get(Appointment, appointment_id)
    if not appt or appt.tenant_id != user.tenant_id:
        raise HTTPException(404, "Cita no encontrada")
    if get_level(user) == "agent" and appt.user_id != user.id:
        raise HTTPException(403, "No tienes acceso a esta cita")
    return _appointment_out(appt)


@router.patch("/appointments/{appointment_id}")
def update_appointment(
    appointment_id: str,
    data: AppointmentUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AppointmentOut:
    appt = db.get(Appointment, appointment_id)
    if not appt or appt.tenant_id != user.tenant_id:
        raise HTTPException(404, "Cita no encontrada")
    if get_level(user) == "agent" and appt.user_id != user.id:
        raise HTTPException(403, "No tienes acceso a esta cita")

    if data.start_at is not None:
        data.start_at = as_utc(data.start_at)
    if data.end_at is not None:
        data.end_at = as_utc(data.end_at)
    if data.start_at is not None or data.end_at is not None:
        new_start = data.start_at or as_utc(appt.start_at)
        new_end = data.end_at or as_utc(appt.end_at)
        if new_end <= new_start:
            raise HTTPException(422, "La hora de fin debe ser posterior a la de inicio")
        target_user = data.user_id or appt.user_id
        if check_overlap(db, user.tenant_id, target_user, new_start, new_end, exclude_id=appt.id):
            raise HTTPException(409, "El horario seleccionado ya está ocupado")

    for field in ("title", "start_at", "end_at", "status", "notes", "location", "user_id"):
        value = getattr(data, field, None)
        if value is not None:
            setattr(appt, field, value)
    appt.updated_at = utcnow()
    db.commit()
    db.refresh(appt)
    try:
        sync_appointment_to_google(db, appt)
    except Exception:
        pass
    return _appointment_out(appt)


@router.delete("/appointments/{appointment_id}")
def delete_appointment(
    appointment_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    appt = db.get(Appointment, appointment_id)
    if not appt or appt.tenant_id != user.tenant_id:
        raise HTTPException(404, "Cita no encontrada")
    appt.status = "cancelled"
    appt.updated_at = utcnow()
    try:
        delete_google_event(db, appt)
    except Exception:
        pass
    db.commit()
    return {"ok": True}


# --- Availability ---

@router.get("/availability/{target_user_id}")
def get_availability(
    target_user_id: str,
    date_from: date = Query(...),
    date_to: date = Query(...),
    duration_minutes: int = Query(30, ge=10, le=480),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    target = db.get(User, target_user_id)
    if not target or target.tenant_id != user.tenant_id:
        raise HTTPException(404, "Usuario no encontrado")
    days = (date_to - date_from).days + 1
    if days < 1 or days > 30:
        raise HTTPException(422, "Rango de fechas inválido (máx 30 días)")
    slots = get_available_slots_multi_day(db, user.tenant_id, target_user_id, date_from, days, duration_minutes)
    return {"user_id": target_user_id, "slots": slots}


# --- Time Blocks ---

@router.get("/time-blocks")
def list_time_blocks(
    user_id: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TimeBlockOut]:
    query = select(TimeBlock).where(TimeBlock.tenant_id == user.tenant_id)
    if get_level(user) == "agent":
        query = query.where(TimeBlock.user_id == user.id)
    elif user_id:
        query = query.where(TimeBlock.user_id == user_id)
    if date_from:
        query = query.where(TimeBlock.end_at >= _day_start_utc(db, user.tenant_id, date_from))
    if date_to:
        query = query.where(TimeBlock.start_at < _day_start_utc(db, user.tenant_id, date_to + timedelta(days=1)))
    query = query.order_by(TimeBlock.start_at)
    return [_block_out(b) for b in db.scalars(query).all()]


@router.post("/time-blocks", status_code=201)
def create_time_block(
    data: TimeBlockCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TimeBlockOut:
    if get_level(user) == "agent":
        data.user_id = user.id
    target = db.get(User, data.user_id)
    if not target or target.tenant_id != user.tenant_id:
        raise HTTPException(404, "Usuario no encontrado")
    if data.end_at <= data.start_at:
        raise HTTPException(422, "La hora de fin debe ser posterior a la de inicio")
    block = TimeBlock(
        tenant_id=user.tenant_id,
        user_id=data.user_id,
        start_at=as_utc(data.start_at),
        end_at=as_utc(data.end_at),
        reason=data.reason,
        title=data.title,
    )
    db.add(block)
    db.commit()
    db.refresh(block)
    return _block_out(block)


@router.delete("/time-blocks/{block_id}")
def delete_time_block(
    block_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    block = db.get(TimeBlock, block_id)
    if not block or block.tenant_id != user.tenant_id:
        raise HTTPException(404, "Bloque no encontrado")
    if get_level(user) == "agent" and block.user_id != user.id:
        raise HTTPException(403, "No tienes acceso a este bloque")
    db.delete(block)
    db.commit()
    return {"ok": True}


# --- User Schedule ---

@router.get("/user-schedule/{target_user_id}")
def get_user_schedule(
    target_user_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    target = db.get(User, target_user_id)
    if not target or target.tenant_id != user.tenant_id:
        raise HTTPException(404, "Usuario no encontrado")
    schedule, tz_name = get_effective_schedule(db, user.tenant_id, target_user_id)
    sched_row = db.scalar(
        select(UserSchedule).where(
            UserSchedule.tenant_id == user.tenant_id,
            UserSchedule.user_id == target_user_id,
        )
    )
    return {
        "user_id": target_user_id,
        "has_custom_schedule": sched_row is not None and sched_row.schedule_json is not None,
        "timezone": tz_name,
        "schedule": schedule,
    }


@router.put("/user-schedule/{target_user_id}")
def set_user_schedule(
    target_user_id: str,
    data: UserScheduleUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if get_level(user) == "agent" and target_user_id != user.id:
        raise HTTPException(403, "Solo puedes editar tu propio horario")
    target = db.get(User, target_user_id)
    if not target or target.tenant_id != user.tenant_id:
        raise HTTPException(404, "Usuario no encontrado")
    try:
        json.loads(data.schedule_json)
    except (json.JSONDecodeError, TypeError) as exc:
        raise HTTPException(422, "JSON inválido") from exc
    sched = db.scalar(
        select(UserSchedule).where(
            UserSchedule.tenant_id == user.tenant_id,
            UserSchedule.user_id == target_user_id,
        )
    )
    if sched:
        sched.schedule_json = data.schedule_json
        sched.updated_at = utcnow()
    else:
        sched = UserSchedule(
            tenant_id=user.tenant_id,
            user_id=target_user_id,
            schedule_json=data.schedule_json,
        )
        db.add(sched)
    db.commit()
    return {"ok": True}


@router.delete("/user-schedule/{target_user_id}")
def reset_user_schedule(
    target_user_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Elimina el horario personalizado — vuelve al horario del tenant."""
    if get_level(user) == "agent" and target_user_id != user.id:
        raise HTTPException(403, "Solo puedes editar tu propio horario")
    sched = db.scalar(
        select(UserSchedule).where(
            UserSchedule.tenant_id == user.tenant_id,
            UserSchedule.user_id == target_user_id,
        )
    )
    if sched:
        db.delete(sched)
        db.commit()
    return {"ok": True}


# --- Google Calendar ---

@router.get("/google/auth-url")
def google_auth_url(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from ..services.google_calendar import _get_oauth_creds
    try:
        _get_oauth_creds(db, user.tenant_id)
    except RuntimeError:
        raise HTTPException(501, "Google Calendar no está configurado. Agrega las credenciales en Configuración.")
    state = _sign_state(f"{user.tenant_id}:{user.id}")
    return {"url": get_auth_url(state, db=db, tenant_id=user.tenant_id)}


def _sign_state(raw: str) -> str:
    import hashlib, hmac
    from ..config import get_settings
    sig = hmac.new(get_settings().app_secret.encode(), raw.encode(), hashlib.sha256).hexdigest()[:32]
    return f"{raw}:{sig}"


def _verify_state(state: str) -> tuple[str, str] | None:
    import hmac
    parts = state.split(":")
    if len(parts) != 3:
        return None
    tenant_id, user_id, _sig = parts
    if not hmac.compare_digest(_sign_state(f"{tenant_id}:{user_id}"), state):
        return None
    return tenant_id, user_id


@public_router.get("/google/callback")
def google_callback(
    code: str,
    state: str,
    db: Session = Depends(get_db),
):
    parsed = _verify_state(state)
    if not parsed:
        raise HTTPException(400, "Estado inválido")
    tenant_id, user_id = parsed
    target = db.get(User, user_id)
    if not target or target.tenant_id != tenant_id:
        raise HTTPException(404, "Usuario no encontrado")

    try:
        tokens = exchange_code(code, db=db, tenant_id=tenant_id)
    except Exception as exc:
        logger.exception("Google OAuth exchange failed")
        raise HTTPException(400, f"Error al conectar con Google: {exc}") from exc

    from ..secrets import encrypt_credentials
    from datetime import timedelta, timezone as tz
    creds = {
        "access_token": tokens["access_token"],
        "refresh_token": tokens.get("refresh_token", ""),
        "expires_at": (datetime.now(tz.utc) + timedelta(seconds=tokens.get("expires_in", 3600))).isoformat(),
    }

    conn = db.scalar(
        select(GoogleCalendarConnection).where(
            GoogleCalendarConnection.tenant_id == tenant_id,
            GoogleCalendarConnection.user_id == user_id,
        )
    )
    if conn:
        conn.credentials_encrypted = encrypt_credentials(creds)
        conn.sync_enabled = True
    else:
        conn = GoogleCalendarConnection(
            tenant_id=tenant_id,
            user_id=user_id,
            credentials_encrypted=encrypt_credentials(creds),
        )
        db.add(conn)
    db.commit()

    from fastapi.responses import HTMLResponse
    return HTMLResponse("<html><body><h2>Google Calendar conectado correctamente.</h2><p>Puedes cerrar esta ventana.</p></body></html>")


@router.get("/google/status")
def google_status(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    target_id = user.id
    conn = db.scalar(
        select(GoogleCalendarConnection).where(
            GoogleCalendarConnection.tenant_id == user.tenant_id,
            GoogleCalendarConnection.user_id == target_id,
        )
    )
    from ..services.google_calendar import _get_oauth_creds
    try:
        _get_oauth_creds(db, user.tenant_id)
        configured = True
    except RuntimeError:
        configured = False
    if not conn:
        return {"connected": False, "configured": configured}
    return {
        "connected": True,
        "configured": configured,
        "sync_enabled": conn.sync_enabled,
        "calendar_id": conn.calendar_id,
        "last_synced_at": conn.last_synced_at.isoformat() if conn.last_synced_at else None,
    }


@router.delete("/google/disconnect")
def google_disconnect(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conn = db.scalar(
        select(GoogleCalendarConnection).where(
            GoogleCalendarConnection.tenant_id == user.tenant_id,
            GoogleCalendarConnection.user_id == user.id,
        )
    )
    if conn:
        db.delete(conn)
        db.commit()
    return {"ok": True}


@router.post("/google/sync")
def google_sync_now(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    synced = sync_from_google(db, user.tenant_id, user.id)
    return {"ok": True, "synced_events": synced}
