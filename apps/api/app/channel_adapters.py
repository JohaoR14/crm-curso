from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any
from datetime import datetime, timezone
import hashlib
import hmac
import json
import logging
import httpx
from .config import get_settings

logger = logging.getLogger(__name__)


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
            events = entry.get("messaging", []) + entry.get("changes", [])
            for event in events:
                value = event.get("value", {})
                messages_list = value.get("messages", [])
                messaging_events = [event.get("message")] if event.get("message") else messages_list
                contacts = value.get("contacts") or [{}]
                profile = contacts[0].get("profile") or {}

                for message in messaging_events:
                    if not isinstance(message, dict):
                        continue

                    sender = (
                        event.get("sender", {}).get("id")
                        or event.get("from", {}).get("id")
                        or message.get("from")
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
        return self._post({"recipient": {"id": recipient_external_id}, "message": {"text": text}})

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
        return self._post({"recipient": {"id": recipient_external_id}, "message": {"attachment": {"type": "image", "payload": {"url": media_url, "is_reusable": True}}}})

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
        """Download media from Meta Graph API. Returns (binary_data, content_type)."""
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

    def send_typing(self, recipient_external_id: str) -> None:
        """Send a typing indicator (WhatsApp only)."""
        if self.channel_type != "whatsapp":
            return
        if not self.access_token or not self.account_id:
            return
        body: dict[str, Any] = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": recipient_external_id,
            "status": "typing",
        }
        host = self.graph_host or self.settings.meta_graph_url
        url = f"{host}/{self.settings.meta_graph_version}/{self.account_id}/messages"
        try:
            httpx.post(url, json=body, headers={"Authorization": f"Bearer {self.access_token}"}, timeout=5)
        except Exception:
            pass


class WhatsAppAdapter(MetaAdapter):
    def __init__(self, access_token: str, account_id: str, app_secret: str | None = None): super().__init__("whatsapp", access_token, account_id, app_secret)


class InstagramAdapter(MetaAdapter):
    graph_host = "https://graph.instagram.com"

    def __init__(self, access_token: str, account_id: str, app_secret: str | None = None): super().__init__("instagram", access_token, account_id, app_secret)


class MessengerAdapter(MetaAdapter):
    def __init__(self, access_token: str, account_id: str, app_secret: str | None = None): super().__init__("messenger", access_token, account_id, app_secret)

