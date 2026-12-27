"""AI-facing scheduling helpers.

These functions are called by the AI responder when it uses the scheduling
tools.  They wrap the existing scheduling service so the AI can check
availability, create appointments, and manage (reschedule / cancel) them
through DeepSeek tool calls (see ai_responder.call_llm).
"""
import json
import logging
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Appointment, Contact, Conversation, Tenant, User, utcnow
from ..schemas import AppointmentCreateRequest
from .business_hours import DAY_NAMES
from .scheduling import (
    check_overlap,
    create_appointment,
    get_available_slots,
    get_duration_for_type,
    get_effective_schedule,
    spread_slots,
    validate_within_schedule,
)
from .timezones import as_utc, format_fecha_es, get_tenant_tz

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Tool definitions (input_schema; ai_responder las convierte al formato de DeepSeek)
# ---------------------------------------------------------------------------

APPOINTMENT_TYPE_LABELS = {"call": "Llamada", "visit": "Visita", "meeting": "Reunión"}

_TYPE_PROPERTY = {
    "type": "string",
    "enum": ["call", "visit", "meeting"],
    "description": (
        "Tipo de cita: 'call' (llamada), 'visit' (visita presencial) o 'meeting' (reunión). "
        "Por defecto 'call'. La duración sale de la configuración de cada tipo."
    ),
}

SCHEDULING_TOOLS = [
    {
        "name": "check_availability",
        "description": (
            "Consulta los horarios libres para agendar una cita en los próximos días de atención. "
            "Devuelve cada horario con su fecha completa (día, número, mes y año) y su fecha ISO 8601 "
            "exacta, que es la que debes pasar a create_appointment."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "num_days": {
                    "type": "integer",
                    "description": "Cantidad de días de atención a consultar (default 3, máx 7).",
                },
                "appointment_type": _TYPE_PROPERTY,
                "date_from": {
                    "type": "string",
                    "description": (
                        "Opcional. Fecha desde la que buscar, formato YYYY-MM-DD "
                        "(por ejemplo si el cliente pide 'el próximo martes')."
                    ),
                },
            },
            "required": [],
        },
    },
    {
        "name": "create_appointment",
        "description": (
            "Crea una cita con el cliente. Usa exactamente la fecha ISO de uno de los "
            "horarios que devolvió check_availability."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "datetime_iso": {
                    "type": "string",
                    "description": (
                        "Fecha y hora de inicio en ISO 8601 con zona, copiada de check_availability, "
                        "p. ej. '2026-12-31T16:00:00-05:00'."
                    ),
                },
                "appointment_type": _TYPE_PROPERTY,
                "notes": {
                    "type": "string",
                    "description": "Notas opcionales sobre la cita.",
                },
            },
            "required": ["datetime_iso"],
        },
    },
    {
        "name": "manage_appointment",
        "description": (
            "Reagenda o cancela la cita activa del cliente. "
            "Busca automáticamente la próxima cita activa del contacto."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["reschedule", "cancel"],
                    "description": "Acción a realizar.",
                },
                "new_datetime_iso": {
                    "type": "string",
                    "description": (
                        "Nueva fecha/hora en ISO 8601 con zona (solo para reschedule), "
                        "copiada de check_availability."
                    ),
                },
            },
            "required": ["action"],
        },
    },
]

SCHEDULING_PROMPT_SECTION = """
INSTRUCCIONES DE AGENDAMIENTO:
Tienes herramientas para agendar citas (llamadas, visitas o reuniones). NUNCA respondas [ESCALATE] ni digas "te comunico con un asesor" cuando el cliente quiera agendar — TÚ agendas directamente usando las herramientas.

Flujo natural:
1. Primero responde las preguntas del cliente de forma natural y completa.
2. NO ofrezcas agendar en cada mensaje. Deja que la conversación fluya.
3. Solo sugiere agendar una llamada cuando:
   - El cliente ya no tiene más preguntas inmediatas, O
   - El cliente muestra interés claro (pide visita, quiere negociar, pregunta por pasos siguientes), O
   - El cliente lo pide directamente.
4. Cuando llegue el momento, sugiere casualmente: "Si quieres, puedo coordinar una llamada para que resolvamos todo."
5. Si el cliente acepta, usa check_availability para ver horarios y presenta opciones breves.
6. Cuando el cliente elija horario, usa create_appointment para confirmar. SIEMPRE confirma la cita con un mensaje claro.
7. Si el cliente pide cambiar o cancelar, usa manage_appointment.

Reglas:
- NO repitas la invitación a agendar si ya la ofreciste y el cliente no respondió a eso.
- Sé breve con los horarios al escribirle al cliente ("jueves 31 a las 4 pm"), pero usa SIEMPRE la fecha ISO exacta que devolvió check_availability al crear la cita. Nunca inventes la fecha ni el año: guíate por la FECHA Y HORA ACTUAL.
- Si el cliente pide un día u hora que no aparece en check_availability, dile que no hay atención o no está libre y ofrece los horarios disponibles.
- Si no hay slots disponibles, dile que se comunicarán pronto con él.
- Si el cliente pide hablar con un asesor por otro motivo (queja, tema no relacionado), ahí sí puedes usar [ESCALATE].
"""


