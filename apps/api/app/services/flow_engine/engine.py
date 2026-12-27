"""Core flow execution engine.

One execution per contact+flow. Processes nodes sequentially,
handles waiting states, and advances on incoming messages.
"""
import json
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ...models import (
    ConversationFlow, ConversationFlowEdge, ConversationFlowNode,
    FlowExecution, FlowExecutionLog, Conversation, Message, utcnow,
)
from .node_handlers import HANDLERS

logger = logging.getLogger(__name__)

DEFAULT_EXPIRY_MINUTES = 60 * 24


def start_flow(db: Session, flow: ConversationFlow, conversation: Conversation) -> FlowExecution | None:
    existing = db.scalar(
        select(FlowExecution).where(
            FlowExecution.flow_id == flow.id,
            FlowExecution.conversation_id == conversation.id,
            FlowExecution.status.in_(["running", "waiting"]),
        )
    )
    if existing:
        logger.info("Flow %s already running for conversation %s", flow.id, conversation.id)
        return None

    start_node = _find_start_node(db, flow.id)
    if not start_node:
        logger.warning("Flow %s has no start node", flow.id)
        return None

    execution = FlowExecution(
        tenant_id=flow.tenant_id,
        flow_id=flow.id,
        conversation_id=conversation.id,
        contact_id=conversation.contact_id,
        current_node_id=start_node.id,
        status="running",
        expires_at=utcnow() + timedelta(minutes=DEFAULT_EXPIRY_MINUTES),
    )
    db.add(execution)
    db.flush()

    _log(db, execution.id, start_node.id, "start")
    _execute_from(db, execution, start_node)
    return execution


def resume_flow(db: Session, execution: FlowExecution, incoming: Message) -> bool:
    if execution.status != "waiting":
        return False

    node = db.get(ConversationFlowNode, execution.current_node_id)
    if not node:
        execution.status = "failed"
        _log(db, execution.id, None, "error", "Current node not found")
        db.commit()
        return False

    handler = HANDLERS.get(node.type)
    if not handler:
        execution.status = "failed"
        db.commit()
        return False

    config = json.loads(node.config_json) if node.config_json else {}
    result = handler.on_message(config, incoming, json.loads(execution.state_json or "{}"))

    if result is None:
        return False

    state = json.loads(execution.state_json or "{}")
    state.update(result.get("state_updates", {}))

    if state.pop("_create_appointment", None):
        _create_appointment_from_state(db, execution, state)
        _send_appointment_confirmation(db, execution, state)

    execution.state_json = json.dumps(state)

    _log(db, execution.id, node.id, "message_received", json.dumps({"text": incoming.content[:200]}))

    next_handle = result.get("next_handle", "default")
    next_node = _find_next_node(db, execution.flow_id, node.id, next_handle)

    if next_node:
        execution.current_node_id = next_node.id
        execution.status = "running"
        _execute_from(db, execution, next_node)
    else:
        execution.status = "completed"
        _log(db, execution.id, node.id, "completed")

    db.commit()
    return True


def _execute_from(db: Session, execution: FlowExecution, node: ConversationFlowNode) -> None:
    max_steps = 50
    current = node
    logger.debug("_execute_from: starting at node %s type=%s flow_id=%s", node.id, node.type, execution.flow_id)

    for _ in range(max_steps):
        handler = HANDLERS.get(current.type)
        logger.debug("_execute_from: step node=%s type=%s handler=%s", current.id, current.type, handler is not None)
        if not handler:
            logger.warning("No handler for node type %s", current.type)
            execution.status = "failed"
            _log(db, execution.id, current.id, "error", f"Unknown node type: {current.type}")
            break

        config = json.loads(current.config_json) if current.config_json else {}
        state = json.loads(execution.state_json or "{}")
        result = handler.execute(db, config, execution, state)

        if result.get("state_updates"):
            state.update(result["state_updates"])
            execution.state_json = json.dumps(state)

        _log(db, execution.id, current.id, "execute", json.dumps(result.get("log_detail")))

        if result.get("wait"):
            execution.status = "waiting"
            execution.current_node_id = current.id
            if result.get("timeout_minutes"):
                execution.expires_at = utcnow() + timedelta(minutes=result["timeout_minutes"])
            break

        if result.get("end"):
            execution.status = "completed"
            _log(db, execution.id, current.id, "completed")
            break

        next_handle = result.get("next_handle", "default")
        next_node = _find_next_node(db, execution.flow_id, current.id, next_handle)

        if not next_node:
            execution.status = "completed"
            _log(db, execution.id, current.id, "completed", "No next node")
            break

        execution.current_node_id = next_node.id
        current = next_node

    db.commit()


def _find_start_node(db: Session, flow_id: str) -> ConversationFlowNode | None:
    node = db.scalar(
        select(ConversationFlowNode).where(
            ConversationFlowNode.flow_id == flow_id,
            ConversationFlowNode.type == "start",
        )
    )
    if node:
        return node
    return db.scalar(
        select(ConversationFlowNode).where(ConversationFlowNode.flow_id == flow_id)
        .order_by(ConversationFlowNode.position_y, ConversationFlowNode.position_x)
    )


