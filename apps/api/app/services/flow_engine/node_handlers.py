"""Node handlers for conversation flow execution.

Each handler implements execute() (run the node) and optionally on_message()
(process an incoming message while waiting at this node).
"""
import json
import logging
from abc import ABC, abstractmethod
from typing import Any

from sqlalchemy.orm import Session

from ...models import FlowExecution, Message

logger = logging.getLogger(__name__)


class NodeHandler(ABC):
    @abstractmethod
    def execute(self, db: Session, config: dict, execution: FlowExecution, state: dict) -> dict[str, Any]:
        """Execute the node. Return dict with keys:
        - wait: bool (pause execution, wait for message)
        - end: bool (terminate execution)
        - next_handle: str (which edge to follow, default "default")
        - state_updates: dict (merge into execution state)
        - timeout_minutes: int (expiry for wait nodes)
        - log_detail: any (logged to execution log)
        """
        ...

    def on_message(self, config: dict, message: Message, state: dict) -> dict[str, Any] | None:
        """Process incoming message while waiting. Return None to ignore, or dict with next_handle and state_updates."""
        return {"next_handle": "default"}


class StartHandler(NodeHandler):
    def execute(self, db: Session, config: dict, execution: FlowExecution, state: dict) -> dict[str, Any]:
        return {"next_handle": "default"}


class SendTextHandler(NodeHandler):
    def execute(self, db: Session, config: dict, execution: FlowExecution, state: dict) -> dict[str, Any]:
        text = config.get("text", "")
        for key, val in state.items():
            text = text.replace(f"{{{{{key}}}}}", str(val))

        from ..conversations import adapter_for, get_recipient_id
        from ...models import Channel, Conversation, Message as MsgModel
        conversation = db.get(Conversation, execution.conversation_id)
        if not conversation:
            return {"end": True, "log_detail": "Conversation not found"}

        adapter = adapter_for(conversation.channel)
        recipient = get_recipient_id(db, conversation.contact_id, conversation.channel.type)
        if not recipient:
            return {"end": True, "log_detail": "No recipient"}

        try:
            ext_id = adapter.send_text(recipient, text)
            msg = MsgModel(
                tenant_id=execution.tenant_id,
                conversation_id=execution.conversation_id,
                direction="outbound",
                content=text,
                status="sent",
                external_id=ext_id,
                is_ai=False,
                sender_label="Automatización",
            )
            db.add(msg)
            conversation.last_message_preview = text[:500]
            db.flush()
        except Exception as e:
            logger.exception("Failed to send text in flow node")
            return {"end": True, "log_detail": f"Send failed: {e}"}

        return {"next_handle": "default", "log_detail": {"sent": text[:100]}}


class SendButtonsHandler(NodeHandler):
    def execute(self, db: Session, config: dict, execution: FlowExecution, state: dict) -> dict[str, Any]:
        text = config.get("text", "Elige una opción")
        buttons = config.get("buttons", [])

        from ..conversations import adapter_for, get_recipient_id
        from ...models import Conversation, Message as MsgModel
        conversation = db.get(Conversation, execution.conversation_id)
        if not conversation:
            return {"end": True}

        adapter = adapter_for(conversation.channel)
        recipient = get_recipient_id(db, conversation.contact_id, conversation.channel.type)
        if not recipient:
            return {"end": True}

        try:
            ext_id = adapter.send_interactive_buttons(recipient, text, buttons)
            msg = MsgModel(
                tenant_id=execution.tenant_id,
                conversation_id=execution.conversation_id,
                direction="outbound",
                message_type="interactive",
                message_subtype="buttons",
                content=text,
                metadata_json=json.dumps({"buttons": buttons}),
                status="sent",
                external_id=ext_id,
                is_ai=False,
                sender_label="Automatización",
            )
            db.add(msg)
            db.flush()
        except Exception as e:
            logger.exception("Failed to send buttons")
            return {"end": True, "log_detail": f"Send failed: {e}"}

        return {"wait": True, "timeout_minutes": config.get("timeout_minutes", 60)}

    def on_message(self, config: dict, message: Message, state: dict) -> dict[str, Any] | None:
        buttons = config.get("buttons", [])
        text = message.content.strip().lower()

        for btn in buttons:
            if text == btn.get("title", "").lower() or text == btn.get("id", "").lower():
                return {"next_handle": btn.get("id", "default"), "state_updates": {"last_button": btn.get("id")}}

        return {"next_handle": "default", "state_updates": {"last_input": message.content}}


