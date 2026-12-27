"""Instagram y Messenger: ecos, adjuntos, postbacks, verificación al guardar y renovación del token.

Los payloads siguen los ejemplos de la documentación de Meta:
- https://developers.facebook.com/documentation/instagram-platform/webhooks/examples
- https://developers.facebook.com/docs/messenger-platform/reference/webhook-events/messages
"""
import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.channel_adapters import InstagramAdapter, MessengerAdapter, MetaApiError, WhatsAppAdapter
from app.db import Base
from app.models import Channel, Conversation, Message, Tenant
from app.secrets import decrypt_credentials, encrypt_credentials

IG_ID = "17841400000000001"      # cuenta profesional del negocio (entry.id)
IGSID = "1234567890123456"       # cliente
CDN = "https://lookaside.fbsbx.com/ig_messaging_cdn/?asset_id=987&signature=abc"


def ig_payload(*events):
    return {"object": "instagram", "entry": [{"time": 1735000000000, "id": IG_ID, "messaging": list(events)}]}


def ig_event(message=None, postback=None, sender=IGSID, recipient=IG_ID):
    ev = {"sender": {"id": sender}, "recipient": {"id": recipient}, "timestamp": 1735000000000}
    if message is not None:
        ev["message"] = message
    if postback is not None:
        ev["postback"] = postback
    return ev


def ig():
    return InstagramAdapter("IGAA-token", IG_ID, "secret")


# ── 1. Ecos ─────────────────────────────────────────────────────────────────────

def test_instagram_echo_is_discarded():
    echo = ig_event({"mid": "m_echo", "text": "Hola, ¿en qué te ayudo?", "is_echo": True}, sender=IG_ID, recipient=IGSID)
    assert ig().parse_incoming(ig_payload(echo)) == []


def test_event_from_own_account_without_echo_flag_is_discarded():
    own = ig_event({"mid": "m_own", "text": "hola"}, sender=IG_ID, recipient=IGSID)
    assert ig().parse_incoming(ig_payload(own)) == []


def test_messenger_echo_is_discarded():
    payload = {"object": "page", "entry": [{"id": "PAGE1", "time": 1, "messaging": [
        {"sender": {"id": "PAGE1"}, "recipient": {"id": "PSID1"}, "timestamp": 1,
         "message": {"is_echo": True, "app_id": 1517776481860111, "mid": "m_x", "text": "hola"}}]}]}
    assert MessengerAdapter("tok", "PAGE1").parse_incoming(payload) == []


# ── 2. Texto, adjuntos, postbacks ───────────────────────────────────────────────

def test_instagram_text_message():
    [msg] = ig().parse_incoming(ig_payload(ig_event({"mid": "m_1", "text": "Hola"})))
    assert (msg.external_id, msg.sender_external_id, msg.text, msg.message_subtype) == ("m_1", IGSID, "Hola", None)


@pytest.mark.parametrize("att_type,subtype,label", [
    ("image", "image", "[Imagen]"),
    ("video", "video", "[Video]"),
    ("audio", "audio", "[Audio]"),
    ("file", "document", "[Documento]"),
])
def test_instagram_media_attachments(att_type, subtype, label):
    ev = ig_event({"mid": "m_2", "attachments": [{"type": att_type, "payload": {"url": CDN}}]})
    [msg] = ig().parse_incoming(ig_payload(ev))
    assert msg.message_subtype == subtype and msg.message_type == subtype
    assert msg.text == label and msg.metadata["media_url"] == CDN and msg.external_id == "m_2"


def test_shared_story_mention_becomes_text_with_link():
    ev = ig_event({"mid": "m_3", "attachments": [{"type": "story_mention", "payload": {"url": CDN}}]})
    [msg] = ig().parse_incoming(ig_payload(ev))
    assert msg.message_type == "text" and msg.message_subtype == "story_mention" and CDN in msg.text


def test_multiple_attachments_get_unique_ids():
    ev = ig_event({"mid": "m_4", "attachments": [{"type": "image", "payload": {"url": CDN}}, {"type": "image", "payload": {"url": CDN + "2"}}]})
    msgs = ig().parse_incoming(ig_payload(ev))
    assert [m.external_id for m in msgs] == ["m_4", "m_4#1"]