def _find_next_node(db: Session, flow_id: str, source_node_id: str, handle: str) -> ConversationFlowNode | None:
    from sqlalchemy import func
    total = db.scalar(
        select(func.count()).select_from(ConversationFlowEdge).where(
            ConversationFlowEdge.flow_id == flow_id,
        )
    )
    logger.debug("_find_next_node: flow=%s source=%s handle=%s total_edges=%s", flow_id, source_node_id, handle, total)
    edge = db.scalar(
        select(ConversationFlowEdge).where(
            ConversationFlowEdge.flow_id == flow_id,
            ConversationFlowEdge.source_node_id == source_node_id,
            ConversationFlowEdge.source_handle == handle,
        )
    )
    if not edge and handle != "timeout":
        # Sin salida exacta: se usa cualquier otra salida del nodo, salvo la de
        # "Sin respuesta" (timeout), que solo la toma el programador por reloj.
        edge = db.scalar(
            select(ConversationFlowEdge).where(
                ConversationFlowEdge.flow_id == flow_id,
                ConversationFlowEdge.source_node_id == source_node_id,
                or_(ConversationFlowEdge.source_handle.is_(None), ConversationFlowEdge.source_handle != "timeout"),
            )
        )
    if not edge:
        logger.debug("_find_next_node: no edge found")
        return None
    logger.debug("_find_next_node: found edge -> %s", edge.target_node_id)
    return db.get(ConversationFlowNode, edge.target_node_id)


def _create_appointment_from_state(db: Session, execution: FlowExecution, state: dict) -> None:
    from ..scheduling import create_appointment
    from ...schemas import AppointmentCreateRequest

    try:
        notes_parts = []
        # Cada campo "flow_<nombre>" que llenó el cliente va a las notas de la cita.
        label_map = {"flow_telefono": "Teléfono", "flow_intencion": "Intención", "flow_notas": "Notas"}
        for key, val in state.items():
            if not key.startswith("flow_") or key == "flow_nombre" or not val:
                continue
            label = label_map.get(key) or key[5:].replace("_", " ").capitalize()
            notes_parts.append(f"{label}: {val}")

        if execution.contact_id:
            from ...models import Contact
            contact = db.get(Contact, execution.contact_id)
            if contact:
                if state.get("flow_nombre"):
                    contact.name = state["flow_nombre"]
                if state.get("flow_telefono"):
                    contact.phone = str(state["flow_telefono"])
                if state.get("flow_dni"):
                    contact.document_type = contact.document_type or "DNI"
                    contact.document_number = str(state["flow_dni"])

        appt_type = state.get("schedule_type", "call")
        type_labels = {"call": "Llamada", "llamada": "Llamada", "visita": "Visita", "meeting": "Reunión"}
        title = type_labels.get(appt_type, appt_type.capitalize())

        req = AppointmentCreateRequest(
            user_id=state["appointment_user_id"],
            title=title,
            appointment_type="call" if appt_type == "llamada" else appt_type,
            start_at=datetime.fromisoformat(state["appointment_start"]),
            end_at=datetime.fromisoformat(state["appointment_end"]),
            contact_id=execution.contact_id,
            conversation_id=execution.conversation_id,
            notes="\n".join(notes_parts) if notes_parts else None,
        )
        appt = create_appointment(db, execution.tenant_id, req, booked_via="whatsapp_flow")
        state["appointment_id"] = appt.id
        from zoneinfo import ZoneInfo
        from ..timezones import DEFAULT_TIMEZONE, as_utc, is_valid_timezone
        tz_name = state.get("schedule_timezone")
        local_start = as_utc(appt.start_at).astimezone(ZoneInfo(tz_name if is_valid_timezone(tz_name) else DEFAULT_TIMEZONE))
        state["appointment_date"] = local_start.strftime("%d/%m/%Y")
        state["appointment_time"] = local_start.strftime("%H:%M")
        _log(db, execution.id, execution.current_node_id, "appointment_created", json.dumps({"id": appt.id}))
    except Exception as e:
        logger.exception("Failed to create appointment from flow")
        state["appointment_error"] = str(e)


def _send_appointment_confirmation(db: Session, execution: FlowExecution, state: dict) -> None:
    """Avisa al cliente si su cita quedó agendada o si ese horario ya no se pudo tomar."""
    from .node_handlers import SendTextHandler

    if state.get("appointment_id"):
        text = state.get("appointment_confirmation") or "Tu cita fue agendada para {{appointment_date}} a las {{appointment_time}}"
        text = text.replace("{{appointment_date}}", str(state.get("appointment_date", ""))).replace(
            "{{appointment_time}}", str(state.get("appointment_time", "")))
    else:
        text = "No pudimos agendar ese horario porque ya no está disponible. Escríbenos y te ayudamos a elegir otro."
    try:
        SendTextHandler().execute(db, {"text": text}, execution, {})
    except Exception:
        logger.exception("No se pudo enviar la confirmación de la cita")


def _log(db: Session, execution_id: str, node_id: str | None, action: str, detail: str | None = None) -> None:
    db.add(FlowExecutionLog(execution_id=execution_id, node_id=node_id, action=action, detail_json=detail))