class SendListHandler(NodeHandler):
    def execute(self, db: Session, config: dict, execution: FlowExecution, state: dict) -> dict[str, Any]:
        text = config.get("text", "Elige una opción")
        button_text = config.get("button_text", "Ver opciones")
        sections = config.get("sections", [])

        from ..conversations import adapter_for, get_recipient_id
        from ...models import Conversation, Message as MsgModel
        conversation = db.get(Conversation, execution.conversation_id)
        if not conversation:
            return {"end": True}

        adapter = adapter_for(conversation.channel)
        recipient = get_recipient_id(db, conversation.contact_id, conversation.channel.type)
        if not recipient:
            return {"end": True}

        try:
            ext_id = adapter.send_interactive_list(recipient, text, button_text, sections)
            msg = MsgModel(
                tenant_id=execution.tenant_id,
                conversation_id=execution.conversation_id,
                direction="outbound",
                message_type="interactive",
                message_subtype="list",
                content=text,
                metadata_json=json.dumps({"sections": sections}),
                status="sent",
                external_id=ext_id,
                is_ai=False,
                sender_label="Automatización",
            )
            db.add(msg)
            db.flush()
        except Exception as e:
            logger.exception("Failed to send list")
            return {"end": True}

        return {"wait": True, "timeout_minutes": config.get("timeout_minutes", 60)}

    def on_message(self, config: dict, message: Message, state: dict) -> dict[str, Any] | None:
        return {"next_handle": "default", "state_updates": {"last_input": message.content}}


class WaitHandler(NodeHandler):
    def execute(self, db: Session, config: dict, execution: FlowExecution, state: dict) -> dict[str, Any]:
        return {"wait": True, "timeout_minutes": config.get("timeout_minutes", 60)}


class ConditionHandler(NodeHandler):
    def execute(self, db: Session, config: dict, execution: FlowExecution, state: dict) -> dict[str, Any]:
        variable = config.get("variable", "")
        operator = config.get("operator", "equals")
        value = config.get("value", "")
        actual = str(state.get(variable, ""))

        if operator == "equals" and actual.lower() == str(value).lower():
            return {"next_handle": "true"}
        elif operator == "contains" and str(value).lower() in actual.lower():
            return {"next_handle": "true"}
        elif operator == "not_empty" and actual:
            return {"next_handle": "true"}
        elif operator == "in" and actual.lower() in [v.strip().lower() for v in str(value).split(",")]:
            return {"next_handle": "true"}
        else:
            return {"next_handle": "false"}


class DelayHandler(NodeHandler):
    def execute(self, db: Session, config: dict, execution: FlowExecution, state: dict) -> dict[str, Any]:
        return {"wait": True, "timeout_minutes": config.get("delay_minutes", 1)}

    def on_message(self, config: dict, message: Message, state: dict) -> dict[str, Any] | None:
        return {"next_handle": "default"}


class HandoffHandler(NodeHandler):
    def execute(self, db: Session, config: dict, execution: FlowExecution, state: dict) -> dict[str, Any]:
        from ...models import Conversation
        conversation = db.get(Conversation, execution.conversation_id)
        if conversation:
            conversation.ai_active = False
            conversation.needs_attention = True
            if config.get("assign_user_id"):
                conversation.assigned_user_id = config["assign_user_id"]

        return {"end": True, "log_detail": "Handed off to human"}


