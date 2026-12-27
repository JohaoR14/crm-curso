import json
import logging
import re

import openai
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..models import AiSettings, Channel, Contact, ContactTag, Conversation, Message, Tag
from ..realtime import publish_threadsafe
from .api_keys import get_api_key
from .conversations import adapter_for, get_recipient_id

logger = logging.getLogger(__name__)

PRICE_KW = {"precio", "cuanto", "cuánto", "cuesta", "cotiz", "vale", "costo"}
NEGOTIATION_KW = {
    "docena", "ciento", "millar", "envío", "envio", "pago", "yape",
    "transferencia", "dirección", "direccion", "recoger", "recojo",
    "cantidad", "pedido", "comprar", "orden",
}
ESCALATE_TOKEN = "[ESCALATE]"
ORDER_READY_TOKEN = "[ORDER_READY]"

FRUSTRATION_KW = {
    "molesto", "enojado", "queja", "reclamo", "pésimo", "pesimo", "malo",
    "horrible", "no sirve", "estafa", "mentira", "fraude", "denuncia",
    "indecopi", "demora", "demoran", "tardaron", "nunca", "jamás", "jamas",
}

DEFAULT_ESCALATION_MSG = "Entendido, te comunico con un asesor ahora. Un momento por favor. 🙋"

# ---------------------------------------------------------------------------
# #6 — Intent detection
# ---------------------------------------------------------------------------

INTENT_PATTERNS = {
    "precio": {"precio", "cuanto", "cuánto", "cuesta", "vale", "costo", "cotiz", "descuento", "oferta", "rebaja"},
    "info": {"información", "informacion", "detalle", "característica", "caracteristica", "material", "medida", "tamaño", "color", "modelo"},
    "compra": {"comprar", "quiero", "pedir", "pedido", "orden", "envío", "envio", "pago", "yape", "transferencia"},
    "visita": {"visita", "ver", "conocer", "ir", "dirección", "direccion", "ubicación", "ubicacion", "donde", "dónde"},
    "agenda": {"agendar", "cita", "llamada", "llamar", "horario", "disponible", "agenda", "reagendar", "cancelar"},
    "queja": {"queja", "reclamo", "problema", "molesto", "enojado", "denuncia", "mal servicio"},
    "saludo": {"hola", "buenos", "buenas", "buen", "hi", "hey", "saludos"},
}


def detect_intent(text: str) -> str:
    words = set(re.sub(r"[^\w\sáéíóúñü]", "", text.lower()).split())
    scores: dict[str, int] = {}
    for intent, keywords in INTENT_PATTERNS.items():
        score = len(words & keywords)
        if score > 0:
            scores[intent] = score
    if not scores:
        return "general"
    return max(scores, key=scores.get)


# ---------------------------------------------------------------------------
# #5 — Stage-aware prompt sections
# ---------------------------------------------------------------------------

STAGE_INSTRUCTIONS = {
    "nuevo": (
        "ETAPA DEL CLIENTE — NUEVO:\n"
        "Este es un cliente nuevo. Sé cálido, preséntate brevemente y pregunta en qué puedes ayudarle. "
        "No seas agresivo con la venta. Enfócate en entender qué busca."
    ),
    "contactado": (
        "ETAPA DEL CLIENTE — CONTACTADO:\n"
        "Ya tuviste contacto previo. Sé directo y útil. "
        "Responde sus preguntas con detalle y ofrece opciones relevantes."
    ),
    "cotizando": (
        "ETAPA DEL CLIENTE — COTIZANDO:\n"
        "El cliente está comparando opciones y precios. Destaca las ventajas competitivas, "
        "menciona descuentos por volumen si aplica, y facilita la decisión. "
        "Pregunta si necesita una cotización formal."
    ),
    "negociando": (
        "ETAPA DEL CLIENTE — NEGOCIANDO:\n"
        "El cliente está listo para cerrar. Sé concreto: confirma productos, cantidades, "
        "precio final, forma de pago y entrega. No introduzcas temas nuevos. Cierra la venta."
    ),
}

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _get_ai_settings(db: Session, tenant_id: str) -> AiSettings | None:
    return db.get(AiSettings, tenant_id)


