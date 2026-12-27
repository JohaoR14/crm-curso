from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any
from datetime import datetime, timezone
import hashlib
import hmac
import json
import logging
from pathlib import Path
import httpx
from .config import get_settings

logger = logging.getLogger(__name__)

# Misma carpeta que monta main.py en /uploads (volumen api_uploads en Docker).
UPLOAD_DIR = Path(__file__).resolve().parent.parent / "uploads"
LOCAL_MEDIA_PREFIX = "local:"


# Solo se descargan adjuntos de los dominios de la CDN de Meta (evita usar el servidor como proxy).
META_CDN_SUFFIXES = (".fbcdn.net", ".fbsbx.com", ".cdninstagram.com", ".facebook.com", ".instagram.com")


def is_meta_cdn_url(url: str) -> bool:
    from urllib.parse import urlparse
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and any(host == s.lstrip(".") or host.endswith(s) for s in META_CDN_SUFFIXES)


class MetaApiError(Exception):
    """Error de la Graph API con un mensaje en español listo para mostrar en el panel."""

    def __init__(self, message: str, *, code: int | None = None, meta_message: str | None = None):
        super().__init__(message)
        self.code = code
        self.meta_message = meta_message


def meta_error(response: httpx.Response, action: str) -> MetaApiError:
    """Traduce la respuesta de error de Meta a un mensaje claro en español."""
    try:
        err = response.json().get("error") or {}
    except Exception:
        err = {}
    code = err.get("code")
    meta_msg = err.get("error_user_msg") or err.get("message") or response.text[:300]
    if code == 190 or response.status_code == 401:
        hint = "El token no es válido o ya venció. Genera uno nuevo y pégalo otra vez."
    elif code in (10, 200, 299) or (isinstance(code, int) and 200 <= code < 300):
        hint = "El token no tiene los permisos necesarios para esta cuenta."
    elif code == 100:
        hint = "El ID no existe o el token no tiene acceso a esa cuenta. Revisa que el ID y el token sean de la misma cuenta."
    elif code == 4 or code == 80007 or code == 133016:
        hint = "Meta está limitando las solicitudes. Espera un rato y vuelve a intentarlo."
    else:
        hint = "Meta rechazó la solicitud."
    return MetaApiError(f"{action}: {hint} (Meta: {meta_msg})", code=code if isinstance(code, int) else None, meta_message=meta_msg)


@dataclass
class NormalizedMessage:
    external_id: str
    sender_external_id: str
    sender_name: str
    text: str
    message_type: str = "text"
    message_subtype: str | None = None
    reply_to_external_id: str | None = None
    interactive_reply: dict[str, Any] | None = None
    nfm_reply: dict[str, Any] | None = None
    referral: dict[str, Any] | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class ChannelAdapter(ABC):
    """Common contract; Meta-specific HTTP calls are added in phase 2."""
    channel_type: str

    @abstractmethod
    def verify_signature(self, raw_body: bytes, signature: str | None) -> bool: ...

    @abstractmethod
    def parse_incoming(self, payload: dict[str, Any]) -> list[NormalizedMessage]: ...

    @abstractmethod
    def send_text(self, recipient_external_id: str, text: str, *, context_message_id: str | None = None) -> str: ...

    def send_media(self, recipient_external_id: str, media_url: str, caption: str | None = None) -> str:
        raise NotImplementedError

    def within_response_window(self, last_customer_message_at: Any) -> bool:
        if not last_customer_message_at:
            return False
        if last_customer_message_at.tzinfo is None:
            last_customer_message_at = last_customer_message_at.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - last_customer_message_at).total_seconds() < 24 * 3600


