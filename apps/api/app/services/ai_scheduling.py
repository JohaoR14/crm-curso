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
from .business_hours import DAY_NAMES, DEFAULT_SCHEDULE, DEFAULT_TIMEZONE, _get_hours_config
from .scheduling import (
    check_overlap,
    create_appointment,
    get_available_slots,
    get_duration_for_type,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Tool definitions (input_schema; ai_responder las convierte al formato de DeepSeek)
# ---------------------------------------------------------------------------

SCHEDULING_TOOLS = [
    {
        "name": "check_availability",
        "description": (
            "Consulta los horarios disponibles para agendar una llamada "
            "en los próximos días hábiles. Devuelve una lista de horarios libres "
            "agrupados por día."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "num_days": {
                    "type": "integer",
                    "description": "Cantidad de días hábiles a consultar (default 3, máx 5).",
                },
            },
            "required": [],
        },
    },
    {
        "name": "create_appointment",
        "description": (
            "Crea una cita de llamada con el cliente. Usa uno de los horarios "
            "que devolvió check_availability."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "datetime_iso": {
                    "type": "string",
                    "description": (
                        "Fecha y hora de inicio en formato ISO 8601, "
                        "e.g. '2026-11-19T14:00:00-05:00'. "
                        "Debe ser uno de los horarios disponibles."
                    ),
                },
                "notes": {
                    "type": "string",
                    "description": "Notas opcionales sobre la llamada.",
                },
            },
            "required": ["datetime_iso"],
        },
    },
    {
        "name": "manage_appointment",
        "description": (
            "Reagenda o cancela la cita activa del cliente. "
            "Busca automáticamente la cita más reciente del contacto."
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
                        "Nueva fecha/hora en ISO 8601 (solo para reschedule). "
                        "Debe ser un horario disponible."
                    ),
                },
            },
            "required": ["action"],
        },
    },
]