def _default_system_prompt() -> str:
    from ..routers.settings import DEFAULT_SYSTEM_PROMPT
    return DEFAULT_SYSTEM_PROMPT


# ---------------------------------------------------------------------------
# #3 — Summarized history: older messages get compressed
# ---------------------------------------------------------------------------

def build_messages(db: Session, conversation_id: str, max_messages: int) -> list[dict]:
    rows = db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.desc())
        .limit(max_messages)
    ).all()

    all_msgs = list(reversed(rows))
    if not all_msgs:
        return []

    # Keep last 8 messages in full, summarize older ones
    recent_count = 8
    if len(all_msgs) <= recent_count:
        return [
            {"role": "user" if m.direction == "inbound" else "assistant", "content": m.content}
            for m in all_msgs
        ]

    older = all_msgs[:-recent_count]
    recent = all_msgs[-recent_count:]

    # Build a compact summary of older messages
    summary_parts: list[str] = []
    for msg in older:
        speaker = "Cliente" if msg.direction == "inbound" else "Asesor"
        # Truncate to first 80 chars
        text = msg.content[:80].replace("\n", " ")
        if len(msg.content) > 80:
            text += "..."
        summary_parts.append(f"- {speaker}: {text}")

    summary = "RESUMEN DE CONVERSACIÓN ANTERIOR:\n" + "\n".join(summary_parts)

    messages: list[dict] = [{"role": "user", "content": summary}]
    for msg in recent:
        role = "user" if msg.direction == "inbound" else "assistant"
        messages.append({"role": role, "content": msg.content})
    return messages


# ---------------------------------------------------------------------------
# Build system prompt (#5 stage-aware, #6 intent-aware)
# ---------------------------------------------------------------------------

def build_system_prompt(
    db: Session, tenant_id: str, conversation: Conversation,
    contact: Contact, messages: list[dict] | None = None,
) -> str:
    # La información del negocio (qué vende, precios, horarios, políticas) la escribe
    # el dueño en Ajustes > Vendedor IA (system_prompt).
    ai_cfg = _get_ai_settings(db, tenant_id)
    base_prompt = (ai_cfg.system_prompt if ai_cfg and ai_cfg.system_prompt else _default_system_prompt())

    # #5 — Stage-aware instructions
    stage_section = STAGE_INSTRUCTIONS.get(contact.pipeline_stage, "")

    # #6 — Intent hint from last customer message
    intent_section = ""
    if messages:
        last_customer = ""
        for m in reversed(messages):
            if m["role"] == "user":
                last_customer = m["content"]
                break
        if last_customer:
            intent = detect_intent(last_customer)
            intent_hints = {
                "precio": "El cliente pregunta por precios. Sé directo con los números.",
                "info": "El cliente busca información detallada. Da datos específicos.",
                "compra": "El cliente quiere comprar. Facilita el cierre: confirma productos, cantidades y pago.",
                "visita": "El cliente quiere visitar o ver el producto. Da ubicación y coordina.",
                "agenda": "El cliente quiere agendar. Usa las herramientas de agendamiento si las tienes disponibles.",
                "queja": "El cliente tiene una queja. Escucha, discúlpate y ofrece solución. Si no puedes resolver, escala.",
                "saludo": "El cliente saluda. Responde amablemente y pregunta en qué puedes ayudar.",
            }
            hint = intent_hints.get(intent)
            if hint:
                intent_section = f"\nINTENCIÓN DETECTADA: {hint}"

    from .ai_scheduling import SCHEDULING_PROMPT_SECTION
    scheduling_section = SCHEDULING_PROMPT_SECTION

    date_section = _current_date_section(db, tenant_id)

    ad_section = ""
    referral = _conversation_referral(db, conversation.id)
    if referral:
        from .ctwa import build_referral_context
        ctx = build_referral_context(referral)
        if ctx:
            ad_section = "\n\nORIGEN DEL CLIENTE:\n" + ctx

    return f"""{base_prompt}

{date_section}

{stage_section}
{intent_section}

INFORMACIÓN DEL CONTACTO:
- Nombre: {contact.name}
- Etapa actual: {contact.pipeline_stage}
{ad_section}
{scheduling_section}"""


