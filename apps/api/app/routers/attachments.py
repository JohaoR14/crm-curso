"""Envío de adjuntos (imagen o documento) desde el chat del panel.

- WhatsApp: el archivo se sube a Meta (POST /{phone_number_id}/media) y se
  envía por su ID, así funciona aunque el servidor no tenga URL pública.
- Messenger / Instagram: Meta descarga el archivo desde la URL pública del
  servidor (PUBLIC_API_URL + /uploads/outbound/...).

El archivo queda en uploads/outbound/ y el chat lo muestra con
GET /api/conversations/media/{message_id} (media_id "local:outbound/<archivo>").
"""
import json
import logging
import mimetypes
import secrets
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from .. import channel_adapters as _ca
from ..auth import get_current_user
from ..config import get_settings
from ..db import get_db
from ..models import Message, User
from ..realtime import publish_threadsafe
from ..schemas import MessageOut
from ..services.conversations import adapter_for, get_recipient_id

router = APIRouter(prefix="/api", tags=["attachments"])
logger = logging.getLogger(__name__)

UPLOAD_DIR: Path = getattr(_ca, "UPLOAD_DIR", Path(__file__).resolve().parent.parent.parent / "uploads")
LOCAL_MEDIA_PREFIX: str = getattr(_ca, "LOCAL_MEDIA_PREFIX", "local:")
OUTBOUND_SUBDIR = "outbound"

# Límites de WhatsApp Cloud API: imágenes JPEG/PNG hasta 5 MB; documentos hasta 100 MB.
# Se usa un tope común de 16 MB para no cargar el servidor.
IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png"}
IMAGE_MAX = 5 * 1024 * 1024
DOC_MAX = 16 * 1024 * 1024
DOC_TYPES = {
    "application/pdf": ".pdf",
    "text/plain": ".txt",
    "application/msword": ".doc",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.ms-excel": ".xls",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.ms-powerpoint": ".ppt",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
}


def _classify(upload: UploadFile) -> tuple[str, str, str]:
    """Devuelve (tipo "image"|"document", content_type, extensión)."""
    ctype = (upload.content_type or "").split(";")[0].strip().lower()
    if not ctype or ctype == "application/octet-stream":
        ctype = (mimetypes.guess_type(upload.filename or "")[0] or "").lower()
    if ctype in IMAGE_TYPES:
        return "image", ctype, IMAGE_TYPES[ctype]
    if ctype in DOC_TYPES:
        return "document", ctype, DOC_TYPES[ctype]
    raise HTTPException(422, "Formato no permitido. Envía una imagen JPG/PNG o un documento PDF, Word, Excel, PowerPoint o TXT.")


def _upload_to_whatsapp(adapter, data: bytes, ctype: str, filename: str) -> str:
    host = adapter.graph_host or adapter.settings.meta_graph_url
    url = f"{host}/{adapter.settings.meta_graph_version}/{adapter.account_id}/media"
    resp = httpx.post(
        url,
        headers={"Authorization": f"Bearer {adapter.access_token}"},
        data={"messaging_product": "whatsapp", "type": ctype},
        files={"file": (filename, data, ctype)},
        timeout=60,
    )
    if resp.status_code >= 400:
        try:
            meta_msg = resp.json().get("error", {}).get("message", "")
        except ValueError:
            meta_msg = resp.text[:200]
        raise RuntimeError(f"Meta no aceptó el archivo: {meta_msg}")
    return str(resp.json()["id"])


@router.post("/conversations/{conversation_id}/attachments", response_model=MessageOut)
def send_attachment(
    conversation_id: str,
    file: UploadFile = File(...),
    caption: str = Form(""),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from .conversations import _get_conversation

    conversation = _get_conversation(db, user, conversation_id)
    adapter = adapter_for(conversation.channel)
    if not adapter.within_response_window(conversation.last_customer_message_at):
        raise HTTPException(422, "La ventana de respuesta de 24 horas está cerrada")

    kind, ctype, ext = _classify(file)
    channel_type = conversation.channel.type
    if kind == "document" and channel_type == "instagram":
        raise HTTPException(422, "Instagram solo permite enviar imágenes desde el CRM")

    data = file.file.read(DOC_MAX + 1)
    limit = IMAGE_MAX if kind == "image" else DOC_MAX
    if len(data) > limit:
        raise HTTPException(413, f"El archivo supera el máximo de {limit // (1024 * 1024)} MB")
    if not data:
        raise HTTPException(422, "El archivo está vacío")

    original_name = Path(file.filename or f"archivo{ext}").name[:120]
    folder = UPLOAD_DIR / OUTBOUND_SUBDIR
    folder.mkdir(parents=True, exist_ok=True)
    stored_name = f"{secrets.token_urlsafe(24)}{ext}"
    (folder / stored_name).write_bytes(data)
    (folder / f"{stored_name}.type").write_text(ctype)
    public_url = f"{get_settings().public_base_url}/uploads/{OUTBOUND_SUBDIR}/{stored_name}"

    caption = (caption or "").strip()[:1024]
    label = "[Imagen]" if kind == "image" else original_name
    message = Message(
        tenant_id=user.tenant_id,
        conversation_id=conversation.id,
        direction="outbound",
        message_type=kind,
        message_subtype=kind,
        content=caption or label,
        metadata_json=json.dumps({
            "media_id": f"{LOCAL_MEDIA_PREFIX}{OUTBOUND_SUBDIR}/{stored_name}",
            "mime_type": ctype,
            "filename": original_name,
        }),
        status="queued",
        sender_label=user.email.split("@")[0],
        is_ai=False,
    )
    conversation.ai_active = False
    conversation.last_message_preview = caption or label
    db.add(message)
    db.commit()
    db.refresh(message)

    try:
        if not adapter.access_token and get_settings().environment == "development":
            message.status = "sent"
        else:
            recipient = get_recipient_id(db, conversation.contact_id, channel_type) or conversation.contact.external_id
            if channel_type == "whatsapp":
                media_id = _upload_to_whatsapp(adapter, data, ctype, original_name)
                content: dict = {"id": media_id}
                if caption:
                    content["caption"] = caption
                if kind == "document":
                    content["filename"] = original_name
                message.external_id = adapter._post(adapter._wa_body(recipient, kind, content))
            else:
                attachment_type = "image" if kind == "image" else "file"
                message.external_id = adapter._post({
                    "recipient": {"id": recipient},
                    "message": {"attachment": {"type": attachment_type, "payload": {"url": public_url, "is_reusable": True}}},
                })
                if caption:
                    adapter.send_text(recipient, caption)
            message.status = "sent"
    except Exception as exc:
        logger.exception("send_attachment failed channel=%s conversation=%s", channel_type, conversation_id)
        message.status = "failed"
        db.commit()
        raise HTTPException(502, f"No se pudo enviar el archivo: {str(exc)[:200]}")
    db.commit()
    db.refresh(message)
    publish_threadsafe(user.tenant_id, {"type": "message.sent", "conversation_id": conversation.id, "message_id": message.id})
    return message
