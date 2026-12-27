import json
import logging
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..auth import get_current_user, get_user_by_token
from ..config import get_settings
from ..db import get_db
from ..models import Conversation, Message, User
from ..realtime import publish_threadsafe, stream
from ..schemas import (
    ConversationOut,
    ConversationPatch,
    MessageOut,
    SendMessageRequest,
)
from ..permissions import has_permission, get_level
from ..services.conversations import adapter_for, conversation_query, get_recipient_id, to_conversation_out

router = APIRouter(prefix="/api", tags=["conversations"])
logger = logging.getLogger(__name__)


def _get_conversation(db: Session, user: User, conversation_id: str) -> Conversation:
    conversation = db.scalar(select(Conversation).where(Conversation.id == conversation_id, Conversation.tenant_id == user.tenant_id))
    if not conversation:
        raise HTTPException(404, "Conversación no encontrada")
    if get_level(user) == "agent" and conversation.assigned_user_id != user.id:
        raise HTTPException(403, "No tienes acceso a esta conversación")
    return conversation


@router.get("/conversations/media/{message_id}")
def get_media(message_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    msg = db.scalar(select(Message).where(Message.id == message_id, Message.tenant_id == user.tenant_id))
    if not msg:
        raise HTTPException(404, "Mensaje no encontrado")
    meta = json.loads(msg.metadata_json) if msg.metadata_json else {}
    media_id = meta.get("media_id")

    if not media_id:
        raise HTTPException(404, "Sin media asociado")

    adapter = adapter_for(db.scalar(select(Conversation).where(Conversation.id == msg.conversation_id)).channel)
    try:
        data, content_type = adapter.download_media(media_id)
    except Exception:
        logger.exception("download_media failed media_id=%s", media_id)
        raise HTTPException(502, "No se pudo descargar el medio")
    return Response(content=data, media_type=content_type)


@router.get("/conversations", response_model=list[ConversationOut])
def list_conversations(status: str = Query("all"), channel: str = Query("all"), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(conversation_query(db, user, status, channel)).all()
    return [to_conversation_out(db, c) for c in rows]


@router.patch("/conversations/{conversation_id}", response_model=ConversationOut)
def patch_conversation(conversation_id: str, data: ConversationPatch, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conversation = _get_conversation(db, user, conversation_id)
    changes = data.model_dump(exclude_unset=True)
    if "assigned_user_id" in changes and not has_permission(user, "conversations", "edit"):
        raise HTTPException(403, "No tienes permiso para reasignar conversaciones")
    # Brecha 3: validar que el usuario asignado pertenezca al tenant
    if "assigned_user_id" in changes and changes["assigned_user_id"]:
        target = db.scalar(select(User).where(User.id == changes["assigned_user_id"], User.tenant_id == user.tenant_id))
        if not target:
            raise HTTPException(404, "Usuario no encontrado")
    for field, value in changes.items():
        setattr(conversation, field, value)
    db.commit()
    db.refresh(conversation)
    if "assigned_user_id" in changes:
        publish_threadsafe(user.tenant_id, {"type": "conversation.assigned", "conversation_id": conversation.id, "assigned_user_id": conversation.assigned_user_id})
    if "status" in changes:
        publish_threadsafe(user.tenant_id, {"type": "conversation.updated", "conversation_id": conversation.id, "status": conversation.status})
    return to_conversation_out(db, conversation)


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageOut])
def list_messages(conversation_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conversation = _get_conversation(db, user, conversation_id)
    rows = db.scalars(select(Message).where(Message.conversation_id == conversation.id, Message.tenant_id == user.tenant_id).order_by(Message.created_at)).all()
    conversation.unread_count = 0
    conversation.needs_attention = False
    db.commit()
    previews: dict[str, str] = {}
    reply_ids = {m.reply_to_id for m in rows if m.reply_to_id}
    if reply_ids:
        for m in rows:
            if m.id in reply_ids:
                previews[m.id] = m.content[:120]
    result = []
    for m in rows:
        out = MessageOut.model_validate(m)
        if m.reply_to_id and m.reply_to_id in previews:
            out.reply_to_preview = previews[m.reply_to_id]
        result.append(out)
    return result


@router.post("/conversations/{conversation_id}/messages", response_model=MessageOut)
def send_message(conversation_id: str, data: SendMessageRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conversation = _get_conversation(db, user, conversation_id)
    adapter = adapter_for(conversation.channel)
    if not adapter.within_response_window(conversation.last_customer_message_at):
        raise HTTPException(422, "La ventana de respuesta de 24 horas está cerrada")
    sender_label = user.email.split("@")[0]
    # Brecha 4: validar reply_to_id antes de crear el mensaje
    reply_to_id = data.reply_to_id
    if reply_to_id:
        replied_msg = db.scalar(select(Message).where(Message.id == reply_to_id, Message.tenant_id == user.tenant_id))
        if not replied_msg:
            raise HTTPException(404, "Mensaje de respuesta no encontrado")
    message = Message(tenant_id=user.tenant_id, conversation_id=conversation_id, direction="outbound", content=data.content, status="queued", reply_to_id=reply_to_id, sender_label=sender_label)
    conversation.ai_active = False
    conversation.last_message_preview = data.content
    db.add(message)
    db.commit()
    db.refresh(message)
    context_message_id: str | None = None
    if reply_to_id:
        replied = db.scalar(select(Message).where(Message.id == reply_to_id, Message.tenant_id == user.tenant_id))
        if replied and replied.external_id:
            context_message_id = replied.external_id
    try:
        if not adapter.access_token and get_settings().environment == "development":
            message.status = "sent"
        else:
            recipient_id = get_recipient_id(db, conversation.contact.id, conversation.channel.type) or conversation.contact.external_id
            external_id = adapter.send_text(recipient_id, data.content, context_message_id=context_message_id)
            message.external_id = external_id
            message.status = "sent"
    except Exception:
        # Logs the delivery failure reason (HTTP status/response from Meta) for
        # diagnosis — never the message content, per docs/decisiones.md.
        logger.exception("send_text failed for channel=%s conversation=%s", conversation.channel.type, conversation_id)
        message.status = "failed"
        db.commit()
        raise HTTPException(502, "No se pudo enviar el mensaje al canal")
    db.commit()
    db.refresh(message)
    publish_threadsafe(user.tenant_id, {"type": "message.sent", "conversation_id": conversation_id, "message_id": message.id})
    return message


@router.get("/events")
async def events(token: str = Query(""), db: Session = Depends(get_db)):
    user = get_user_by_token(token, db)

    async def generator():
        async for event in stream(user.tenant_id):
            yield f"data: {json.dumps(event)}\n\n"

    return StreamingResponse(generator(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