class SendFlowHandler(NodeHandler):
    """Send a WhatsApp Flow to the user."""
    def execute(self, db: Session, config: dict, execution: FlowExecution, state: dict) -> dict[str, Any]:
        wa_flow_id = config.get("wa_flow_id", "")
        body_text = config.get("body_text", "Completa el formulario")
        flow_cta = config.get("flow_cta", "Abrir")
        screen = config.get("screen") or None

        for key, val in state.items():
            body_text = body_text.replace(f"{{{{{key}}}}}", str(val))

        if not wa_flow_id:
            return {"end": True, "log_detail": "No wa_flow_id configured"}

        from ...models import Conversation, WhatsAppFlow
        from ..conversations import adapter_for, get_recipient_id
        from sqlalchemy import select as _select

        conversation = db.get(Conversation, execution.conversation_id)
        if not conversation:
            return {"end": True, "log_detail": "Conversation not found"}

        # Brecha 6: validar que el flow pertenezca al tenant de la conversación
        wa_flow = db.scalar(_select(WhatsAppFlow).where(WhatsAppFlow.id == wa_flow_id, WhatsAppFlow.tenant_id == conversation.tenant_id))
        if not wa_flow or not wa_flow.meta_flow_id:
            return {"end": True, "log_detail": f"WhatsApp Flow not found or not published: {wa_flow_id}"}

        adapter = adapter_for(conversation.channel)
        recipient = get_recipient_id(db, conversation.contact_id, conversation.channel.type)
        if not recipient:
            return {"end": True, "log_detail": "No recipient"}

        mode = "draft" if wa_flow.status == "draft" else "published"

        try:
            ext_id = adapter.send_interactive_flow(
                recipient, body_text, wa_flow.meta_flow_id, flow_cta,
                flow_token=f"{wa_flow.id}:{execution.id}",
                screen=screen,
                mode=mode,
            )
            msg = Message(
                tenant_id=execution.tenant_id,
                conversation_id=execution.conversation_id,
                direction="outbound",
                message_type="interactive",
                message_subtype="flow",
                content=body_text,
                metadata_json=json.dumps({"wa_flow_id": wa_flow_id, "meta_flow_id": wa_flow.meta_flow_id}),
                status="sent",
                external_id=ext_id,
                is_ai=False,
                sender_label="Automatización",
            )
            db.add(msg)
            db.flush()
        except Exception as e:
            logger.exception("Failed to send flow")
            return {"end": True, "log_detail": f"Send flow failed: {e}"}

        return {"wait": True, "timeout_minutes": config.get("timeout_minutes", 120), "log_detail": {"sent_flow": wa_flow_id}}

    def on_message(self, config: dict, message: Message, state: dict) -> dict[str, Any] | None:
        metadata = {}
        if message.metadata_json:
            try:
                metadata = json.loads(message.metadata_json)
            except (json.JSONDecodeError, TypeError):
                pass

        flow_response = metadata.get("flow_response", {})
        if flow_response:
            state_updates = {}
            for key, val in flow_response.items():
                state_updates[f"flow_{key}"] = val
            state_updates["flow_response"] = flow_response

            # If this is a scheduling flow response, parse the slot and trigger appointment creation
            horario = flow_response.get("horario", "")
            if isinstance(horario, str) and horario.startswith("slot_"):
                parts = horario.split("_", 3)
                if len(parts) == 4:
                    state_updates["appointment_user_id"] = parts[1]
                    state_updates["appointment_start"] = parts[2]
                    state_updates["appointment_end"] = parts[3]
                    state_updates["schedule_type"] = flow_response.get("tipo_cita", "call")
                    state_updates["_create_appointment"] = True
                if flow_response.get("nombre"):
                    state_updates["flow_nombre"] = flow_response["nombre"]
                if flow_response.get("telefono"):
                    state_updates["flow_telefono"] = flow_response["telefono"]

            return {"next_handle": "default", "state_updates": state_updates}

        if message.message_subtype == "nfm_reply":
            return {"next_handle": "default", "state_updates": {"flow_response_raw": message.content}}

        return {"next_handle": "default", "state_updates": {"last_input": message.content}}


