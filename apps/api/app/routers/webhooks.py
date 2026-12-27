import hmac
import json
import logging
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..config import get_settings
from ..db import get_db
from ..models import Channel, WebhookEvent
from ..secrets import decrypt_credentials
from ..services.conversations import adapter_for, process_webhook

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])


def _entry_ids(entry) -> tuple[str, set[str]]:
    """(waba_id, {phone_number_id,...}) que declara una `entry` de WhatsApp."""
    entry_id = str(entry.get("id", "")) if isinstance(entry, dict) else ""
    phones = set()
    for c in (entry.get("changes", []) if isinstance(entry, dict) else []):
        pid = ((c.get("value") or {}).get("metadata") or {}).get("phone_number_id") if isinstance(c, dict) else None
        if pid:
            phones.add(str(pid))
    return entry_id, phones


def _contradicts(creds: dict, entry) -> bool:
    """La entry trae un ID de cuenta o de número que NO es el de este canal."""
    entry_id, phones = _entry_ids(entry)
    waba_id, phone_id = creds.get("waba_id"), creds.get("phone_number_id")
    return bool((waba_id and entry_id and entry_id != str(waba_id)) or (phone_id and phones and str(phone_id) not in phones))


def _belongs_to(creds: dict, entry) -> bool:
    """La entry identifica positivamente a este canal (misma WABA o mismo número)."""
    entry_id, phones = _entry_ids(entry)
    return bool((creds.get("waba_id") and entry_id == str(creds["waba_id"])) or (creds.get("phone_number_id") and str(creds["phone_number_id"]) in phones))


def route_entries(db: Session, url_channel: Channel, payload: dict) -> dict[str, tuple[Channel, list | None]]:
    """Agrupa las `entry` de un webhook de WhatsApp por el canal DUENO del numero.

    Con una sola app de Meta todos los numeros pueden llegar a la misma URL; el dueno se decide por
    el numero/cuenta del evento, no por la URL. Una entry sin IDs (p. ej. estado de plantilla) o que
    no contradice al canal de la URL se queda en el; si pertenece a otro canal de WhatsApp, va a ese;
    si no pertenece a ninguno, se descarta. Para canales que no son de WhatsApp no se enruta."""
    entries = payload.get("entry")
    if url_channel.type != "whatsapp" or not isinstance(entries, list):
        return {url_channel.id: (url_channel, None)}
    url_creds = decrypt_credentials(url_channel.credentials_encrypted)
    others = None
    groups: dict[str, tuple[Channel, list]] = {}
    for entry in entries:
        if not _contradicts(url_creds, entry):
            owner = url_channel
        else:
            if others is None:
                rows = db.scalars(select(Channel).where(Channel.type == "whatsapp", Channel.id != url_channel.id)).all()
                others = [(c, decrypt_credentials(c.credentials_encrypted)) for c in rows]
            owner = next((c for c, creds in others if _belongs_to(creds, entry)), None)
        if owner is None:
            logger.warning("Webhook: evento descartado, no pertenece a ningun canal (llego a %s)", url_channel.id)
            continue
        if owner.id != url_channel.id:
            logger.info("Webhook: evento de otro numero reenrutado del canal %s al canal %s", url_channel.id, owner.id)
        groups.setdefault(owner.id, (owner, []))[1].append(entry)
    return groups


@router.get("/{channel_id}")
def verify_webhook(channel_id: str, mode: str = Query("", alias="hub.mode"), verify_token: str = Query("", alias="hub.verify_token"), challenge: str = Query("", alias="hub.challenge"), db: Session = Depends(get_db)):
    channel = db.get(Channel, channel_id)
    # Token propio del canal; si no tiene, el global. Nunca se acepta un token vacío.
    expected = (decrypt_credentials(channel.credentials_encrypted).get("verify_token") if channel else None) or get_settings().meta_verify_token
    if not channel or mode != "subscribe" or not expected or not hmac.compare_digest(verify_token, expected):
        raise HTTPException(403, "Verificación rechazada")
    return int(challenge) if challenge.isdigit() else challenge


@router.post("/{channel_id}")
async def receive_webhook(channel_id: str, request: Request, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    url_channel = db.get(Channel, channel_id)
    if not url_channel:
        raise HTTPException(404, "Canal no encontrado")
    raw = await request.body()
    signature = request.headers.get("x-hub-signature-256")
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        if not adapter_for(url_channel).verify_signature(raw, signature):
            raise HTTPException(401, "Firma inválida") from exc
        raise HTTPException(400, "Payload inválido") from exc
    # El JSON sin firmar solo sirve para ELEGIR el canal candidato; cada grupo se acepta únicamente
    # si la firma es válida con el secreto de SU canal.
    groups = route_entries(db, url_channel, payload) if isinstance(payload, dict) else {}
    if not groups:
        if not adapter_for(url_channel).verify_signature(raw, signature):
            raise HTTPException(401, "Firma inválida")
        logger.info("Webhook ignorado en canal %s: ningún evento correspondió a un canal conocido", channel_id)
        return {"status": "ignored"}
    statuses = []
    for owner, entries in groups.values():
        if not adapter_for(owner).verify_signature(raw, signature):
            logger.warning("Firma inválida para canal %s (%s) — ¿app_secret incorrecto?", owner.id, owner.display_name)
            continue
        owner_payload = payload if entries is None else {**payload, "entry": entries}
        external_event_id = str(payload.get("event_id") or hash(raw))
        if db.scalar(select(WebhookEvent).where(WebhookEvent.channel_id == owner.id, WebhookEvent.external_event_id == external_event_id)):
            statuses.append("duplicate")
            continue
        event = WebhookEvent(tenant_id=owner.tenant_id, channel_id=owner.id, external_event_id=external_event_id, payload=raw.decode("utf-8"))
        db.add(event)
        db.commit()
        background_tasks.add_task(process_webhook, owner.id, owner_payload, event.id)
        statuses.append("accepted")
    if not statuses:
        raise HTTPException(401, "Firma inválida")
    return {"status": "accepted" if "accepted" in statuses else "duplicate"}
