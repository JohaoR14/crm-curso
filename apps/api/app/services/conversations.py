from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..channel_adapters import InstagramAdapter, MessengerAdapter, MetaAdapter, WhatsAppAdapter
from ..db import get_db
from ..models import Channel, ContactIdentity, ContactTag, Conversation, Message, Tag, User, utcnow
from ..permissions import get_level
from ..realtime import publish_threadsafe
from ..schemas import ConversationOut, TagOut
from ..secrets import decrypt_credentials
from .crm import resolve_contact

ADAPTER_CLASSES = {"whatsapp": WhatsAppAdapter, "instagram": InstagramAdapter, "messenger": MessengerAdapter}


def get_recipient_id(db: Session, contact_id: str, channel_type: str) -> str | None:
    identity = db.scalar(
        select(ContactIdentity).where(
            ContactIdentity.contact_id == contact_id,
            ContactIdentity.channel_type == channel_type,
        )
    )
    return identity.external_id if identity else None


def adapter_for(channel: Channel) -> MetaAdapter:
    import logging as _log
    credentials = decrypt_credentials(channel.credentials_encrypted)
    account_key = "phone_number_id" if channel.type == "whatsapp" else "page_id"
    if channel.type not in ADAPTER_CLASSES:
        raise HTTPException(400, "Canal no soportado")
    if not credentials.get("access_token"):
        _log.getLogger(__name__).warning(
            "Canal %s (%s) sin access_token — los mensajes salientes fallarán",
            channel.id, channel.display_name,
        )
    return ADAPTER_CLASSES[channel.type](credentials.get("access_token", ""), credentials.get(account_key, ""), credentials.get("app_secret") or None)


def conversation_query(db: Session, user: User, status: str | None, channel: str | None):
    query = select(Conversation).where(Conversation.tenant_id == user.tenant_id)
    if get_level(user) == "agent":
        query = query.where(Conversation.assigned_user_id == user.id)
    if status and status != "all":
        if status == "unattended":
            query = query.where(Conversation.needs_attention.is_(True), Conversation.status != "closed")
        elif status == "sales":
            query = query.where(Conversation.is_sale.is_(True), Conversation.status != "closed")
        elif status == "reminders":
            query = query.where(Conversation.reminder_sent.is_(True), Conversation.status != "closed")
        else:
            query = query.where(Conversation.status == status)
    else:
        query = query.where(Conversation.status != "closed")
    if channel and channel != "all":
        if len(channel) == 36 and "-" in channel:
            query = query.where(Conversation.channel_id == channel)
        else:
            query = query.join(Channel).where(Channel.type == channel)
    return query.order_by(Conversation.updated_at.desc())


def to_conversation_out(db: Session, conversation: Conversation) -> ConversationOut:
    tag_rows = db.execute(select(Tag).join(ContactTag, ContactTag.tag_id == Tag.id).where(ContactTag.contact_id == conversation.contact_id)).scalars().all()
    assigned_email = None
    if conversation.assigned_user_id:
        assigned_user = db.get(User, conversation.assigned_user_id)
        assigned_email = assigned_user.email if assigned_user else None
    return ConversationOut(
        id=conversation.id,
        contact_id=conversation.contact_id,
        contact_name=conversation.contact.name,
        contact_phone=conversation.contact.phone,
        pipeline_stage=conversation.contact.pipeline_stage,
        tags=[TagOut.model_validate(t) for t in tag_rows],
        channel=conversation.channel.type,
        channel_label=conversation.channel.display_name,
        status=conversation.status,
        segment=conversation.segment,
        ai_active=conversation.ai_active,
        is_sale=conversation.is_sale,
        needs_attention=conversation.needs_attention,
        reminder_sent=conversation.reminder_sent,
        assigned_user_id=conversation.assigned_user_id,
        assigned_user_email=assigned_email,
        preview=conversation.last_message_preview,
        unread_count=conversation.unread_count,
        last_customer_message_at=conversation.last_customer_message_at,
        updated_at=conversation.updated_at,
    )