# ---------------------------------------------------------------------------
# Tool execution
# ---------------------------------------------------------------------------

def _pick_user_for_call(db: Session, tenant_id: str, conversation: Conversation) -> str | None:
    """Pick the user (agent) who will make the call.

    Priority:
    1. The conversation's assigned user (already handling this client).
    2. Any active agent via round-robin (from assignment.py logic).
    3. The tenant owner/admin as fallback.
    """
    if conversation.assigned_user_id:
        return conversation.assigned_user_id

    from .assignment import pick_agent
    agent_id = pick_agent(db, tenant_id)
    if agent_id:
        return agent_id

    # Fallback: first owner or admin
    owner = db.scalar(
        select(User).where(
            User.tenant_id == tenant_id,
            User.role.in_(["owner", "admin"]),
            User.is_active.is_(True),
        ).order_by(User.created_at)
    )
    return owner.id if owner else None


def _get_tz(db: Session, tenant_id: str) -> ZoneInfo:
    return get_tenant_tz(db, tenant_id)


def _appointment_type(args: dict) -> str:
    t = (args.get("appointment_type") or "call").strip().lower()
    return t if t in APPOINTMENT_TYPE_LABELS else "call"


def _next_business_days(
    db: Session, tenant_id: str, user_id: str, num_days: int, start: date | None = None,
) -> list[date]:
    """Los próximos `num_days` días con horario de atención (según el horario efectivo del asesor)."""
    schedule, _tz_name = get_effective_schedule(db, tenant_id, user_id)
    tz = _get_tz(db, tenant_id)
    today = datetime.now(tz).date()
    cursor = max(start or today, today)
    days: list[date] = []
    for _ in range(21):
        if schedule.get(DAY_NAMES[cursor.weekday()]):
            days.append(cursor)
            if len(days) >= num_days:
                break
        cursor += timedelta(days=1)
    return days


def _parse_start(value: str, tz: ZoneInfo) -> datetime:
    dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    return dt


def execute_tool(
    tool_name: str,
    arguments: dict,
    db: Session,
    tenant_id: str,
    contact: Contact,
    conversation: Conversation,
) -> str:
    """Execute a scheduling tool and return a text result for the AI."""
    try:
        if tool_name == "check_availability":
            return _exec_check_availability(db, tenant_id, conversation, arguments)
        elif tool_name == "create_appointment":
            return _exec_create_appointment(db, tenant_id, contact, conversation, arguments)
        elif tool_name == "manage_appointment":
            return _exec_manage_appointment(db, tenant_id, contact, arguments)
        else:
            return f"Error: herramienta '{tool_name}' no reconocida."
    except Exception as exc:
        logger.exception("AI scheduling tool error: %s", tool_name)
        return f"Error interno al ejecutar {tool_name}: {exc}"


SLOTS_PER_DAY = 6


def _exec_check_availability(
    db: Session, tenant_id: str, conversation: Conversation, args: dict,
) -> str:
    try:
        num_days = int(args.get("num_days") or 3)
    except (TypeError, ValueError):
        num_days = 3
    num_days = max(1, min(num_days, 7))
    appt_type = _appointment_type(args)

    start = None
    if args.get("date_from"):
        try:
            start = date.fromisoformat(str(args["date_from"])[:10])
        except ValueError:
            start = None

    user_id = _pick_user_for_call(db, tenant_id, conversation)
    if not user_id:
        return "No hay asesores disponibles en este momento."

    duration = get_duration_for_type(db, tenant_id, appt_type)
    # Candidatos de sobra: hoy puede no tener horas libres o un día puede estar lleno.
    days = _next_business_days(db, tenant_id, user_id, num_days + 7, start)
    tz = _get_tz(db, tenant_id)

    lines: list[str] = []
    days_with_slots = 0
    for d in days:
        if days_with_slots >= num_days:
            break
        slots = get_available_slots(db, tenant_id, user_id, d, duration)
        if not slots:
            continue
        days_with_slots += 1
        lines.append(f"• {format_fecha_es(d, with_time=False).capitalize()}:")
        for s in spread_slots(slots, SLOTS_PER_DAY):
            local = s["start"].astimezone(tz)
            lines.append(f"  - {local.strftime('%H:%M')} → {local.isoformat()}")

    if not lines:
        return "No hay horarios disponibles en los próximos días. Sugiérele al cliente que se comunicarán pronto."

    label = APPOINTMENT_TYPE_LABELS[appt_type].lower()
    header = (
        f"Hoy es {format_fecha_es(datetime.now(tz))} (zona horaria {tz.key}).\n"
        f"Horarios libres para {label} ({duration} min). "
        "Para agendar, pasa a create_appointment la fecha ISO exacta que aparece después de la flecha:\n"
    )
    return header + "\n".join(lines)