def _current_date_section(db: Session, tenant_id: str) -> str:
    """Fecha y hora actuales en la zona del negocio, para que la IA no se equivoque de día ni de año."""
    from datetime import datetime, timedelta
    from .timezones import format_fecha_es, get_tenant_tz

    tz = get_tenant_tz(db, tenant_id)
    now = datetime.now(tz)
    manana = format_fecha_es((now + timedelta(days=1)).date(), with_time=False)
    return (
        "FECHA Y HORA ACTUAL:\n"
        f"- Hoy es {format_fecha_es(now)} (hora del negocio, zona horaria {tz.key}).\n"
        f"- Mañana es {manana}.\n"
        "- Usa esta fecha para entender 'hoy', 'mañana', 'el lunes', etc. y para el año de cualquier cita."
    )


def _scheduling_prompt() -> str:
    from .ai_scheduling import SCHEDULING_PROMPT_SECTION
    return SCHEDULING_PROMPT_SECTION


def _scheduling_enabled(db: Session, tenant_id: str) -> bool:
    """La IA agenda si hay al menos un usuario activo. Si nadie guardó un horario propio,
    se usa el horario por defecto que muestra el panel (lun-vie 9-18, sáb 9-14)."""
    from ..models import User
    return db.scalar(
        select(User.id).where(User.tenant_id == tenant_id, User.is_active.is_(True)).limit(1)
    ) is not None


def _conversation_referral(db: Session, conversation_id: str) -> dict | None:
    """Referral del anuncio (Click-to-WhatsApp) guardado en el primer mensaje que lo trajo."""
    import json as _json
    rows = db.scalars(
        select(Message.metadata_json).where(
            Message.conversation_id == conversation_id,
            Message.direction == "inbound",
            Message.metadata_json.isnot(None),
        ).order_by(Message.created_at).limit(20)
    ).all()
    for raw in rows:
        try:
            meta = _json.loads(raw)
        except (ValueError, TypeError):
            continue
        if isinstance(meta, dict) and isinstance(meta.get("referral"), dict):
            return meta["referral"]
    return None


# ---------------------------------------------------------------------------
# LLM call
# ---------------------------------------------------------------------------

def _normalize_messages(messages: list[dict]) -> list[dict]:
    """Ordena el historial para el modelo: empieza y termina en el usuario, une turnos
    seguidos del mismo rol y rellena mensajes vacíos (p. ej. una imagen sin texto)."""
    out: list[dict] = []
    for m in messages:
        text = (m.get("content") or "").strip() or "[mensaje sin texto]"
        if out and out[-1]["role"] == m["role"]:
            out[-1]["content"] += "\n" + text
        else:
            out.append({"role": m["role"], "content": text})
    while out and out[0]["role"] != "user":
        out.pop(0)
    while out and out[-1]["role"] != "user":
        out.pop()
    return out


def _openai_tools(tools: list[dict]) -> list[dict]:
    """Las herramientas se definen con `input_schema`; la API de DeepSeek (formato
    OpenAI) las pide como funciones con `parameters`."""
    return [
        {"type": "function", "function": {
            "name": t["name"],
            "description": t.get("description", ""),
            "parameters": t.get("input_schema") or {"type": "object", "properties": {}},
        }}
        for t in tools
    ]


