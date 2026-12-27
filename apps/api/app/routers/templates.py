import json
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from ..auth import get_current_user
from ..db import get_db
from ..models import Channel, MessageTemplate, User
from ..permissions import require_permission
from ..services.templates import list_templates, sync_templates_from_meta
from ..services.template_send import send_template_message, template_body_text, template_fields
from ..schemas import MessageOut
from ..realtime import publish_threadsafe
from pydantic import BaseModel

router = APIRouter(prefix="/api/templates", tags=["templates"])


class TemplateOut(BaseModel):
    id: str
    channel_id: str
    name: str
    language: str
    category: str
    status: str
    components: list
    meta_template_id: str | None
    body_text: str = ""
    fields: list[dict] = []


class TemplateSendRequest(BaseModel):
    conversation_id: str
    template_id: str
    values: dict[str, str] = {}


class TemplateSyncResponse(BaseModel):
    synced: int


def _template_to_out(t: MessageTemplate) -> TemplateOut:
    try:
        components = json.loads(t.components_json) if t.components_json else []
    except (json.JSONDecodeError, TypeError):
        components = []
    return TemplateOut(
        id=t.id,
        channel_id=t.channel_id,
        name=t.name,
        language=t.language,
        category=t.category,
        status=t.status,
        components=components,
        meta_template_id=t.meta_template_id,
        body_text=template_body_text(t),
        fields=template_fields(t),
    )


@router.get("", response_model=list[TemplateOut])
def get_templates(
    channel_id: str | None = None,
    approved_only: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_permission(user, "conversations", "view")
    rows = list_templates(db, user.tenant_id, channel_id)
    if approved_only:
        rows = [t for t in rows if str(t.status).upper() == "APPROVED"]
    return [_template_to_out(t) for t in rows]


@router.post("/send", response_model=MessageOut)
def send_template(
    data: TemplateSendRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Envía una plantilla aprobada en una conversación de WhatsApp. Sirve
    sobre todo cuando la ventana de 24 h está cerrada."""
    from .conversations import _get_conversation
    conversation = _get_conversation(db, user, data.conversation_id)
    template = db.get(MessageTemplate, data.template_id)
    if not template or template.tenant_id != user.tenant_id:
        raise HTTPException(404, "Plantilla no encontrada")
    message = send_template_message(
        db, conversation, template, data.values,
        sender_label=user.email.split("@")[0], tenant_id=user.tenant_id,
    )
    conversation.ai_active = False
    db.commit()
    publish_threadsafe(user.tenant_id, {"type": "message.sent", "conversation_id": conversation.id, "message_id": message.id})
    return message


@router.post("/sync/{channel_id}", response_model=TemplateSyncResponse)
def sync_templates(
    channel_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_permission(user, "settings", "edit")
    channel = db.get(Channel, channel_id)
    if not channel or channel.tenant_id != user.tenant_id:
        raise HTTPException(404, "Canal no encontrado")
    if channel.type != "whatsapp":
        raise HTTPException(400, "Solo WhatsApp soporta templates")
    try:
        count = sync_templates_from_meta(db, channel)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(502, f"No se pudo sincronizar con Meta: {str(exc)[:200]}")
    return TemplateSyncResponse(synced=count)