def process_webhook(channel_id: str, payload: dict, webhook_event_id: str | None = None) -> None:
    import logging
    logger = logging.getLogger(__name__)
    db = next(get_db())
    try:
        channel = db.get(Channel, channel_id)
        if not channel:
            logger.error("process_webhook: canal %s no existe", channel_id)
            return
        creds = decrypt_credentials(channel.credentials_encrypted)
        if not creds.get("access_token"):
            logger.error(
                "process_webhook: canal %s (%s) sin access_token — "
                "¿las credenciales se corrompieron (cambió APP_SECRET)?",
                channel_id, channel.display_name,
            )
        adapter = adapter_for(channel)
        for entry in payload.get("entry", []):
            for change in entry.get("changes", []):
                for status in change.get("value", {}).get("statuses", []):
                    external_id = status.get("id")
                    message = db.scalar(select(Message).where(Message.external_id == external_id, Message.tenant_id == channel.tenant_id))
                    if message:
                        message.status = status.get("status", message.status)
                        db.commit()
        incoming_messages = adapter.parse_incoming(payload)
        logger.info("process_webhook channel=%s parsed %d incoming messages", channel.type, len(incoming_messages))
        for incoming in incoming_messages:
            display_name = incoming.sender_name
            if display_name in ("", "...", incoming.sender_external_id):
                fetched = adapter.fetch_sender_name(incoming.sender_external_id)
                if fetched:
                    display_name = fetched
            contact = resolve_contact(db, channel.tenant_id, channel.type, incoming.sender_external_id, display_name)
            conversation = db.scalar(select(Conversation).where(Conversation.tenant_id == channel.tenant_id, Conversation.contact_id == contact.id, Conversation.channel_id == channel.id, Conversation.status != "closed"))
            if not conversation:
                conversation = Conversation(tenant_id=channel.tenant_id, contact_id=contact.id, channel_id=channel.id)
                db.add(conversation)
                db.flush()
            # Brecha 5: filtrar por tenant para evitar colisiones cross-tenant
            if db.scalar(select(Message).where(Message.external_id == incoming.external_id, Message.tenant_id == channel.tenant_id)):
                continue
            received_at = utcnow()
            reply_to_id = None
            if incoming.reply_to_external_id:
                replied = db.scalar(select(Message).where(Message.external_id == incoming.reply_to_external_id, Message.tenant_id == channel.tenant_id))
                if replied:
                    reply_to_id = replied.id
            import json as _json
            media_url = incoming.metadata.get("media_url") if incoming.metadata else None
            if media_url and not incoming.metadata.get("media_id"):
                # Instagram / Messenger: la URL de la CDN caduca; se guarda una copia ya mismo.
                from .inbound_media import store_inbound_media
                stored = store_inbound_media(media_url)
                if stored:
                    incoming.metadata["media_id"], incoming.metadata["mime_type"] = stored
                else:
                    incoming.metadata["media_id"] = media_url
            metadata_json = _json.dumps(incoming.metadata) if incoming.metadata else None
            if incoming.interactive_reply:
                metadata_json = _json.dumps({**(incoming.metadata or {}), "interactive_reply": incoming.interactive_reply})
            if incoming.nfm_reply:
                metadata_json = _json.dumps({**(incoming.metadata or {}), "nfm_reply": incoming.nfm_reply})
            if incoming.referral:
                metadata_json = _json.dumps({**(incoming.metadata or {}), "referral": incoming.referral})
            message = Message(
                tenant_id=channel.tenant_id,
                conversation_id=conversation.id,
                direction="inbound",
                message_type=incoming.message_type,
                message_subtype=incoming.message_subtype,
                content=incoming.text,
                metadata_json=metadata_json,
                status="delivered",
                external_id=incoming.external_id,
                reply_to_id=reply_to_id,
                created_at=received_at,
            )
            conversation.last_customer_message_at = received_at
            conversation.last_message_preview = incoming.text[:500] if incoming.text else ""
            conversation.unread_count += 1
            conversation.needs_attention = True
            db.add(message)
            db.flush()
            flow_response = (incoming.metadata or {}).get("flow_response") if incoming.nfm_reply else None
            if isinstance(flow_response, dict) and flow_response:
                # Respuesta de un WhatsApp Flow: se muestra legible en el chat
                # ("Campo: valor") y se copia a los atributos del contacto.
                try:
                    from .flow_engine.flow_responses import readable_fields, save_flow_response_to_contact
                    lines = [f"{k}: {v}" for k, v in readable_fields(flow_response)]
                    if lines:
                        message.content = "\n".join(lines)
                        conversation.last_message_preview = message.content[:500]
                    save_flow_response_to_contact(db, channel.tenant_id, contact.id, flow_response)
                except Exception:
                    logger.exception("No se pudo guardar la respuesta del Flow en el contacto %s", contact.id)
            if incoming.message_subtype == "audio" and incoming.metadata.get("media_id"):
                try:
                    audio_bytes, audio_ct = adapter.download_media(incoming.metadata["media_id"])
                    from .transcription import transcribe_audio
                    transcript = transcribe_audio(audio_bytes, audio_ct, tenant_id=channel.tenant_id)
                    if transcript:
                        message.content = transcript
                        existing_meta = _json.loads(message.metadata_json) if message.metadata_json else {}
                        existing_meta["transcribed"] = True
                        message.metadata_json = _json.dumps(existing_meta)
                        conversation.last_message_preview = transcript[:500]
                except Exception:
                    logger.exception("Audio transcription failed for message %s", message.id)
            db.commit()
            logger.info("Saved inbound message from %s in conversation %s", incoming.sender_external_id, conversation.id)
            publish_threadsafe(channel.tenant_id, {"type": "message.created", "conversation_id": conversation.id, "message_id": message.id})
            if _try_flow_engine(db, channel, conversation, message, referral=incoming.referral):
                pass
            elif conversation.ai_active:
                from .ai_responder import process_ai_response
                process_ai_response(conversation.id)
        if webhook_event_id:
            from ..models import WebhookEvent as _WE
            evt = db.get(_WE, webhook_event_id)
            if evt:
                evt.processed = True
                evt.error = None
                db.commit()
    except Exception as exc:
        logger.exception("process_webhook failed for channel=%s", channel_id)
        if webhook_event_id:
            try:
                from ..models import WebhookEvent as _WE
                evt = db.get(_WE, webhook_event_id)
                if evt:
                    evt.error = str(exc)[:1000]
                    evt.retry_count += 1
                    db.commit()
            except Exception:
                logger.exception("No se pudo marcar webhook_event %s como fallido", webhook_event_id)
    finally:
        db.close()