def test_messenger_sticker_and_quick_reply():
    payload = {"object": "page", "entry": [{"id": "PAGE1", "time": 1, "messaging": [
        {"sender": {"id": "PSID1"}, "recipient": {"id": "PAGE1"}, "timestamp": 1,
         "message": {"mid": "m_s", "attachments": [{"type": "image", "payload": {"url": "https://scontent.xx.fbcdn.net/s.png", "sticker_id": 369239263222822}}]}},
        {"sender": {"id": "PSID1"}, "recipient": {"id": "PAGE1"}, "timestamp": 2,
         "message": {"mid": "m_q", "text": "Rojo", "quick_reply": {"payload": "COLOR_RED"}}},
    ]}]}
    sticker, quick = MessengerAdapter("tok", "PAGE1").parse_incoming(payload)
    assert sticker.message_subtype == "sticker"
    assert quick.text == "Rojo" and quick.message_subtype == "quick_reply" and quick.metadata["payload"] == "COLOR_RED"


def test_postback_get_started():
    ev = ig_event(postback={"mid": "m_pb", "title": "Empezar", "payload": "GET_STARTED"})
    [msg] = ig().parse_incoming(ig_payload(ev))
    assert msg.text == "Empezar" and msg.message_subtype == "postback" and msg.metadata["payload"] == "GET_STARTED"


def test_dashboard_test_payload_inside_changes():
    payload = {"object": "instagram", "entry": [{"id": "0", "time": 1, "changes": [{"field": "messages", "value": {
        "sender": {"id": "12334"}, "recipient": {"id": "23245"}, "timestamp": "1527459824",
        "message": {"mid": "random_mid", "text": "random_text"}}}]}]}
    [msg] = ig().parse_incoming(payload)
    assert msg.text == "random_text" and msg.sender_external_id == "12334"


def test_whatsapp_parsing_unchanged():
    payload = {"entry": [{"id": "WABA", "changes": [{"value": {"metadata": {"phone_number_id": "PN"},
        "contacts": [{"wa_id": "519", "profile": {"name": "Ana"}}],
        "messages": [{"from": "519", "id": "wamid.1", "type": "image", "image": {"id": "MEDIA1", "mime_type": "image/jpeg"}}]}}]}]}
    [msg] = WhatsAppAdapter("tok", "PN").parse_incoming(payload)
    assert msg.sender_name == "Ana" and msg.message_subtype == "image" and msg.metadata["media_id"] == "MEDIA1"


# ── 2b. Integración: guardar el medio y transcribir el audio ────────────────────

