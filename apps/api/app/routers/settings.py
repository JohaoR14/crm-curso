import logging
import secrets as _secrets
import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from ..auth import get_current_user
from ..config import get_settings
from ..db import get_db
from ..models import AiSettings, Channel, Conversation, Message, MessageTemplate, Tenant, User, WebhookEvent, WhatsAppFlow
from ..permissions import has_permission, require_permission
from ..schemas import (
    AiSettingsOut, AiSettingsUpdateRequest, ApiKeyStatus, ChannelConfigOut, ChannelConfigRequest,
    ChannelCreateRequest, ChannelPublicOut, ChannelUpdateRequest, WebhookInfoOut,
)
from ..secrets import decrypt_credentials, encrypt_credentials
from ..services.api_keys import key_status, set_api_key
from ..channel_adapters import MetaApiError, meta_error
from ..services.conversations import ADAPTER_CLASSES, adapter_for
from ..services.instagram_token import try_learn_expiry

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/settings", tags=["settings"])


def _public_base_url() -> str:
    """URL pública del CRM (PUBLIC_API_URL). Meta y Google llaman a esta dirección."""
    return get_settings().public_base_url


def _new_verify_token() -> str:
    return _secrets.token_urlsafe(24)


def _to_out(channel: Channel) -> ChannelConfigOut:
    account_key = "phone_number_id" if channel.type == "whatsapp" else "page_id"
    credentials = decrypt_credentials(channel.credentials_encrypted)
    settings = get_settings()
    global_secret = settings.meta_ig_app_secret if channel.type == "instagram" and settings.meta_ig_app_secret else settings.meta_app_secret
    return ChannelConfigOut(
        id=channel.id,
        type=channel.type,
        display_name=channel.display_name,
        status=channel.status,
        configured=bool(credentials.get("access_token")),
        account_id=credentials.get(account_key) or None,
        waba_id=credentials.get("waba_id") or None,
        webhook_url=f"{_public_base_url()}/api/webhooks/{channel.id}",
        verify_token=credentials.get("verify_token") or settings.meta_verify_token or None,
        app_secret_configured=bool(credentials.get("app_secret") or global_secret),
        app_secret_own=bool(credentials.get("app_secret")),
        meta_app_id=channel.meta_app_id,
        phone_number=channel.phone_number,
        token_expires_at=credentials.get("token_expires_at") if channel.type == "instagram" else None,
    )


def _to_public(channel: Channel) -> ChannelPublicOut:
    return ChannelPublicOut(
        id=channel.id,
        type=channel.type,
        display_name=channel.display_name,
        status=channel.status,
        configured=bool(decrypt_credentials(channel.credentials_encrypted).get("access_token")),
        phone_number=channel.phone_number,
    )


def _get_channel(db: Session, user: User, channel_id: str) -> Channel:
    channel = db.scalar(select(Channel).where(Channel.id == channel_id, Channel.tenant_id == user.tenant_id))
    if not channel:
        raise HTTPException(404, "Canal no encontrado")
    return channel