def send_queued_message(message_id: str) -> None:
    """Worker hook for retrying a queued outbound message."""
    db = next(get_db())
    message = db.get(Message, message_id)
    if not message or message.status not in {"queued", "failed"}:
        db.close()
        return
    conversation = db.get(Conversation, message.conversation_id)
    if not conversation:
        db.close()
        return
    try:
        adapter = adapter_for(conversation.channel)
        recipient_id = get_recipient_id(db, conversation.contact.id, conversation.channel.type) or conversation.contact.external_id
        message.external_id = adapter.send_text(recipient_id, message.content)
        message.status = "sent"
        db.commit()
    except Exception:
        message.status = "failed"
        db.commit()
    finally:
        db.close()


def _try_flow_engine(db: Session, channel: Channel, conversation: Conversation, message: Message, *, referral: dict | None = None) -> bool:
    """Check for active flow execution or trigger a new one. Returns True if handled."""
    import logging
    logger = logging.getLogger(__name__)
    try:
        from ..models import FlowExecution
        from .flow_engine import start_flow, resume_flow, match_flow

        active_exec = db.scalar(
            select(FlowExecution).where(
                FlowExecution.conversation_id == conversation.id,
                FlowExecution.status.in_(["running", "waiting"]),
            )
        )
        if active_exec:
            handled = resume_flow(db, active_exec, message)
            if handled:
                logger.info("Flow engine resumed execution %s for conversation %s", active_exec.id, conversation.id)
                return True

        matched_flow = match_flow(db, channel.tenant_id, conversation, message.content or "", referral=referral)
        if matched_flow:
            execution = start_flow(db, matched_flow, conversation)
            if execution:
                logger.info("Flow engine started flow %s for conversation %s", matched_flow.id, conversation.id)
                return True

    except Exception:
        logger.exception("Flow engine error for conversation %s", conversation.id)

    return False