@pytest.fixture
def ig_db(monkeypatch, tmp_path):
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    session = Session()
    tenant = Tenant(name="T")
    session.add(tenant)
    session.flush()
    channel = Channel(tenant_id=tenant.id, type="instagram", display_name="IG",
                      credentials_encrypted=encrypt_credentials({"access_token": "IGAA", "page_id": IG_ID, "app_secret": "s"}))
    session.add(channel)
    session.commit()

    def fake_get_db():
        yield Session()

    import app.services.conversations as conv
    import app.channel_adapters as ca
    monkeypatch.setattr(conv, "get_db", fake_get_db)
    monkeypatch.setattr(conv, "publish_threadsafe", lambda *a, **k: None)
    monkeypatch.setattr(ca, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr("app.services.inbound_media.UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(ca.MetaAdapter, "fetch_sender_name", lambda self, sid: "Cliente IG")
    ai_calls = []
    monkeypatch.setattr("app.services.ai_responder.process_ai_response", lambda cid: ai_calls.append(cid))
    return Session, channel, ai_calls


class _FakeStream:
    def __init__(self, body: bytes, content_type: str):
        self.body, self.headers = body, {"content-type": content_type}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def raise_for_status(self):
        pass

    def iter_bytes(self):
        yield self.body


def test_instagram_audio_is_stored_and_transcribed(ig_db, monkeypatch):
    Session, channel, _ = ig_db
    monkeypatch.setattr("app.services.inbound_media.httpx.stream", lambda method, url, **k: _FakeStream(b"AUDIO", "audio/mp4"))
    seen = {}

    def fake_transcribe(data, content_type, tenant_id=None):
        seen["data"], seen["ct"] = data, content_type
        return "quiero una cocina"
    monkeypatch.setattr("app.services.transcription.transcribe_audio", fake_transcribe)

    from app.services.conversations import process_webhook
    ev = ig_event({"mid": "m_audio", "attachments": [{"type": "audio", "payload": {"url": CDN}}]})
    process_webhook(channel.id, ig_payload(ev))

    db = Session()
    msg = db.scalar(select(Message).where(Message.external_id == "m_audio"))
    assert msg.message_subtype == "audio" and msg.content == "quiero una cocina"
    meta = json.loads(msg.metadata_json)
    assert meta["media_id"].startswith("local:inbound/") and meta["transcribed"] is True
    assert seen == {"data": b"AUDIO", "ct": "audio/mp4"}
    # El panel lo pide por /api/conversations/media/{id} → download_media lee el archivo local
    data, ct = InstagramAdapter("x", IG_ID).download_media(meta["media_id"])
    assert (data, ct) == (b"AUDIO", "audio/mp4")


def test_echo_does_not_create_conversation_nor_call_ai(ig_db):
    Session, channel, ai_calls = ig_db
    from app.services.conversations import process_webhook
    echo = ig_event({"mid": "m_e", "text": "respuesta del negocio", "is_echo": True}, sender=IG_ID, recipient=IGSID)
    process_webhook(channel.id, ig_payload(echo))
    db = Session()
    assert db.scalar(select(Conversation).where(Conversation.channel_id == channel.id)) is None
    assert ai_calls == []


def test_download_media_rejects_paths_outside_uploads(ig_db):
    with pytest.raises(RuntimeError):
        InstagramAdapter("x", IG_ID).download_media("local:../../etc/passwd")
    with pytest.raises(RuntimeError):
        InstagramAdapter("x", IG_ID).download_media("https://evil.example.com/x.png")


# ── Envío: messaging_type y typing ──────────────────────────────────────────────

class _Resp:
    def __init__(self, status=200, data=None):
        self.status_code, self._data, self.text = status, data or {}, json.dumps(data or {})

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("err", request=httpx.Request("GET", "https://x"), response=self)


def test_messenger_send_includes_messaging_type(monkeypatch):
    calls = []
    monkeypatch.setattr("app.channel_adapters.httpx.post", lambda url, json=None, **k: calls.append((url, json)) or _Resp(data={"message_id": "m_out"}))
    assert MessengerAdapter("tok", "PAGE1").send_text("PSID1", "hola") == "m_out"
    assert calls[0][1] == {"recipient": {"id": "PSID1"}, "message": {"text": "hola"}, "messaging_type": "RESPONSE"}
    InstagramAdapter("tok", IG_ID).send_text(IGSID, "hola")
    assert "messaging_type" not in calls[1][1] and calls[1][0].startswith("https://graph.instagram.com/")


def test_typing_indicator_formats(monkeypatch):
    calls = []
    monkeypatch.setattr("app.channel_adapters.httpx.post", lambda url, json=None, **k: calls.append(json) or _Resp())
    MessengerAdapter("tok", "PAGE1").send_typing("PSID1")
    WhatsAppAdapter("tok", "PN").send_typing("519", message_id="wamid.1")
    WhatsAppAdapter("tok", "PN").send_typing("519")  # sin message_id no hay indicador en WhatsApp
    assert calls == [
        {"recipient": {"id": "PSID1"}, "sender_action": "typing_on"},
        {"messaging_product": "whatsapp", "status": "read", "message_id": "wamid.1", "typing_indicator": {"type": "text"}},
    ]


# ── 6, 7, 8. Guardar conexión: verificar, suscribir, registrar ──────────────────

def _put(client, token, channel_id, body):
    return client.put(f"/api/settings/channels/{channel_id}", headers={"Authorization": f"Bearer {token}"}, json=body)


def _graph_mock(monkeypatch, routes):
    """routes: {(METHOD, path_suffix): _Resp}. Registra cada llamada."""
    calls = []

    def fake_request(method, url, **kwargs):
        calls.append((method, url, kwargs))
        for (m, suffix), resp in routes.items():
            if m == method and url.split("?")[0].endswith(suffix):
                return resp
        return _Resp(404, {"error": {"code": 100, "message": "Unknown path"}})
    monkeypatch.setattr("app.channel_adapters.httpx.request", fake_request)
    monkeypatch.setattr("app.channel_adapters.httpx.post", lambda url, **k: fake_request("POST", url, **k))
    return calls


def test_save_whatsapp_rejects_invalid_token(two_tenants, monkeypatch):
    client, a, _ = two_tenants
    _graph_mock(monkeypatch, {("GET", "/111"): _Resp(400, {"error": {"code": 190, "message": "Invalid OAuth access token"}})})
    r = _put(client, a["token"], a["channel"].id, {"phone_number_id": "111", "waba_id": "222", "access_token": "bad", "app_secret": "s"})
    assert r.status_code == 422 and "token no es válido" in r.json()["detail"]
    assert decrypt_credentials(a["channel"].credentials_encrypted or encrypt_credentials({})).get("access_token") != "bad"


def test_save_whatsapp_registers_number_and_subscribes(two_tenants, monkeypatch):
    client, a, _ = two_tenants
    calls = _graph_mock(monkeypatch, {
        ("GET", "/111"): _Resp(data={"display_phone_number": "+51 999", "id": "111"}),
        ("POST", "/111/register"): _Resp(data={"success": True}),
        ("POST", "/222/subscribed_apps"): _Resp(data={"success": True}),
    })
    r = _put(client, a["token"], a["channel"].id, {"phone_number_id": "111", "waba_id": "222", "access_token": "ok", "app_secret": "s", "two_step_pin": "123456"})
    assert r.status_code == 200 and r.json()["status"] == "active"
    register = [c for c in calls if c[1].endswith("/111/register")][0]
    assert register[2]["json"] == {"messaging_product": "whatsapp", "pin": "123456"}


def test_save_whatsapp_fails_if_waba_subscription_fails(two_tenants, monkeypatch):
    client, a, _ = two_tenants
    _graph_mock(monkeypatch, {
        ("GET", "/111"): _Resp(data={"id": "111"}),
        ("POST", "/222/subscribed_apps"): _Resp(403, {"error": {"code": 200, "message": "Permissions error"}}),
    })
    r = _put(client, a["token"], a["channel"].id, {"phone_number_id": "111", "waba_id": "222", "access_token": "ok", "app_secret": "s"})
    assert r.status_code == 422 and "WABA" in r.json()["detail"]


def test_save_requires_app_secret(two_tenants, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "meta_app_secret", "")
    client, a, _ = two_tenants
    r = _put(client, a["token"], a["channel"].id, {"phone_number_id": "111", "waba_id": "222", "access_token": "ok"})
    assert r.status_code == 422 and "Clave secreta" in r.json()["detail"]


def _new_channel(client, token, ctype):
    r = client.post("/api/settings/channels", headers={"Authorization": f"Bearer {token}"}, json={"type": ctype, "display_name": ctype})
    return r.json()["id"]


def test_save_instagram_subscribes_and_learns_expiry(two_tenants, monkeypatch):
    client, a, _ = two_tenants
    cid = _new_channel(client, a["token"], "instagram")
    calls = _graph_mock(monkeypatch, {
        ("GET", "/me"): _Resp(data={"user_id": IG_ID, "username": "cocinas", "id": "999"}),
        ("POST", "/me/subscribed_apps"): _Resp(data={"success": True}),
    })
    monkeypatch.setattr("app.services.instagram_token.httpx.get", lambda url, **k: _Resp(data={"access_token": "IGAA-new", "token_type": "bearer", "expires_in": 5183944}))
    r = _put(client, a["token"], cid, {"page_id": IG_ID, "access_token": "IGAA-old", "app_secret": "ig-secret"})
    assert r.status_code == 200, r.text
    assert r.json()["token_expires_at"]
    sub = [c for c in calls if c[1].endswith("/me/subscribed_apps")][0]
    assert sub[1].startswith("https://graph.instagram.com/") and sub[2]["params"]["subscribed_fields"] == "messages,messaging_postbacks"


def test_save_instagram_rejects_wrong_account_id(two_tenants, monkeypatch):
    client, a, _ = two_tenants
    cid = _new_channel(client, a["token"], "instagram")
    _graph_mock(monkeypatch, {("GET", "/me"): _Resp(data={"user_id": IG_ID, "username": "cocinas", "id": "999"})})
    r = _put(client, a["token"], cid, {"page_id": "123", "access_token": "IGAA", "app_secret": "s"})
    assert r.status_code == 422 and IG_ID in r.json()["detail"]


def test_save_messenger_subscribes_page(two_tenants, monkeypatch):
    client, a, _ = two_tenants
    cid = _new_channel(client, a["token"], "messenger")
    calls = _graph_mock(monkeypatch, {
        ("GET", "/PAGE1"): _Resp(data={"id": "PAGE1", "name": "Mi página"}),
        ("POST", "/PAGE1/subscribed_apps"): _Resp(data={"success": True}),
    })
    r = _put(client, a["token"], cid, {"page_id": "PAGE1", "access_token": "EAAP", "app_secret": "s"})
    assert r.status_code == 200
    sub = [c for c in calls if c[1].endswith("/PAGE1/subscribed_apps")][0]
    assert sub[2]["params"]["subscribed_fields"] == "messages,messaging_postbacks"


def test_register_already_registered_is_not_error(monkeypatch):
    _graph_mock(monkeypatch, {("POST", "/PN/register"): _Resp(400, {"error": {"code": 100, "message": "Phone number is already registered"}})})
    assert WhatsAppAdapter("tok", "PN").register_phone("123456")["already_registered"] is True
    _graph_mock(monkeypatch, {("POST", "/PN/register"): _Resp(400, {"error": {"code": 133005, "message": "Two step verification PIN Mismatch"}})})
    with pytest.raises(MetaApiError):
        WhatsAppAdapter("tok", "PN").register_phone("000000")


# ── 3. Renovación del token de Instagram ───────────────────────────────────────

def _ig_channel(session, tenant_id, **creds):
    ch = Channel(tenant_id=tenant_id, type="instagram", display_name="IG", credentials_encrypted=encrypt_credentials({"access_token": "IGAA-old", "page_id": IG_ID, **creds}))
    session.add(ch)
    session.commit()
    return ch


def test_refresh_expiring_tokens(db_session, monkeypatch):
    from app.services.instagram_token import refresh_expiring_tokens
    now = datetime.now(timezone.utc)
    tenant = Tenant(name="T")
    db_session.add(tenant)
    db_session.flush()
    soon = _ig_channel(db_session, tenant.id, token_expires_at=(now + timedelta(days=5)).isoformat())
    far = _ig_channel(db_session, tenant.id, token_expires_at=(now + timedelta(days=50)).isoformat())
    unknown_old = _ig_channel(db_session, tenant.id, token_saved_at=(now - timedelta(days=2)).isoformat())
    unknown_new = _ig_channel(db_session, tenant.id, token_saved_at=(now - timedelta(hours=2)).isoformat())
    expired = _ig_channel(db_session, tenant.id, token_expires_at=(now - timedelta(days=1)).isoformat())
    legacy = _ig_channel(db_session, tenant.id)  # sin datos de vencimiento

    requested = []

    def fake_get(url, params=None, **k):
        requested.append(params["access_token"])
        assert url == "https://graph.instagram.com/refresh_access_token" and params["grant_type"] == "ig_refresh_token"
        return _Resp(data={"access_token": "IGAA-new", "token_type": "bearer", "expires_in": 5183944})
    monkeypatch.setattr("app.services.instagram_token.httpx.get", fake_get)

    assert refresh_expiring_tokens(db_session) == 3
    for ch in (soon, unknown_old, legacy):
        creds = decrypt_credentials(ch.credentials_encrypted)
        assert creds["access_token"] == "IGAA-new" and creds["page_id"] == IG_ID
        assert datetime.fromisoformat(creds["token_expires_at"]) > now + timedelta(days=59)
    for ch in (far, unknown_new, expired):
        assert decrypt_credentials(ch.credentials_encrypted)["access_token"] == "IGAA-old"


def test_refresh_errors_are_logged_not_raised(db_session, monkeypatch, caplog):
    from app.services.instagram_token import refresh_expiring_tokens
    tenant = Tenant(name="T")
    db_session.add(tenant)
    db_session.flush()
    ch = _ig_channel(db_session, tenant.id)
    monkeypatch.setattr("app.services.instagram_token.httpx.get", lambda url, **k: _Resp(400, {"error": {"code": 190, "message": "Session has expired"}}))
    assert refresh_expiring_tokens(db_session) == 0
    assert decrypt_credentials(ch.credentials_encrypted)["access_token"] == "IGAA-old"
    assert "No se pudo renovar" in caplog.text