class WaitFlowResponseHandler(NodeHandler):
    """Wait specifically for a Flow response (nfm_reply)."""
    def execute(self, db: Session, config: dict, execution: FlowExecution, state: dict) -> dict[str, Any]:
        return {"wait": True, "timeout_minutes": config.get("timeout_minutes", 120)}

    def on_message(self, config: dict, message: Message, state: dict) -> dict[str, Any] | None:
        metadata = {}
        if message.metadata_json:
            try:
                metadata = json.loads(message.metadata_json)
            except (json.JSONDecodeError, TypeError):
                pass

        flow_response = metadata.get("flow_response", {})
        if flow_response:
            state_updates = {}
            for key, val in flow_response.items():
                state_updates[f"flow_{key}"] = val
            state_updates["flow_response"] = flow_response
            return {"next_handle": "default", "state_updates": state_updates}

        if message.message_subtype == "nfm_reply":
            return {"next_handle": "default", "state_updates": {"flow_response_raw": message.content}}

        ignore_other = config.get("ignore_non_flow", True)
        if ignore_other:
            return None

        return {"next_handle": "default", "state_updates": {"last_input": message.content}}


class ScheduleAppointmentHandler(NodeHandler):
    """Show available time slots via interactive list and book on reply."""

    def execute(self, db: Session, config: dict, execution: FlowExecution, state: dict) -> dict[str, Any]:
        from datetime import date, timedelta
        from ...models import Conversation
        from ..conversations import adapter_for, get_recipient_id
        from ..scheduling import get_available_slots_multi_day

        appointment_type = config.get("appointment_type", "call")
        duration = int(config.get("duration_minutes", 30))
        days_ahead = int(config.get("days_ahead", 7))
        body_text = config.get("body_text", "Elige un horario para tu cita")
        button_text = config.get("button_text", "Ver horarios")
        no_slots_text = config.get("no_slots_text", "No hay horarios disponibles, te contactaremos pronto")

        for key, val in state.items():
            body_text = body_text.replace(f"{{{{{key}}}}}", str(val))

        conversation = db.get(Conversation, execution.conversation_id)
        if not conversation:
            return {"end": True, "log_detail": "Conversation not found"}

        target_user_id = config.get("user_id") or (conversation.assigned_user_id if conversation else None)
        if not target_user_id:
            return {"next_handle": "no_slots", "log_detail": "No agent assigned"}

        adapter = adapter_for(conversation.channel)
        recipient = get_recipient_id(db, conversation.contact_id, conversation.channel.type)
        if not recipient:
            return {"end": True, "log_detail": "No recipient"}

        start_date = date.today() + timedelta(days=1)
        slots = get_available_slots_multi_day(db, execution.tenant_id, target_user_id, start_date, days_ahead, duration)

        if not slots:
            try:
                adapter.send_text(recipient, no_slots_text)
            except Exception:
                pass
            return {"next_handle": "no_slots", "state_updates": {"schedule_no_slots": True}, "log_detail": "No slots available"}

        day_names = {"Monday": "Lunes", "Tuesday": "Martes", "Wednesday": "Miércoles", "Thursday": "Jueves", "Friday": "Viernes", "Saturday": "Sábado", "Sunday": "Domingo"}
        sections: list[dict] = []
        by_day: dict[str, list] = {}
        for s in slots:
            from datetime import datetime as _dt
            start = _dt.fromisoformat(s["start"])
            day_key = start.strftime("%Y-%m-%d")
            by_day.setdefault(day_key, []).append(s)

        for day_key in sorted(by_day.keys())[:10]:
            day_slots = by_day[day_key][:10]
            from datetime import datetime as _dt
            d = _dt.strptime(day_key, "%Y-%m-%d")
            day_label = day_names.get(d.strftime("%A"), d.strftime("%A")) + f" {d.day}/{d.month}"
            rows = []
            for s in day_slots:
                start = _dt.fromisoformat(s["start"])
                end = _dt.fromisoformat(s["end"])
                slot_id = f"slot_{target_user_id}_{s['start']}_{s['end']}"
                rows.append({"id": slot_id, "title": f"{start.strftime('%H:%M')} - {end.strftime('%H:%M')}"})
            sections.append({"title": day_label, "rows": rows})

        try:
            ext_id = adapter.send_interactive_list(recipient, body_text, button_text, sections)
            db.add(Message(
                tenant_id=execution.tenant_id,
                conversation_id=execution.conversation_id,
                direction="outbound",
                message_type="interactive",
                message_subtype="list",
                content=body_text,
                metadata_json=json.dumps({"sections": sections}),
                status="sent",
                external_id=ext_id,
                is_ai=False,
                sender_label="Automatización",
            ))
            db.flush()
        except Exception as e:
            logger.exception("Failed to send schedule list")
            return {"end": True, "log_detail": f"Send failed: {e}"}

        return {
            "wait": True,
            "timeout_minutes": config.get("timeout_minutes", 60),
            "state_updates": {"schedule_user_id": target_user_id, "schedule_type": appointment_type, "schedule_duration": duration},
        }

    def on_message(self, config: dict, message: Message, state: dict) -> dict[str, Any] | None:
        text = (message.content or "").strip()
        if not text.startswith("slot_"):
            return {"next_handle": "default", "state_updates": {"last_input": text}}

        parts = text.split("_", 3)
        if len(parts) < 4:
            return {"next_handle": "default"}

        _, user_id, start_iso, end_iso = parts
        confirmation_text = config.get("confirmation_text", "Tu cita fue agendada para {{appointment_date}} a las {{appointment_time}}")

        from datetime import datetime as _dt
        try:
            start_dt = _dt.fromisoformat(start_iso)
            end_dt = _dt.fromisoformat(end_iso)
        except ValueError:
            return {"next_handle": "default"}

        appt_date = start_dt.strftime("%d/%m/%Y")
        appt_time = start_dt.strftime("%H:%M")
        confirmation_text = confirmation_text.replace("{{appointment_date}}", appt_date).replace("{{appointment_time}}", appt_time)

        return {
            "next_handle": "default",
            "state_updates": {
                "appointment_user_id": user_id,
                "appointment_start": start_iso,
                "appointment_end": end_iso,
                "appointment_date": appt_date,
                "appointment_time": appt_time,
                "appointment_confirmation": confirmation_text,
                "_create_appointment": True,
            },
        }