class MetaAdapter(ChannelAdapter):
    """Shared Meta Graph API implementation; each channel normalizes its payload."""
    # Overridden by InstagramAdapter: tokens from Business Login for Instagram
    # ("IGAA..." prefix) are only valid against graph.instagram.com, not
    # graph.facebook.com — see docs/decisiones.md.
    graph_host: str | None = None

    def __init__(self, channel_type: str, access_token: str, account_id: str, app_secret: str | None = None):
        self.channel_type, self.access_token, self.account_id = channel_type, access_token, account_id
        # Secreto de la app de Meta de ESTE canal; si falta se usa el global (.env).
        self.app_secret = app_secret or None
        self.settings = get_settings()

    def verify_signature(self, raw_body: bytes, signature: str | None) -> bool:
        secret = self.app_secret or (self.settings.meta_ig_app_secret if self.channel_type == "instagram" and self.settings.meta_ig_app_secret else self.settings.meta_app_secret)
        if not signature or not secret:
            return False
        expected = "sha256=" + hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature)

    def parse_incoming(self, payload: dict[str, Any]) -> list[NormalizedMessage]:
        result: list[NormalizedMessage] = []
        for entry in payload.get("entry", []):
            if not isinstance(entry, dict):
                continue
            own_id = str(entry.get("id") or "")
            # Instagram y Messenger: eventos de mensajería ("messaging"). El botón "Probar" del panel
            # de Meta los manda también dentro de "changes" (value = el mismo evento).
            messaging_events = list(entry.get("messaging") or [])
            for change in entry.get("changes") or []:
                value = (change or {}).get("value") or {}
                if isinstance(value, dict) and "sender" in value and ("message" in value or "postback" in value):
                    messaging_events.append(value)
            for event in messaging_events:
                if isinstance(event, dict):
                    result.extend(self._parse_messaging_event(event, own_id))
            # WhatsApp: "changes" con value.messages.
            for event in entry.get("changes", []):
                value = event.get("value", {})
                if not isinstance(value, dict) or "sender" in value:
                    continue
                messages_list = value.get("messages", [])
                contacts = value.get("contacts") or [{}]
                profile = contacts[0].get("profile") or {}

                for message in messages_list:
                    if not isinstance(message, dict):
                        continue

                    sender = (
                        message.get("from")
                        or message.get("from_user_id")
                        or contacts[0].get("wa_id")
                        or contacts[0].get("user_id")
                    )
                    if not sender:
                        continue

                    sender_name = profile.get("name") or profile.get("username") or str(sender)
                    external_id = message.get("mid") or message.get("id")
                    if not external_id:
                        continue

                    context = message.get("context") or {}
                    reply_to_ext = context.get("id") if isinstance(context, dict) else None
                    referral_data = message.get("referral")

                    msg_type = message.get("type", "text")
                    text = ""
                    subtype = None
                    interactive_reply = None
                    nfm_reply = None
                    metadata: dict[str, Any] = {}

                    if msg_type == "text":
                        raw_text = message.get("text")
                        text = raw_text.get("body", "") if isinstance(raw_text, dict) else (raw_text or "")

                    elif msg_type == "interactive":
                        interactive = message.get("interactive", {})
                        itype = interactive.get("type", "")
                        if itype == "button_reply":
                            reply = interactive.get("button_reply", {})
                            text = reply.get("title", "")
                            subtype = "button_reply"
                            interactive_reply = reply
                        elif itype == "list_reply":
                            reply = interactive.get("list_reply", {})
                            text = reply.get("title", "")
                            subtype = "list_reply"
                            interactive_reply = reply
                        elif itype == "nfm_reply":
                            nfm = interactive.get("nfm_reply", {})
                            text = nfm.get("name", "Flow response")
                            subtype = "nfm_reply"
                            nfm_reply = nfm
                            try:
                                response_json = nfm.get("response_json")
                                if response_json and isinstance(response_json, str):
                                    metadata["flow_response"] = json.loads(response_json)
                            except (json.JSONDecodeError, TypeError):
                                pass
                        else:
                            text = f"[interactive:{itype}]"
                            subtype = itype

                    elif msg_type == "image":
                        img = message.get("image", {})
                        text = img.get("caption", "[Imagen]")
                        subtype = "image"
                        metadata["media_id"] = img.get("id")
                        metadata["mime_type"] = img.get("mime_type")

                    elif msg_type == "document":
                        doc = message.get("document", {})
                        text = doc.get("caption") or doc.get("filename", "[Documento]")
                        subtype = "document"
                        metadata["media_id"] = doc.get("id")
                        metadata["filename"] = doc.get("filename")

                    elif msg_type == "audio":
                        text = "[Audio]"
                        subtype = "audio"
                        metadata["media_id"] = message.get("audio", {}).get("id")

                    elif msg_type == "video":
                        vid = message.get("video", {})
                        text = vid.get("caption", "[Video]")
                        subtype = "video"
                        metadata["media_id"] = vid.get("id")

                    elif msg_type == "location":
                        loc = message.get("location", {})
                        text = f"Ubicación: {loc.get('latitude')}, {loc.get('longitude')}"
                        subtype = "location"
                        metadata["location"] = loc

                    elif msg_type == "contacts":
                        text = "[Contacto compartido]"
                        subtype = "contacts"
                        metadata["contacts"] = message.get("contacts", [])

                    elif msg_type == "sticker":
                        text = "[Sticker]"
                        subtype = "sticker"
                        metadata["media_id"] = message.get("sticker", {}).get("id")

                    elif msg_type == "reaction":
                        reaction = message.get("reaction", {})
                        text = reaction.get("emoji", "")
                        subtype = "reaction"
                        metadata["reacted_message_id"] = reaction.get("message_id")
                        if not text:
                            continue

                    elif msg_type == "button":
                        btn = message.get("button", {})
                        text = btn.get("text", "")
                        subtype = "template_button_reply"
                        metadata["payload"] = btn.get("payload")

                    else:
                        text = f"[{msg_type}]"
                        subtype = msg_type

                    if not text and not nfm_reply:
                        continue

                    result.append(NormalizedMessage(
                        external_id=str(external_id),
                        sender_external_id=str(sender),
                        sender_name=sender_name,
                        text=text or "",
                        message_type=msg_type,
                        message_subtype=subtype,
                        reply_to_external_id=reply_to_ext,
                        interactive_reply=interactive_reply,
                        nfm_reply=nfm_reply,
                        referral=referral_data if isinstance(referral_data, dict) else None,
                        metadata=metadata,
                    ))
        return result

    # Tipos de adjunto de Instagram / Messenger → subtipo que entiende el panel (MessageBubble).
    _ATTACHMENT_KINDS = {"image": "image", "video": "video", "audio": "audio", "file": "document", "sticker": "sticker"}
    _ATTACHMENT_LABELS = {
        "image": "[Imagen]", "video": "[Video]", "audio": "[Audio]", "document": "[Documento]", "sticker": "[Sticker]",
        "share": "[Publicación compartida]", "story_mention": "[Te mencionó en su historia]", "ig_reel": "[Reel compartido]",
        "reel": "[Reel compartido]", "ig_post": "[Publicación compartida]", "ig_story": "[Historia compartida]",
        "location": "[Ubicación]", "fallback": "[Enlace compartido]", "template": "[Plantilla]",
    }

    def _parse_messaging_event(self, event: dict[str, Any], own_id: str) -> list[NormalizedMessage]:
        """Un evento de mensajería de Instagram o Messenger (entry.messaging[]).

        - Ecos (`message.is_echo`): son los mensajes que envía el propio negocio (desde el CRM, la app
          de Instagram o Meta Business Suite). Se descartan siempre: si no, el CRM crearía un chat con
          la cuenta propia y la IA le respondería. También se descarta cualquier evento cuyo remitente
          sea la propia cuenta (entry.id), por si llega un eco sin la marca.
        - Texto, adjuntos (foto, video, audio, archivo, sticker, compartidos), respuestas rápidas y
          postbacks (botón "Empezar", ice breakers, botones) se convierten en mensajes.
        - Lecturas, reacciones y otros eventos se ignoran."""
        sender = str((event.get("sender") or {}).get("id") or "")
        recipient = str((event.get("recipient") or {}).get("id") or "")
        message = event.get("message")
        postback = event.get("postback")
        if not sender:
            return []
        if (isinstance(message, dict) and message.get("is_echo")) or (own_id and sender == own_id) or (recipient and sender == recipient):
            logger.debug("Eco de %s descartado (mensaje enviado por el propio negocio)", self.channel_type)
            return []
        referral = event.get("referral") if isinstance(event.get("referral"), dict) else None
        out: list[NormalizedMessage] = []

        if isinstance(postback, dict):
            payload_value = postback.get("payload")
            title = postback.get("title") or payload_value or "[Botón]"
            mid = postback.get("mid") or f"postback:{sender}:{event.get('timestamp', '')}"
            pb_referral = postback.get("referral") if isinstance(postback.get("referral"), dict) else referral
            out.append(NormalizedMessage(
                external_id=str(mid), sender_external_id=sender, sender_name=sender, text=str(title),
                message_type="text", message_subtype="postback",
                interactive_reply={"id": payload_value, "title": postback.get("title")},
                referral=pb_referral, metadata={"payload": payload_value},
            ))
            return out

        if not isinstance(message, dict) or message.get("is_deleted"):
            return []
        mid = message.get("mid")
        if not mid:
            return []
        reply_to = message.get("reply_to") if isinstance(message.get("reply_to"), dict) else {}
        reply_to_ext = reply_to.get("mid")
        msg_referral = message.get("referral") if isinstance(message.get("referral"), dict) else referral
        text = message.get("text") or ""
        attachments = [a for a in (message.get("attachments") or []) if isinstance(a, dict)]

        if text or not attachments:
            if not text:
                text = "[Mensaje no compatible]" if message.get("is_unsupported") else ""
            if text:
                quick = message.get("quick_reply") if isinstance(message.get("quick_reply"), dict) else None
                metadata: dict[str, Any] = {}
                if quick:
                    metadata["payload"] = quick.get("payload")
                out.append(NormalizedMessage(
                    external_id=str(mid), sender_external_id=sender, sender_name=sender, text=text,
                    message_type="text", message_subtype="quick_reply" if quick else None,
                    reply_to_external_id=reply_to_ext,
                    interactive_reply={"id": quick.get("payload"), "title": text} if quick else None,
                    referral=msg_referral, metadata=metadata,
                ))

        for index, attachment in enumerate(attachments):
            a_type = str(attachment.get("type") or "file")
            payload = attachment.get("payload") if isinstance(attachment.get("payload"), dict) else {}
            url = payload.get("url")
            kind = self._ATTACHMENT_KINDS.get(a_type)
            # Messenger manda los stickers como "image" con payload.sticker_id.
            if a_type == "image" and payload.get("sticker_id"):
                kind = "sticker"
            metadata = {"attachment_type": a_type}
            if kind and url:
                metadata["media_url"] = url
                label = self._ATTACHMENT_LABELS[kind]
                msg_type = kind
            else:
                # Compartidos (publicación, reel, mención en historia...) o adjuntos sin URL: se guardan
                # como texto con el enlace para que el agente pueda abrirlo.
                kind = a_type
                msg_type = "text"
                label = self._ATTACHMENT_LABELS.get(a_type, f"[{a_type}]")
                if url:
                    metadata["url"] = url
                    label = f"{label} {url}"
                if payload.get("title"):
                    label = f"{label} {payload['title']}"
            external_id = str(mid) if index == 0 and not out else f"{mid}#{index}"
            out.append(NormalizedMessage(
                external_id=external_id, sender_external_id=sender, sender_name=sender, text=label,
                message_type=msg_type, message_subtype=kind, reply_to_external_id=reply_to_ext,
                referral=msg_referral, metadata=metadata,
            ))
        return out

    def fetch_sender_name(self, sender_id: str) -> str | None:
        host = self.graph_host or self.settings.meta_graph_url
        url = f"{host}/{self.settings.meta_graph_version}/{sender_id}"
        fields = "name" if self.channel_type == "instagram" else "first_name,last_name,name"
        try:
            response = httpx.get(url, params={"fields": fields}, headers={"Authorization": f"Bearer {self.access_token}"}, timeout=10)
            if response.status_code != 200:
                return None
            data = response.json()
            name = data.get("name")
            if not name:
                first = data.get("first_name", "")
                last = data.get("last_name", "")
                name = f"{first} {last}".strip() or None
            return name
        except Exception:
            logger.debug("Could not fetch sender name for %s", sender_id)
            return None

    def subscribe_waba(self, waba_id: str, callback_url: str | None = None, verify_token: str | None = None) -> dict:
        """Suscribe la app a la WABA. Con `callback_url` + `verify_token` Meta entrega los eventos de ESTA
        cuenta en la URL propia del canal (override por WABA) en vez de la URL única a nivel de app: así,
        con una sola app de Meta para varias empresas, cada número escribe en su propio canal."""
        host = self.graph_host or self.settings.meta_graph_url
        url = f"{host}/{self.settings.meta_graph_version}/{waba_id}/subscribed_apps"
        headers = {"Authorization": f"Bearer {self.access_token}"}
        if callback_url and verify_token:
            response = httpx.post(url, headers=headers, json={"override_callback_uri": callback_url, "verify_token": verify_token}, timeout=30)
        else:
            response = httpx.post(url, headers=headers, timeout=20)
        response.raise_for_status()
        return response.json()

    def check_waba_subscription(self, waba_id: str) -> dict:
        host = self.graph_host or self.settings.meta_graph_url
        url = f"{host}/{self.settings.meta_graph_version}/{waba_id}/subscribed_apps"
        response = httpx.get(url, headers={"Authorization": f"Bearer {self.access_token}"}, timeout=20)
        response.raise_for_status()
        return response.json()

    def _post(self, body: dict[str, Any]) -> str:
        if not self.access_token or not self.account_id:
            raise RuntimeError("El canal no tiene credenciales configuradas")
        host = self.graph_host or self.settings.meta_graph_url
        url = f"{host}/{self.settings.meta_graph_version}/{self.account_id}/messages"
        logger.info("Meta API POST %s payload=%s", url, {k: v for k, v in body.items() if k != "text"})
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                response = httpx.post(url, json=body, headers={"Authorization": f"Bearer {self.access_token}"}, timeout=20)
                break
            except httpx.RemoteProtocolError as exc:
                last_exc = exc
                logger.warning("Meta API attempt %d failed (RemoteProtocolError), retrying…", attempt + 1)
                import time; time.sleep(1)
        else:
            raise last_exc  # type: ignore[misc]
        if response.status_code >= 400:
            logger.error("Meta API %s → %s body=%s", url, response.status_code, response.text[:500])
        response.raise_for_status()
        data = response.json()
        return str(data.get("messages", [{}])[0].get("id") or data.get("message_id"))

    def _is_user_id(self, recipient: str) -> bool:
        return "." in recipient and not recipient.replace("+", "").replace(" ", "").isdigit()

    def send_text(self, recipient_external_id: str, text: str, *, context_message_id: str | None = None) -> str:
        if self.channel_type == "whatsapp":
            body: dict[str, Any] = {"messaging_product": "whatsapp", "recipient_type": "individual", "type": "text", "text": {"body": text}}
            if self._is_user_id(recipient_external_id):
                body["recipient"] = recipient_external_id
            else:
                body["to"] = recipient_external_id
            if context_message_id:
                body["context"] = {"message_id": context_message_id}
            return self._post(body)
        return self._post(self._dm_body(recipient_external_id, {"text": text}))

    def _dm_body(self, recipient: str, message: dict[str, Any]) -> dict[str, Any]:
        """Cuerpo del Send API de Messenger / Instagram. Messenger exige `messaging_type`
        (RESPONSE = respuesta dentro de la ventana de 24 h); la API de Instagram no lo documenta."""
        body: dict[str, Any] = {"recipient": {"id": recipient}, "message": message}
        if self.channel_type == "messenger":
            body["messaging_type"] = "RESPONSE"
        return body

    def send_media(self, recipient_external_id: str, media_url: str, caption: str | None = None) -> str:
        if self.channel_type == "whatsapp":
            image: dict[str, Any] = {"link": media_url}
            if caption: image["caption"] = caption
            body: dict[str, Any] = {"messaging_product": "whatsapp", "recipient_type": "individual", "type": "image", "image": image}
            if self._is_user_id(recipient_external_id):
                body["recipient"] = recipient_external_id
            else:
                body["to"] = recipient_external_id
            return self._post(body)
        return self._post(self._dm_body(recipient_external_id, {"attachment": {"type": "image", "payload": {"url": media_url, "is_reusable": True}}}))

    def send_document(self, recipient_external_id: str, document_url: str, filename: str, *, caption: str | None = None) -> str:
        doc: dict[str, Any] = {"link": document_url, "filename": filename}
        if caption:
            doc["caption"] = caption
        return self._post(self._wa_body(recipient_external_id, "document", doc))

    def _wa_body(self, recipient: str, msg_type: str, content: dict[str, Any]) -> dict[str, Any]:
        body: dict[str, Any] = {"messaging_product": "whatsapp", "recipient_type": "individual", "type": msg_type, msg_type: content}
        if self._is_user_id(recipient):
            body["recipient"] = recipient
        else:
            body["to"] = recipient
        return body

    def send_interactive_buttons(self, recipient: str, body_text: str, buttons: list[dict[str, str]], *, header: str | None = None, footer: str | None = None) -> str:
        interactive: dict[str, Any] = {
            "type": "button",
            "body": {"text": body_text},
            "action": {"buttons": [{"type": "reply", "reply": {"id": b["id"], "title": b["title"][:20]}} for b in buttons[:3]]},
        }
        if header:
            interactive["header"] = {"type": "text", "text": header}
        if footer:
            interactive["footer"] = {"text": footer}
        return self._post(self._wa_body(recipient, "interactive", interactive))

    def send_interactive_list(self, recipient: str, body_text: str, button_text: str, sections: list[dict[str, Any]], *, header: str | None = None, footer: str | None = None) -> str:
        interactive: dict[str, Any] = {
            "type": "list",
            "body": {"text": body_text},
            "action": {"button": button_text[:20], "sections": sections},
        }
        if header:
            interactive["header"] = {"type": "text", "text": header}
        if footer:
            interactive["footer"] = {"text": footer}
        return self._post(self._wa_body(recipient, "interactive", interactive))

    def send_interactive_cta_url(self, recipient: str, body_text: str, display_text: str, url: str, *, header: str | None = None, footer: str | None = None) -> str:
        interactive: dict[str, Any] = {
            "type": "cta_url",
            "body": {"text": body_text},
            "action": {"name": "cta_url", "parameters": {"display_text": display_text, "url": url}},
        }
        if header:
            interactive["header"] = {"type": "text", "text": header}
        if footer:
            interactive["footer"] = {"text": footer}
        return self._post(self._wa_body(recipient, "interactive", interactive))

    def send_interactive_flow(self, recipient: str, body_text: str, flow_id: str, flow_cta: str, *, flow_token: str = "unused", screen: str | None = None, data: dict | None = None, header: str | None = None, footer: str | None = None, mode: str = "published") -> str:
        params: dict[str, Any] = {"flow_message_version": "3", "flow_id": flow_id, "flow_cta": flow_cta, "flow_token": flow_token}
        if mode == "draft":
            params["mode"] = "draft"
        if screen:
            params["flow_action"] = "navigate"
            params["flow_action_payload"] = {"screen": screen}
            if data:
                params["flow_action_payload"]["data"] = data
        interactive: dict[str, Any] = {
            "type": "flow",
            "body": {"text": body_text},
            "action": {"name": "flow", "parameters": params},
        }
        if header:
            interactive["header"] = {"type": "text", "text": header}
        if footer:
            interactive["footer"] = {"text": footer}
        return self._post(self._wa_body(recipient, "interactive", interactive))

    def send_template(self, recipient: str, template_name: str, language: str = "es", *, components: list[dict[str, Any]] | None = None) -> str:
        template: dict[str, Any] = {"name": template_name, "language": {"code": language}}
        if components:
            template["components"] = components
        return self._post(self._wa_body(recipient, "template", template))

    def download_media(self, media_id: str) -> tuple[bytes, str]:
        """Devuelve (bytes, content_type) de un medio.

        - WhatsApp: `media_id` es el ID de Meta; se pide la URL a Graph y se descarga con el token.
        - Instagram / Messenger: el adjunto llega con una URL temporal de la CDN de Meta; al recibirlo
          se guarda en uploads y aquí llega como `local:<ruta>`. Si no se pudo guardar, llega la URL."""
        if media_id.startswith(LOCAL_MEDIA_PREFIX):
            rel = media_id[len(LOCAL_MEDIA_PREFIX):]
            path = (UPLOAD_DIR / rel).resolve()
            if UPLOAD_DIR.resolve() not in path.parents or not path.is_file():
                raise RuntimeError("Archivo de medio no encontrado")
            meta_path = path.with_name(path.name + ".type")
            content_type = meta_path.read_text().strip() if meta_path.is_file() else "application/octet-stream"
            return path.read_bytes(), content_type
        if media_id.startswith("https://"):
            if not is_meta_cdn_url(media_id):
                raise RuntimeError("URL de medio no permitida")
            resp = httpx.get(media_id, timeout=30, follow_redirects=True)
            resp.raise_for_status()
            return resp.content, resp.headers.get("content-type", "application/octet-stream")
        if not self.access_token:
            raise RuntimeError("No access token configured")
        host = self.graph_host or self.settings.meta_graph_url
        headers = {"Authorization": f"Bearer {self.access_token}"}
        meta_url = f"{host}/{self.settings.meta_graph_version}/{media_id}"
        resp = httpx.get(meta_url, headers=headers, timeout=10)
        resp.raise_for_status()
        download_url = resp.json().get("url")
        if not download_url:
            raise RuntimeError(f"No download URL for media {media_id}")
        media_resp = httpx.get(download_url, headers=headers, timeout=30, follow_redirects=True)
        media_resp.raise_for_status()
        content_type = media_resp.headers.get("content-type", "application/octet-stream")
        return media_resp.content, content_type

    def send_typing(self, recipient_external_id: str, message_id: str | None = None) -> None:
        """Indicador de "escribiendo...". Nunca lanza.

        - WhatsApp: se marca como leído el mensaje recibido `message_id` con `typing_indicator`
          (no existe un indicador sin message_id). Sin message_id no se envía nada.
        - Instagram / Messenger: `sender_action: typing_on`, en una solicitud aparte del mensaje."""
        if not self.access_token or not self.account_id:
            return
        if self.channel_type == "whatsapp":
            if not message_id:
                return
            body: dict[str, Any] = {
                "messaging_product": "whatsapp",
                "status": "read",
                "message_id": message_id,
                "typing_indicator": {"type": "text"},
            }
        else:
            body = {"recipient": {"id": recipient_external_id}, "sender_action": "typing_on"}
        host = self.graph_host or self.settings.meta_graph_url
        url = f"{host}/{self.settings.meta_graph_version}/{self.account_id}/messages"
        try:
            httpx.post(url, json=body, headers={"Authorization": f"Bearer {self.access_token}"}, timeout=5)
        except Exception:
            pass


    # ── Verificación al guardar el canal ────────────────────────────────────────────────

    def _graph(self, method: str, path: str, action: str, **kwargs: Any) -> dict[str, Any]:
        host = self.graph_host or self.settings.meta_graph_url
        url = f"{host}/{self.settings.meta_graph_version}/{path.lstrip('/')}"
        try:
            response = httpx.request(method, url, headers={"Authorization": f"Bearer {self.access_token}"}, timeout=20, **kwargs)
        except httpx.HTTPError as exc:
            raise MetaApiError(f"{action}: no se pudo conectar con Meta ({exc.__class__.__name__}). Revisa la conexión a internet del servidor.") from exc
        if response.status_code >= 400:
            raise meta_error(response, action)
        try:
            return response.json()
        except ValueError:
            return {}

    def verify_credentials(self) -> dict[str, Any]:
        """Llamada barata a Graph que comprueba que el token sirve para la cuenta indicada."""
        if not self.access_token:
            raise MetaApiError("Falta el token de acceso.")
        if self.channel_type == "whatsapp":
            return self._graph("GET", self.account_id, "No se pudo verificar el número de WhatsApp", params={"fields": "display_phone_number,verified_name"})
        if self.channel_type == "instagram":
            data = self._graph("GET", "me", "No se pudo verificar el token de Instagram", params={"fields": "user_id,username"})
            ids = {str(data.get("user_id") or ""), str(data.get("id") or "")} - {""}
            if self.account_id and ids and self.account_id not in ids:
                raise MetaApiError(
                    f"El token es de la cuenta @{data.get('username', '?')}, cuyo ID es {data.get('user_id') or data.get('id')}, "
                    f"pero escribiste el ID {self.account_id}. Pega el ID de esa cuenta o el token de la cuenta correcta."
                )
            return data
        return self._graph("GET", self.account_id, "No se pudo verificar la página de Facebook", params={"fields": "id,name"})

    def subscribe_instagram(self) -> dict[str, Any]:
        """Suscribe la cuenta de Instagram (inicio de sesión de Instagram) a los webhooks de mensajes."""
        return self._graph("POST", "me/subscribed_apps", "No se pudo suscribir la cuenta de Instagram a los mensajes",
                           params={"subscribed_fields": "messages,messaging_postbacks"})

    def subscribe_page(self) -> dict[str, Any]:
        """Suscribe la página de Facebook a los webhooks de Messenger (requiere token de la página)."""
        return self._graph("POST", f"{self.account_id}/subscribed_apps", "No se pudo suscribir la página a los mensajes de Messenger",
                           params={"subscribed_fields": "messages,messaging_postbacks"})

    def register_phone(self, pin: str) -> dict[str, Any]:
        """Registra el número en la Cloud API con el PIN de verificación en dos pasos.
        Si el número ya estaba registrado no es un error."""
        try:
            return self._graph("POST", f"{self.account_id}/register", "No se pudo registrar el número de WhatsApp",
                               json={"messaging_product": "whatsapp", "pin": pin})
        except MetaApiError as exc:
            if "already registered" in (exc.meta_message or "").lower() or "ya está registrado" in (exc.meta_message or "").lower():
                return {"success": True, "already_registered": True}
            raise


class WhatsAppAdapter(MetaAdapter):
    def __init__(self, access_token: str, account_id: str, app_secret: str | None = None): super().__init__("whatsapp", access_token, account_id, app_secret)


class InstagramAdapter(MetaAdapter):
    graph_host = "https://graph.instagram.com"

    def __init__(self, access_token: str, account_id: str, app_secret: str | None = None): super().__init__("instagram", access_token, account_id, app_secret)


class MessengerAdapter(MetaAdapter):
    def __init__(self, access_token: str, account_id: str, app_secret: str | None = None): super().__init__("messenger", access_token, account_id, app_secret)