@router.get("/channels")
def list_channel_settings(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Con permiso de editar Ajustes se ve todo (URL del webhook, verify token...);
    el resto del equipo solo ve nombre y estado."""
    rows = db.scalars(
        select(Channel).where(Channel.tenant_id == user.tenant_id).order_by(Channel.type, Channel.created_at)
    ).all()
    if has_permission(user, "settings", "edit"):
        return [_to_out(c) for c in rows]
    return [_to_public(c) for c in rows]


@router.post("/channels", response_model=ChannelConfigOut, status_code=201)
def create_channel(data: ChannelCreateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Crea un canal (WhatsApp, Instagram o Messenger). Nace con un verify token propio
    para pegarlo en Meta; las credenciales se cargan después con PUT /channels/{id}."""
    require_permission(user, "settings", "edit")
    channel = Channel(
        tenant_id=user.tenant_id,
        type=data.type,
        display_name=data.display_name,
        phone_number=data.phone_number,
        status="pending",
        credentials_encrypted=encrypt_credentials({"verify_token": _new_verify_token()}),
    )
    db.add(channel)
    db.commit()
    db.refresh(channel)
    return _to_out(channel)


@router.patch("/channels/{channel_id}", response_model=ChannelConfigOut)
def patch_channel(channel_id: str, data: ChannelUpdateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_permission(user, "settings", "edit")
    channel = _get_channel(db, user, channel_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(channel, field, value)
    db.commit()
    db.refresh(channel)
    return _to_out(channel)


@router.delete("/channels/{channel_id}", status_code=204)
def delete_channel(channel_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_permission(user, "settings", "delete")
    channel = _get_channel(db, user, channel_id)
    conv_count = db.scalar(select(func.count()).select_from(Conversation).where(Conversation.channel_id == channel.id)) or 0
    if conv_count:
        raise HTTPException(422, f"Este canal tiene {conv_count} conversaciones; no se puede eliminar.")
    db.execute(delete(WebhookEvent).where(WebhookEvent.channel_id == channel.id))
    db.execute(delete(MessageTemplate).where(MessageTemplate.channel_id == channel.id))
    db.execute(delete(WhatsAppFlow).where(WhatsAppFlow.channel_id == channel.id))
    db.delete(channel)
    db.commit()


@router.get("/webhook", response_model=WebhookInfoOut)
def webhook_info(user: User = Depends(get_current_user)):
    """Estado de los respaldos globales (.env). Lo normal es configurar todo por canal."""
    require_permission(user, "settings", "view")
    settings = get_settings()
    return WebhookInfoOut(verify_token=settings.meta_verify_token, signature_secret_configured=bool(settings.meta_app_secret))


def _effective_app_secret(channel_type: str, values: dict) -> str:
    settings = get_settings()
    if values.get("app_secret"):
        return values["app_secret"]
    if channel_type == "instagram" and settings.meta_ig_app_secret:
        return settings.meta_ig_app_secret
    return settings.meta_app_secret


def _verify_channel(channel: Channel, values: dict, two_step_pin: str | None = None) -> None:
    """Comprueba con Meta que las credenciales funcionan y deja la cuenta suscrita a los webhooks.
    Lanza MetaApiError con un mensaje en español si algo falla."""
    account_key = "phone_number_id" if channel.type == "whatsapp" else "page_id"
    adapter = ADAPTER_CLASSES[channel.type](values.get("access_token", ""), values.get(account_key, ""), values.get("app_secret"))
    adapter.verify_credentials()
    if channel.type == "whatsapp":
        if two_step_pin:
            adapter.register_phone(two_step_pin)
            logger.info("Número %s registrado en la Cloud API (canal %s)", values.get("phone_number_id"), channel.id)
        waba_id = values.get("waba_id")
        callback_url = f"{_public_base_url()}/api/webhooks/{channel.id}"
        verify_token = values.get("verify_token") or get_settings().meta_verify_token
        try:
            adapter.subscribe_waba(waba_id, callback_url, verify_token)
            logger.info("WABA %s suscrita con URL propia para el canal %s", waba_id, channel.id)
        except Exception:
            # Meta valida la URL al registrarla (debe ser pública). Sin ella se cae a la suscripción
            # simple; el servidor igual descarta eventos que no correspondan a este número.
            logger.warning("Override de webhook falló para WABA %s; suscripción simple", waba_id, exc_info=True)
            try:
                adapter.subscribe_waba(waba_id)
            except httpx.HTTPStatusError as exc:
                raise meta_error(exc.response, "No se pudo suscribir la cuenta de WhatsApp Business (WABA) a los mensajes") from exc
            except httpx.HTTPError as exc:
                raise MetaApiError("No se pudo suscribir la WABA: no hubo conexión con Meta.") from exc
    elif channel.type == "instagram":
        adapter.subscribe_instagram()
    else:
        adapter.subscribe_page()


@router.put("/channels/{channel_id}", response_model=ChannelConfigOut)
def update_channel_settings(channel_id: str, data: ChannelConfigRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Guarda las credenciales de Meta del canal (cifradas). Campos vacíos = no tocar.

    Antes de guardar se verifica con Meta que el token sirve para esa cuenta y se suscribe la
    cuenta a los webhooks (WABA, cuenta de Instagram o página). Si algo falla se responde 422 con
    el motivo y no se guarda nada: el canal solo queda "active" si funciona."""
    require_permission(user, "settings", "edit")
    channel = _get_channel(db, user, channel_id)
    if channel.type == "whatsapp" and not data.phone_number_id:
        raise HTTPException(422, "WhatsApp requiere phone_number_id")
    if channel.type == "whatsapp" and not data.waba_id:
        raise HTTPException(422, "WhatsApp requiere waba_id (ID de la cuenta de WhatsApp Business)")
    if channel.type != "whatsapp" and not data.page_id:
        raise HTTPException(422, "Este canal requiere page_id")
    existing = decrypt_credentials(channel.credentials_encrypted) if channel.credentials_encrypted else {}
    token = data.access_token.strip() if data.access_token and data.access_token.strip() else existing.get("access_token", "")
    if not token:
        raise HTTPException(422, "Se requiere un token de acceso")
    token_changed = token != existing.get("access_token")
    values = {**existing, "access_token": token}
    # App Secret de la app de Meta (se usa para validar la firma de cada webhook). Vacío = no tocar.
    if data.app_secret and data.app_secret.strip():
        values["app_secret"] = data.app_secret.strip()
    if data.verify_token is not None and data.verify_token.strip():
        values["verify_token"] = data.verify_token.strip()
    if not values.get("verify_token") and not get_settings().meta_verify_token:
        values["verify_token"] = _new_verify_token()
    if data.page_id:
        values["page_id"] = data.page_id.strip()
    if data.phone_number_id:
        values["phone_number_id"] = data.phone_number_id.strip()
    if data.waba_id:
        values["waba_id"] = data.waba_id.strip()
    if not _effective_app_secret(channel.type, values):
        where = ("Meta for Developers → tu app → Instagram → Configuración de la API con inicio de sesión de Instagram → "
                 "Clave secreta de la app de Instagram") if channel.type == "instagram" else "Meta for Developers → tu app → Configuración → Básica → Clave secreta de la app"
        raise HTTPException(422, f"Falta la Clave secreta de la app: sin ella todos los mensajes que llegan se rechazan. Está en {where}.")
    try:
        _verify_channel(channel, values, data.two_step_pin)
    except MetaApiError as exc:
        logger.warning("Canal %s: la verificación con Meta falló: %s", channel.id, exc)
        raise HTTPException(422, str(exc)) from exc
    if channel.type == "instagram" and (token_changed or not values.get("token_saved_at")):
        values = try_learn_expiry(values)
    channel.credentials_encrypted = encrypt_credentials(values)
    channel.status = "active"
    db.commit()
    db.refresh(channel)
    return _to_out(channel)


@router.get("/channels/{channel_id}/whatsapp-status")
def whatsapp_status(channel_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_permission(user, "settings", "view")
    channel = db.scalar(select(Channel).where(Channel.id == channel_id, Channel.tenant_id == user.tenant_id))
    if not channel:
        raise HTTPException(404, "Canal no encontrado")
    if channel.type != "whatsapp":
        raise HTTPException(400, "Este endpoint solo aplica a canales de WhatsApp")
    credentials = decrypt_credentials(channel.credentials_encrypted)
    waba_id = credentials.get("waba_id")
    if not waba_id:
        return {"status": "missing_waba_id", "message": "No hay WABA ID configurado. Edita el canal y agrega tu ID de cuenta de WhatsApp Business."}
    adapter = adapter_for(channel)
    result: dict = {"waba_id": waba_id, "phone_number_id": credentials.get("phone_number_id")}
    try:
        sub = adapter.check_waba_subscription(waba_id)
        result["subscribed_apps"] = sub.get("data", [])
        result["waba_subscribed"] = len(sub.get("data", [])) > 0
    except Exception as e:
        result["waba_subscribed"] = False
        result["subscription_error"] = str(e)
    return result


# --- Vendedor IA ---


DEFAULT_SYSTEM_PROMPT = """Eres el asistente de ventas por chat de nuestro negocio. Atiendes a los clientes por WhatsApp, Instagram y Messenger.

INFORMACIÓN DEL NEGOCIO (edita esta parte en Ajustes > Vendedor IA):
- Qué vendemos: [describe tus productos o servicios]
- Precios: [lista de precios o rangos]
- Horario de atención: [días y horas]
- Ubicación / envíos: [dirección, zonas de envío, costos]
- Formas de pago: [efectivo, transferencia, etc.]
- Preguntas frecuentes: [respuestas a lo que más te preguntan]

REGLAS:
- Responde SIEMPRE en español
- Sé amable, profesional y directo
- Mantén las respuestas cortas (máx 3-4 oraciones) — esto es un chat, no un email
- Nunca uses markdown, HTML, asteriscos ni formato especial. Solo texto plano
- Usa solo la información del negocio de arriba. No inventes productos, precios ni políticas; si no sabes algo, dilo y ofrece pasar con un asesor
- Si el cliente quiere hablar con una persona real o un asesor, responde exactamente: [ESCALATE]
- Si no puedes resolver la consulta del cliente después de intentarlo, responde exactamente: [ESCALATE]
- Cuando el cliente confirme que quiere comprar o contratar, responde con [ORDER_READY] seguido de un resumen claro de lo que pidió"""

DEFAULT_ESCALATION_MSG = "Entendido, te comunico con un asesor ahora. Un momento por favor. 🙋"


def _get_or_create_ai_settings(db: Session, tenant_id: str) -> AiSettings:
    row = db.get(AiSettings, tenant_id)
    if not row:
        row = AiSettings(tenant_id=tenant_id)
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def _ai_out(db: Session, row: AiSettings) -> AiSettingsOut:
    return AiSettingsOut(
        system_prompt=row.system_prompt or DEFAULT_SYSTEM_PROMPT,
        escalation_message=row.escalation_message or DEFAULT_ESCALATION_MSG,
        max_messages_before_escalation=row.max_messages_before_escalation,
        temperature=float(row.temperature),
        model=get_settings().deepseek_model,
        deepseek_api_key=ApiKeyStatus(**key_status(db, row.tenant_id, "deepseek")),
        deepgram_api_key=ApiKeyStatus(**key_status(db, row.tenant_id, "deepgram")),
    )


@router.get("/ai", response_model=AiSettingsOut)
def get_ai_settings(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_permission(user, "settings", "view")
    row = _get_or_create_ai_settings(db, user.tenant_id)
    return _ai_out(db, row)


@router.put("/ai", response_model=AiSettingsOut)
def update_ai_settings(data: AiSettingsUpdateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_permission(user, "settings", "edit")
    row = _get_or_create_ai_settings(db, user.tenant_id)
    changes = data.model_dump(exclude_unset=True)
    set_api_key(row, "deepseek", changes.pop("deepseek_api_key", None))
    set_api_key(row, "deepgram", changes.pop("deepgram_api_key", None))
    for field, value in changes.items():
        setattr(row, field, value)
    db.commit()
    db.refresh(row)
    return _ai_out(db, row)


# --- Uso de WhatsApp ---

@router.get("/whatsapp-usage")
def whatsapp_usage(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    count = db.scalar(
        select(func.count(Message.id))
        .join(Conversation, Message.conversation_id == Conversation.id)
        .join(Channel, Conversation.channel_id == Channel.id)
        .where(
            Message.tenant_id == user.tenant_id,
            Message.direction == "outbound",
            Channel.type == "whatsapp",
            Message.created_at >= month_start,
        )
    ) or 0
    free_limit = 1000
    price_per_message = 0.0998
    billable = max(0, count - free_limit)
    return {
        "sent_this_month": count,
        "free_limit": free_limit,
        "price_per_message": price_per_message,
        "estimated_cost": round(billable * price_per_message, 2),
        "period_start": month_start.isoformat(),
        "period_end": (month_start.replace(month=month_start.month + 1) if month_start.month < 12 else month_start.replace(year=month_start.year + 1, month=1)).isoformat(),
    }


@router.get("/business-hours")
def get_business_hours(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_permission(user, "settings", "view")
    tenant = db.get(Tenant, user.tenant_id)
    if not tenant:
        raise HTTPException(404)
    import json as _json
    config = _json.loads(tenant.business_hours_json) if tenant.business_hours_json else None
    return {"business_hours": config}


@router.put("/business-hours")
def update_business_hours(body: dict, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_permission(user, "settings", "edit")
    tenant = db.get(Tenant, user.tenant_id)
    if not tenant:
        raise HTTPException(404)
    import json as _json
    tenant.business_hours_json = _json.dumps(body)
    db.commit()
    return {"business_hours": body}


# --- Google OAuth credentials (per tenant) ---

@router.get("/google-oauth")
def get_google_oauth(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_permission(user, "settings", "view")
    tenant = db.get(Tenant, user.tenant_id)
    # redirect_uri: lo que hay que pegar en Google Cloud > Credenciales > URI de redireccionamiento
    redirect_uri = get_settings().effective_google_redirect_uri
    if not tenant or not tenant.google_oauth_encrypted:
        return {"configured": False, "client_id": "", "client_secret": "", "redirect_uri": redirect_uri}
    creds = decrypt_credentials(tenant.google_oauth_encrypted)
    return {
        "configured": True,
        "client_id": creds.get("client_id", ""),
        "client_secret": "••••" + creds.get("client_secret", "")[-4:] if creds.get("client_secret") else "",
        "redirect_uri": redirect_uri,
    }


@router.put("/google-oauth")
def update_google_oauth(body: dict, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_permission(user, "settings", "edit")
    tenant = db.get(Tenant, user.tenant_id)
    if not tenant:
        raise HTTPException(404)
    client_id = (body.get("client_id") or "").strip()
    client_secret = (body.get("client_secret") or "").strip()
    if not client_id and not client_secret:
        tenant.google_oauth_encrypted = None
        db.commit()
        return {"configured": False}
    if client_secret.startswith("••••"):
        existing = decrypt_credentials(tenant.google_oauth_encrypted) if tenant.google_oauth_encrypted else {}
        client_secret = existing.get("client_secret", "")
    tenant.google_oauth_encrypted = encrypt_credentials({
        "client_id": client_id,
        "client_secret": client_secret,
    })
    db.commit()
    return {"configured": True}