SCHEDULING_PROMPT_SECTION = """
INSTRUCCIONES DE AGENDAMIENTO:
Tienes herramientas para agendar llamadas. NUNCA respondas [ESCALATE] ni digas "te comunico con un asesor" cuando el cliente quiera agendar — TÚ agendas directamente usando las herramientas.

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
- Sé breve con los horarios: "Jueves 19 a las 9am" en vez de formatos largos.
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
    tenant = db.get(Tenant, tenant_id)
    if tenant:
        config = _get_hours_config(tenant)
        tz_name = config.get("timezone", DEFAULT_TIMEZONE)
    else:
        tz_name = DEFAULT_TIMEZONE
    try:
        return ZoneInfo(tz_name)
    except Exception:
        return ZoneInfo(DEFAULT_TIMEZONE)


def _next_business_days(db: Session, tenant_id: str, num_days: int) -> list[date]:
    """Return the next `num_days` business days (days with a schedule entry)."""
    tenant = db.get(Tenant, tenant_id)
    config = _get_hours_config(tenant) if tenant else {}
    schedule = config.get("schedule", DEFAULT_SCHEDULE)
    tz = _get_tz(db, tenant_id)

    today = datetime.now(tz).date()
    days: list[date] = []
    cursor = today
    # Look up to 14 calendar days ahead to find enough business days
    for _ in range(14):
        day_name = DAY_NAMES[cursor.weekday()]
        if day_name in schedule:
            days.append(cursor)
            if len(days) >= num_days:
                break
        cursor += timedelta(days=1)
    return days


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


def _exec_check_availability(
    db: Session, tenant_id: str, conversation: Conversation, args: dict,
) -> str:
    num_days = min(int(args.get("num_days", 3)), 5)
    user_id = _pick_user_for_call(db, tenant_id, conversation)
    if not user_id:
        return "No hay asesores disponibles en este momento."

    duration = get_duration_for_type(db, tenant_id, "call")
    days = _next_business_days(db, tenant_id, num_days)
    tz = _get_tz(db, tenant_id)

    lines: list[str] = []
    total_slots = 0
    for d in days:
        slots = get_available_slots(db, tenant_id, user_id, d, duration)
        if not slots:
            continue
        # Show max 3 slots per day to keep it manageable
        day_label = d.strftime("%A %d de %B").capitalize()
        slot_times = []
        for s in slots[:3]:
            local = s["start"].astimezone(tz)
            slot_times.append(local.strftime("%I:%M %p").lstrip("0").lower())
        lines.append(f"• {day_label}: {', '.join(slot_times)}")
        total_slots += len(slot_times)

    if not lines:
        return "No hay horarios disponibles en los próximos días. Sugiérele al cliente que se comunicarán pronto."

    header = f"Horarios disponibles para llamada ({duration} min):\n"
    return header + "\n".join(lines)


def _exec_create_appointment(
    db: Session, tenant_id: str, contact: Contact,
    conversation: Conversation, args: dict,
) -> str:
    datetime_iso = args.get("datetime_iso")
    if not datetime_iso:
        return "Error: falta el parámetro datetime_iso."

    try:
        start_at = datetime.fromisoformat(datetime_iso)
        if start_at.tzinfo is None:
            tz = _get_tz(db, tenant_id)
            start_at = start_at.replace(tzinfo=tz)
    except ValueError:
        return f"Error: formato de fecha inválido: '{datetime_iso}'. Usa ISO 8601."

    user_id = _pick_user_for_call(db, tenant_id, conversation)
    if not user_id:
        return "No hay asesores disponibles para agendar."

    duration = get_duration_for_type(db, tenant_id, "call")
    end_at = start_at + timedelta(minutes=duration)

    # Verify no overlap
    if check_overlap(db, tenant_id, user_id, start_at, end_at):
        return "Ese horario ya está ocupado. Usa check_availability para ver los horarios libres."

    notes = args.get("notes", "")
    title = f"Llamada con {contact.name}"

    data = AppointmentCreateRequest(
        user_id=user_id,
        contact_id=contact.id,
        conversation_id=conversation.id,
        title=title[:300],
        appointment_type="call",
        start_at=start_at,
        end_at=end_at,
        notes=notes or None,
    )

    try:
        appt = create_appointment(db, tenant_id, data, booked_via="ai")
    except Exception as exc:
        return f"No se pudo agendar: {exc}"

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

    tz = _get_tz(db, tenant_id)
    local_start = start_at.astimezone(tz)
    formatted = local_start.strftime("%A %d de %B a las %I:%M %p").lstrip("0")

    return (
        f"Cita creada exitosamente.\n"
        f"Llamada agendada para {formatted}.\n"
        f"Duración: {duration} minutos.\n"
        f"Confirma al cliente la fecha y hora."
    )


def _exec_manage_appointment(
    db: Session, tenant_id: str, contact: Contact, args: dict,
) -> str:
    action = args.get("action")
    if action not in ("reschedule", "cancel"):
        return "Error: action debe ser 'reschedule' o 'cancel'."

    # Find the most recent active appointment for this contact
    appt = db.scalar(
        select(Appointment).where(
            Appointment.tenant_id == tenant_id,
            Appointment.contact_id == contact.id,
            Appointment.status == "scheduled",
        ).order_by(Appointment.start_at.desc())
    )
    if not appt:
        return "El cliente no tiene citas activas para modificar."

    if action == "cancel":
        appt.status = "cancelled"
        appt.updated_at = utcnow()
        try:
            from .google_calendar import delete_google_event
            delete_google_event(db, appt)
        except Exception:
            pass
        db.flush()
        return "Cita cancelada exitosamente. Confirma al cliente que su cita fue cancelada."

    # Reschedule
    new_dt_str = args.get("new_datetime_iso")
    if not new_dt_str:
        return "Error: para reagendar necesitas el parámetro new_datetime_iso."

    try:
        new_start = datetime.fromisoformat(new_dt_str)
        if new_start.tzinfo is None:
            tz = _get_tz(db, tenant_id)
            new_start = new_start.replace(tzinfo=tz)
    except ValueError:
        return f"Error: formato de fecha inválido: '{new_dt_str}'."

    duration = (appt.end_at - appt.start_at).total_seconds() / 60
    new_end = new_start + timedelta(minutes=duration)

    if check_overlap(db, tenant_id, appt.user_id, new_start, new_end, exclude_id=appt.id):
        return "Ese horario ya está ocupado. Usa check_availability para ver los horarios libres."

    appt.start_at = new_start
    appt.end_at = new_end
    appt.updated_at = utcnow()
    db.flush()

    try:
        from .google_calendar import sync_appointment_to_google
        sync_appointment_to_google(db, appt)
    except Exception:
        pass

    tz = _get_tz(db, tenant_id)
    local_start = new_start.astimezone(tz)
    formatted = local_start.strftime("%A %d de %B a las %I:%M %p").lstrip("0")
    return f"Cita reagendada exitosamente para {formatted}. Confirma al cliente."