def call_llm(
    system_prompt: str,
    messages: list[dict],
    *,
    api_key: str,
    tools: list[dict] | None = None,
    tool_executor=None,
    max_tool_rounds: int = 3,
) -> str | None:
    """Llama a DeepSeek (Chat Completions, formato OpenAI). Si hay *tools*, corre el ciclo
    de llamadas a herramientas (máx. `max_tool_rounds` rondas + la respuesta final).

    Devuelve el texto final o None si falló (sin clave, error de la API)."""
    settings = get_settings()
    convo = _normalize_messages(messages)
    if not convo:
        return None
    client = openai.OpenAI(api_key=api_key, base_url=settings.deepseek_base_url, timeout=60)
    kwargs: dict = dict(
        model=settings.deepseek_model,
        max_tokens=2048,
        # Chat de ventas: respuestas cortas y rápidas, sin modo de razonamiento.
        extra_body={"thinking": {"type": "disabled"}},
    )
    if tools:
        kwargs["tools"] = _openai_tools(tools)
    convo = [{"role": "system", "content": system_prompt}, *convo]
    try:
        msg = None
        for _ in range(max_tool_rounds + 1):
            response = client.chat.completions.create(messages=convo, **kwargs)
            msg = response.choices[0].message
            if msg.tool_calls and tools and tool_executor:
                convo.append({
                    "role": "assistant",
                    "content": msg.content or "",
                    "tool_calls": [tc.model_dump() for tc in msg.tool_calls],
                })
                for tc in msg.tool_calls:
                    try:
                        args = json.loads(tc.function.arguments or "{}")
                    except json.JSONDecodeError:
                        args = {}
                    convo.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": str(tool_executor(tc.function.name, args if isinstance(args, dict) else {})),
                    })
                continue
            break
        if msg is None:
            return None
        if msg.tool_calls:
            # Se acabaron las rondas: no ejecutar más herramientas
            logger.warning("DeepSeek agotó las rondas de herramientas")
        text = (msg.content or "").strip()
        return text or None
    except openai.AuthenticationError:
        logger.error("Clave de DeepSeek inválida: revísala en Configuración > Vendedor IA")
        return None
    except openai.RateLimitError:
        logger.warning("DeepSeek: límite de uso alcanzado (rate limit)")
        return None
    except openai.APIStatusError as e:
        if e.status_code == 402:
            logger.error("DeepSeek: la cuenta no tiene saldo. Recarga en platform.deepseek.com")
        else:
            logger.error("DeepSeek API error %s: %s", e.status_code, e.message)
        return None
    except openai.APIConnectionError:
        logger.exception("No se pudo conectar con la API de DeepSeek")
        return None


# ---------------------------------------------------------------------------
# Qualification & escalation
# ---------------------------------------------------------------------------

def maybe_update_qualification(db: Session, conversation: Conversation, contact: Contact, customer_text: str) -> None:
    words = set(customer_text.lower().split())
    stage = contact.pipeline_stage
    # nuevo → contactado → cotizando → negociando (ganado/perdido los marca el asesor)
    if stage == "nuevo":
        contact.pipeline_stage = "contactado"
    elif stage == "contactado" and words & PRICE_KW:
        contact.pipeline_stage = "cotizando"
        conversation.segment = "warm"
    elif stage == "cotizando" and words & NEGOTIATION_KW:
        contact.pipeline_stage = "negociando"
        conversation.segment = "hot"


# ---------------------------------------------------------------------------
# Auto-tagging: assign tags based on conversation events
# ---------------------------------------------------------------------------

def _get_or_create_tag(db: Session, tenant_id: str, tag_name: str) -> Tag:
    """Find existing tag by name or create it."""
    tag = db.scalar(
        select(Tag).where(Tag.tenant_id == tenant_id, Tag.name == tag_name)
    )
    if not tag:
        tag = Tag(tenant_id=tenant_id, name=tag_name, is_system=True)
        db.add(tag)
        db.flush()
    return tag


def _ensure_contact_tag(db: Session, tenant_id: str, contact_id: str, tag_name: str) -> None:
    """Add a tag to a contact if not already assigned."""
    tag = _get_or_create_tag(db, tenant_id, tag_name)
    existing = db.scalar(
        select(ContactTag).where(
            ContactTag.contact_id == contact_id, ContactTag.tag_id == tag.id,
        )
    )
    if not existing:
        db.add(ContactTag(tenant_id=tenant_id, contact_id=contact_id, tag_id=tag.id))
        db.flush()


def auto_tag_contact(
    db: Session, conversation: Conversation, contact: Contact,
    customer_text: str, ai_text: str,
) -> None:
    """Automatically tag contacts based on conversation signals."""
    tenant_id = conversation.tenant_id
    text_lower = customer_text.lower()

    # "Venta" — when order is ready or customer confirms purchase
    if ORDER_READY_TOKEN in ai_text or conversation.is_sale:
        _ensure_contact_tag(db, tenant_id, contact.id, "Venta")

    # "No atendido" — when AI escalates (can't handle) and no agent picks up
    if conversation.needs_attention and not conversation.assigned_user_id:
        _ensure_contact_tag(db, tenant_id, contact.id, "No atendido")

    # "Interesado" — el cliente muestra intención de compra
    interest_kw = {"interesa", "quiero", "me gusta", "agendar", "visitar", "llamar", "comprar"}
    if any(kw in text_lower for kw in interest_kw):
        _ensure_contact_tag(db, tenant_id, contact.id, "Interesado")


