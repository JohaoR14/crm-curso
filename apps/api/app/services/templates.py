import json
import logging
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..models import Channel, MessageTemplate

logger = logging.getLogger(__name__)


def sync_templates_from_meta(db: Session, channel: Channel) -> int:
    """Fetch all message templates from Meta and upsert into DB. Returns count synced."""
    from .conversations import adapter_for
    adapter = adapter_for(channel)
    host = adapter.graph_host or adapter.settings.meta_graph_url
    version = adapter.settings.meta_graph_version

    waba_id = None
    if channel.credentials_encrypted:
        from ..secrets import decrypt_credentials
        creds = decrypt_credentials(channel.credentials_encrypted)
        waba_id = creds.get("waba_id")

    if not waba_id:
        logger.warning("No WABA ID for channel %s, cannot sync templates", channel.id)
        from fastapi import HTTPException
        raise HTTPException(422, "El canal no tiene el ID de la cuenta de WhatsApp Business (WABA ID). Agrégalo en Configuración → Canales.")

    import httpx
    url = f"{host}/{version}/{waba_id}/message_templates"
    headers = {"Authorization": f"Bearer {adapter.access_token}"}
    count = 0

    while url:
        resp = httpx.get(url, headers=headers, timeout=30)
        if resp.status_code != 200:
            logger.error("Template sync failed: %s %s", resp.status_code, resp.text[:500])
            from fastapi import HTTPException
            try:
                meta_msg = resp.json().get("error", {}).get("message") or resp.text[:200]
            except ValueError:
                meta_msg = resp.text[:200]
            db.rollback()
            raise HTTPException(502, f"Meta respondió {resp.status_code}: {meta_msg}")
        data = resp.json()
        for tpl in data.get("data", []):
            existing = db.scalar(
                select(MessageTemplate).where(
                    MessageTemplate.channel_id == channel.id,
                    MessageTemplate.name == tpl["name"],
                    MessageTemplate.language == tpl["language"],
                )
            )
            if existing:
                existing.status = tpl.get("status", "APPROVED")
                existing.category = tpl.get("category", "MARKETING")
                existing.components_json = json.dumps(tpl.get("components", []))
                existing.meta_template_id = str(tpl.get("id", ""))
            else:
                db.add(MessageTemplate(
                    tenant_id=channel.tenant_id,
                    channel_id=channel.id,
                    name=tpl["name"],
                    language=tpl["language"],
                    category=tpl.get("category", "MARKETING"),
                    status=tpl.get("status", "APPROVED"),
                    components_json=json.dumps(tpl.get("components", [])),
                    meta_template_id=str(tpl.get("id", "")),
                ))
            count += 1
        url = data.get("paging", {}).get("next")

    db.commit()
    logger.info("Synced %d templates for channel %s", count, channel.id)
    return count


def list_templates(db: Session, tenant_id: str, channel_id: str | None = None) -> list[MessageTemplate]:
    q = select(MessageTemplate).where(MessageTemplate.tenant_id == tenant_id)
    if channel_id:
        q = q.where(MessageTemplate.channel_id == channel_id)
    return list(db.execute(q.order_by(MessageTemplate.name)).scalars().all())