class UpdatePipelineHandler(NodeHandler):
    def execute(self, db: Session, config: dict, execution: FlowExecution, state: dict) -> dict[str, Any]:
        stage = config.get("stage", "")
        for key, val in state.items():
            stage = stage.replace(f"{{{{{key}}}}}", str(val))
        if stage and execution.contact_id:
            from ...models import Contact
            contact = db.get(Contact, execution.contact_id)
            if contact:
                contact.pipeline_stage = stage
                db.commit()
        return {"next_handle": "default", "log_detail": {"stage": stage}}


class EndHandler(NodeHandler):
    def execute(self, db: Session, config: dict, execution: FlowExecution, state: dict) -> dict[str, Any]:
        return {"end": True}


HANDLERS: dict[str, NodeHandler] = {
    "start": StartHandler(),
    "send_text": SendTextHandler(),
    "send_buttons": SendButtonsHandler(),
    "send_list": SendListHandler(),
    "send_flow": SendFlowHandler(),
    "wait_flow_response": WaitFlowResponseHandler(),
    "wait": WaitHandler(),
    "condition": ConditionHandler(),
    "delay": DelayHandler(),
    "handoff": HandoffHandler(),
    "schedule_appointment": ScheduleAppointmentHandler(),
    "update_pipeline": UpdatePipelineHandler(),
    "end": EndHandler(),
}