# #2 — Smart escalation: check frustration, not just message count
def _should_escalate(
    db: Session, conversation_id: str, escalation_limit: int,
    messages: list[dict],
) -> bool:
    inbound_count = db.scalar(
        select(func.count(Message.id)).where(
            Message.conversation_id == conversation_id,
            Message.direction == "inbound",
        )
    ) or 0

    # Check for frustrated customer in recent messages
    recent_customer_texts = [
        m["content"].lower() for m in messages[-4:] if m["role"] == "user"
    ]
    frustration_score = sum(
        1 for text in recent_customer_texts
        if any(kw in text for kw in FRUSTRATION_KW)
    )

    # Escalate immediately if customer is clearly frustrated
    if frustration_score >= 2:
        return True

    # Check for repetition (customer asking the same thing multiple times)
    if len(recent_customer_texts) >= 3:
        unique_ratio = len(set(recent_customer_texts)) / len(recent_customer_texts)
        if unique_ratio < 0.5:
            return True

    # Flexible limit: if conversation is productive (varied topics), extend limit by 50%
    if inbound_count >= escalation_limit:
        # Check if last messages show engagement (questions, diverse topics)
        if frustration_score == 0 and len(set(recent_customer_texts)) == len(recent_customer_texts):
            # Productive conversation — extend limit
            return inbound_count >= int(escalation_limit * 1.5)
        return True

    return False


# ---------------------------------------------------------------------------
# Send helpers
# ---------------------------------------------------------------------------

def _save_and_send(
    db: Session, conversation: Conversation, text: str,
    channel: Channel, adapter, is_ai: bool = True,
) -> Message | None:
    recipient_id = get_recipient_id(db, conversation.contact_id, channel.type)
    if not recipient_id:
        logger.error("No recipient identity for contact=%s channel=%s", conversation.contact_id, channel.type)
        return None

    msg = Message(
        tenant_id=conversation.tenant_id,
        conversation_id=conversation.id,
        direction="outbound",
        content=text,
        status="queued",
        is_ai=is_ai,
        sender_label="Vendedor IA" if is_ai else None,
    )
    db.add(msg)
    db.flush()

    try:
        msg.external_id = adapter.send_text(recipient_id, text)
        msg.status = "sent"
    except Exception:
        logger.exception("Failed to send AI message for conversation=%s", conversation.id)
        msg.status = "failed"

    conversation.last_message_preview = text
    return msg


