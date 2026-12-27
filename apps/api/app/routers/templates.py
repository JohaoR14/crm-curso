import json
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from ..auth import get_current_user
from ..db import get_db
from ..models import Channel, MessageTemplate, User
from ..permissions import require_permission
from ..services.templates import list_templates, sync_templates_from_meta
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
    )


@router.get("", response_model=list[TemplateOut])
def get_templates(
    channel_id: str | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_permission(user, "conversations", "view")
    return [_template_to_out(t) for t in list_templates(db, user.tenant_id, channel_id)]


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
    count = sync_templates_from_meta(db, channel)
    return TemplateSyncResponse(synced=count)