def _exec_create_appointment(
    db: Session, tenant_id: str, contact: Contact,
    conversation: Conversation, args: dict,
) -> str:
    datetime_iso = args.get("datetime_iso")
    if not datetime_iso:
        return "Error: falta el parámetro datetime_iso."

    tz = _get_tz(db, tenant_id)
    try:
        start_at = _parse_start(str(datetime_iso), tz)
    except ValueError:
        return f"Error: formato de fecha inválido: '{datetime_iso}'. Usa la fecha ISO que devolvió check_availability."

    user_id = _pick_user_for_call(db, tenant_id, conversation)
    if not user_id:
        return "No hay asesores disponibles para agendar."

    appt_type = _appointment_type(args)
    duration = get_duration_for_type(db, tenant_id, appt_type)
    end_at = start_at + timedelta(minutes=duration)

    error = validate_within_schedule(db, tenant_id, user_id, start_at, end_at)
    if error:
        return f"No se agendó. {error}"

    if check_overlap(db, tenant_id, user_id, start_at, end_at):
        return "Ese horario ya está ocupado. Usa check_availability para ver los horarios libres."

    notes = args.get("notes", "")
    label = APPOINTMENT_TYPE_LABELS[appt_type]
    title = f"{label} con {contact.name}"

    data = AppointmentCreateRequest(
        user_id=user_id,
        contact_id=contact.id,
        conversation_id=conversation.id,
        title=title[:300],
        appointment_type=appt_type,
        start_at=start_at,
        end_at=end_at,
        notes=notes or None,
    )

    try:
        appt = create_appointment(db, tenant_id, data, booked_via="ai")
    except Exception as exc:
        return f"No se pudo agendar: {getattr(exc, 'detail', exc)}"

    # Una cita agendada = el cliente avanza en el embudo
    if contact.pipeline_stage in ("nuevo", "contactado", "cotizando"):
        contact.pipeline_stage = "negociando"
    conversation.segment = "hot"

    # Try to sync with Google Calendar
    try:
        from .google_calendar import sync_appointment_to_google
        sync_appointment_to_google(db, appt)
    except Exception:
        pass

    formatted = format_fecha_es(start_at.astimezone(tz))
    return (
        f"Cita creada exitosamente.\n"
        f"{label} agendada para el {formatted} (hora de {tz.key}).\n"
        f"Duración: {duration} minutos.\n"
        f"Confirma al cliente la fecha y hora."
    )


def _exec_manage_appointment(
    db: Session, tenant_id: str, contact: Contact, args: dict,
) -> str:
    action = args.get("action")
    if action not in ("reschedule", "cancel"):
        return "Error: action debe ser 'reschedule' o 'cancel'."

    # La próxima cita activa del contacto (o la más reciente si ninguna es futura)
    active = db.scalars(
        select(Appointment).where(
            Appointment.tenant_id == tenant_id,
            Appointment.contact_id == contact.id,
            Appointment.status.in_(["scheduled", "confirmed"]),
        ).order_by(Appointment.start_at)
    ).all()
    if not active:
        return "El cliente no tiene citas activas para modificar."
    now_utc = datetime.now(timezone.utc)
    upcoming = [a for a in active if as_utc(a.start_at) > now_utc]
    appt = upcoming[0] if upcoming else active[-1]

    tz = _get_tz(db, tenant_id)

    if action == "cancel":
        appt.status = "cancelled"
        appt.updated_at = utcnow()
        try:
            from .google_calendar import delete_google_event
            delete_google_event(db, appt)
        except Exception:
            pass
        db.flush()
        when = format_fecha_es(as_utc(appt.start_at).astimezone(tz))
        return f"Cita del {when} cancelada exitosamente. Confirma al cliente que su cita fue cancelada."

    # Reschedule
    new_dt_str = args.get("new_datetime_iso")
    if not new_dt_str:
        return "Error: para reagendar necesitas el parámetro new_datetime_iso."

    try:
        new_start = _parse_start(str(new_dt_str), tz)
    except ValueError:
        return f"Error: formato de fecha inválido: '{new_dt_str}'."

    duration = (as_utc(appt.end_at) - as_utc(appt.start_at)).total_seconds() / 60
    new_end = new_start + timedelta(minutes=duration)

    error = validate_within_schedule(db, tenant_id, appt.user_id, new_start, new_end)
    if error:
        return f"No se reagendó. {error}"

    if check_overlap(db, tenant_id, appt.user_id, new_start, new_end, exclude_id=appt.id):
        return "Ese horario ya está ocupado. Usa check_availability para ver los horarios libres."

    appt.start_at = as_utc(new_start)
    appt.end_at = as_utc(new_end)
    appt.updated_at = utcnow()
    db.flush()

    try:
        from .google_calendar import sync_appointment_to_google
        sync_appointment_to_google(db, appt)
    except Exception:
        pass

    formatted = format_fecha_es(new_start.astimezone(tz))
    return f"Cita reagendada exitosamente para el {formatted} (hora de {tz.key}). Confirma al cliente."