def handle_ai_response(
    db: Session, conversation: Conversation, contact: Contact,
    ai_text: str, channel: Channel, adapter, escalation_msg: str = DEFAULT_ESCALATION_MSG,
) -> Message | None:
    if ESCALATE_TOKEN in ai_text:
        conversation.ai_active = False
        conversation.needs_attention = True
        from .assignment import assign_conversation
        assign_conversation(db, conversation)
        if contact.pipeline_stage == "nuevo":
            contact.pipeline_stage = "contactado"
        return _save_and_send(db, conversation, escalation_msg, channel, adapter)

    if ORDER_READY_TOKEN in ai_text:
        clean_text = ai_text.replace(ORDER_READY_TOKEN, "").strip()
        conversation.is_sale = True
        conversation.needs_attention = True
        if clean_text:
            return _save_and_send(db, conversation, clean_text, channel, adapter)
        return None

    return _save_and_send(db, conversation, ai_text.strip(), channel, adapter)


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def process_ai_response(conversation_id: str) -> None:
    settings = get_settings()
    if not settings.ai_enabled:
        return

    db = next(get_db())
    conversation = None
    try:
        conversation = db.get(Conversation, conversation_id)
        if not conversation or not conversation.ai_active:
            return
        api_key = get_api_key(db, conversation.tenant_id, "deepseek")
        if not api_key:
            logger.info("Vendedor IA sin clave de DeepSeek (tenant=%s): no responde", conversation.tenant_id)
            return

        channel = db.get(Channel, conversation.channel_id)
        adapter = adapter_for(channel)
        if not adapter.within_response_window(conversation.last_customer_message_at):
            return

        # #4 — Send typing indicator before processing
        recipient_id = get_recipient_id(db, conversation.contact_id, channel.type)
        if recipient_id:
            # WhatsApp necesita el ID del último mensaje del cliente para mostrar "escribiendo"
            last_in = db.execute(
                select(Message.external_id)
                .where(Message.conversation_id == conversation.id, Message.direction == "inbound")
                .order_by(Message.created_at.desc())
                .limit(1)
            ).scalar_one_or_none()
            try:
                adapter.send_typing(recipient_id, message_id=last_in)
            except Exception:
                pass

        contact = db.get(Contact, conversation.contact_id)
        ai_cfg = _get_ai_settings(db, conversation.tenant_id)
        escalation_limit = ai_cfg.max_messages_before_escalation if ai_cfg else settings.ai_escalation_max_messages
        escalation_msg = (ai_cfg.escalation_message if ai_cfg and ai_cfg.escalation_message else DEFAULT_ESCALATION_MSG)

        # #3 — Build messages with summarized history
        messages = build_messages(db, conversation_id, settings.ai_max_context_messages)

        # #2 — Smart escalation
        if _should_escalate(db, conversation_id, escalation_limit, messages):
            conversation.ai_active = False
            conversation.needs_attention = True
            from .assignment import assign_conversation
            assign_conversation(db, conversation)
            msg = _save_and_send(db, conversation, escalation_msg, channel, adapter)
            db.commit()
            if msg:
                publish_threadsafe(conversation.tenant_id, {"type": "message.created", "conversation_id": conversation.id, "message_id": msg.id})
            if conversation.assigned_user_id:
                publish_threadsafe(conversation.tenant_id, {"type": "conversation.assigned", "conversation_id": conversation.id, "assigned_user_id": conversation.assigned_user_id})
            return

        # #5 + #6 — stage-aware + intent-aware prompt (info del negocio = system_prompt del panel)
        system_prompt = build_system_prompt(db, conversation.tenant_id, conversation, contact, messages)

        # Herramientas de agenda (ver disponibilidad, crear/reagendar/cancelar citas):
        # solo si el negocio ya configuró horarios de su equipo en la Agenda.
        tools = None
        tool_executor = None
        if _scheduling_enabled(db, conversation.tenant_id):
            from .ai_scheduling import SCHEDULING_TOOLS, execute_tool
            tools = SCHEDULING_TOOLS
            tool_executor = lambda name, args: execute_tool(
                name, args, db, conversation.tenant_id, contact, conversation,
            )
        else:
            system_prompt = system_prompt.replace(_scheduling_prompt(), "")

        ai_text = call_llm(system_prompt, messages, api_key=api_key, tools=tools, tool_executor=tool_executor)

        if not ai_text:
            conversation.needs_attention = True
            db.commit()
            return

        db.refresh(conversation)
        if not conversation.ai_active:
            return

        last_customer_msg = ""
        for m in reversed(messages):
            if m["role"] == "user":
                last_customer_msg = m["content"]
                break
        maybe_update_qualification(db, conversation, contact, last_customer_msg)

        msg = handle_ai_response(db, conversation, contact, ai_text, channel, adapter, escalation_msg)
        auto_tag_contact(db, conversation, contact, last_customer_msg, ai_text)
        db.commit()
        if msg:
            publish_threadsafe(conversation.tenant_id, {"type": "message.created", "conversation_id": conversation.id, "message_id": msg.id})
        if conversation.assigned_user_id:
            publish_threadsafe(conversation.tenant_id, {"type": "conversation.assigned", "conversation_id": conversation.id, "assigned_user_id": conversation.assigned_user_id})
    except Exception:
        logger.exception("AI responder failed for conversation=%s", conversation_id)
        try:
            if conversation:
                conversation.needs_attention = True
                db.commit()
        except Exception:
            pass
    finally:
        db.close()
