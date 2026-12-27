"""Pruebas de aislamiento multi-empresa.

Cada test usa dos empresas (A y B) con datos completos.
El objetivo es demostrar que A nunca puede ver ni modificar datos de B, y viceversa.
"""
import json
import pytest


# ── 1. Structural: all mapped models have tenant_id ──

CHILD_TABLES = {"conversation_flow_nodes", "conversation_flow_edges", "flow_execution_logs", "tenants"}


def test_all_models_have_tenant_id():
    """Every mapped table must have tenant_id or be in the explicit child list."""
    from app.db import Base
    for table_name, table in Base.metadata.tables.items():
        if table_name in CHILD_TABLES:
            continue
        cols = {c.name for c in table.columns}
        assert "tenant_id" in cols, f"Table '{table_name}' lacks tenant_id and is not in CHILD_TABLES"


# ── 2. Cross-tenant access to list endpoints returns no foreign data ──

def test_list_conversations_isolated(two_tenants):
    client, a, b = two_tenants
    resp = client.get("/api/conversations", headers={"Authorization": f"Bearer {a['token']}"})
    assert resp.status_code == 200
    ids = {c["id"] for c in resp.json()}
    assert a["conversation"].id in ids
    assert b["conversation"].id not in ids


def test_list_contacts_isolated(two_tenants):
    client, a, b = two_tenants
    resp = client.get("/api/crm/contacts", headers={"Authorization": f"Bearer {a['token']}"})
    assert resp.status_code == 200
    data = resp.json()
    items = data if isinstance(data, list) else data.get("items", data.get("contacts", []))
    ids = {c["id"] for c in items}
    assert b["contact"].id not in ids


# ── 3. Cross-tenant access to detail endpoints returns 404 ──

def test_get_conversation_cross_tenant(two_tenants):
    client, a, b = two_tenants
    resp = client.get(f"/api/conversations/{b['conversation'].id}/messages", headers={"Authorization": f"Bearer {a['token']}"})
    assert resp.status_code in (403, 404)


def test_get_contact_cross_tenant(two_tenants):
    client, a, b = two_tenants
    resp = client.get(f"/api/crm/contacts/{b['contact'].id}", headers={"Authorization": f"Bearer {a['token']}"})
    assert resp.status_code in (403, 404)


# ── 4. IDs in body: cross-tenant tag_id, user_id, reply_to_id ──

def test_bulk_tag_cross_tenant(two_tenants):
    """Using B's tag_id with A's token should fail."""
    client, a, b = two_tenants
    resp = client.post(
        "/api/crm/contacts/bulk",
        json={"ids": [a["contact"].id], "action": "add_tag", "tag_id": b["tag"].id},
        headers={"Authorization": f"Bearer {a['token']}"},
    )
    assert resp.status_code in (404, 422)


def test_bulk_assign_user_cross_tenant(two_tenants):
    """Using B's user_id with A's token should fail."""
    client, a, b = two_tenants
    resp = client.post(
        "/api/crm/contacts/bulk",
        json={"ids": [a["contact"].id], "action": "assign_user", "user_id": b["owner"].id},
        headers={"Authorization": f"Bearer {a['token']}"},
    )
    assert resp.status_code in (404, 422)


def test_assign_conversation_cross_tenant(two_tenants):
    """Assigning B's user to A's conversation should fail."""
    client, a, b = two_tenants
    resp = client.patch(
        f"/api/conversations/{a['conversation'].id}",
        json={"assigned_user_id": b["owner"].id},
        headers={"Authorization": f"Bearer {a['token']}"},
    )
    assert resp.status_code in (404, 422)


# ── 7. Suspended tenant ──

def test_suspended_tenant_rejected(two_tenants):
    """A suspended tenant's token should be rejected."""
    client, a, b = two_tenants
    # Suspend tenant B
    b["tenant"].is_active = False
    resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {b['token']}"})
    assert resp.status_code == 403
    # Restore
    b["tenant"].is_active = True


# ── 8. Auth /me returns new fields ──

def test_me_returns_tenant_fields(two_tenants):
    client, a, b = two_tenants
    resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {a['token']}"})
    assert resp.status_code == 200
    data = resp.json()
    assert "modules" in data["tenant"]
    assert "allowed_node_types" in data["tenant"]
    assert "business_type" not in data["tenant"]
    assert "is_superadmin" not in data
    assert isinstance(data["tenant"]["modules"], list)


# ── 11. Credenciales de Meta por canal (cada empresa con su propia app) ──

def _set_channel_creds(channel, **creds):
    from sqlalchemy.orm import object_session
    from app.secrets import encrypt_credentials
    channel.credentials_encrypted = encrypt_credentials({"access_token": "t", "phone_number_id": "1", **creds})
    object_session(channel).commit()


def _sign(secret: str, body: bytes) -> str:
    import hashlib, hmac
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_webhook_signature_uses_channel_secret(two_tenants, monkeypatch):
    from app.config import get_settings
    from app.services.conversations import adapter_for
    monkeypatch.setattr(get_settings(), "meta_app_secret", "global-secret")
    client, a, b = two_tenants
    _set_channel_creds(a["channel"], app_secret="secret-A")
    _set_channel_creds(b["channel"], app_secret="secret-B")
    body = b'{"entry":[]}'
    assert adapter_for(a["channel"]).verify_signature(body, _sign("secret-A", body))
    assert not adapter_for(a["channel"]).verify_signature(body, _sign("secret-B", body))
    assert adapter_for(b["channel"]).verify_signature(body, _sign("secret-B", body))
    assert not adapter_for(b["channel"]).verify_signature(body, _sign("secret-A", body))
    # La firma con el secreto global NO vale si el canal tiene secreto propio
    assert not adapter_for(a["channel"]).verify_signature(body, _sign("global-secret", body))
    # Canal sin secreto propio → cae al global
    _set_channel_creds(b["channel"])
    assert adapter_for(b["channel"]).verify_signature(body, _sign("global-secret", body))


def test_webhook_post_rejects_foreign_signature(two_tenants, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "meta_app_secret", "")
    client, a, b = two_tenants
    _set_channel_creds(a["channel"], app_secret="secret-A")
    _set_channel_creds(b["channel"], app_secret="secret-B")
    body = b'{"entry":[]}'
    r = client.post(f"/api/webhooks/{a['channel'].id}", content=body, headers={"x-hub-signature-256": _sign("secret-B", body)})
    assert r.status_code == 401
    r = client.post(f"/api/webhooks/{a['channel'].id}", content=body)
    assert r.status_code == 401


def test_webhook_verify_token_per_channel(two_tenants, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "meta_verify_token", "")
    client, a, b = two_tenants
    _set_channel_creds(a["channel"], verify_token="tok-A")
    _set_channel_creds(b["channel"], verify_token="tok-B")
    q = lambda ch, tok: client.get(f"/api/webhooks/{ch.id}", params={"hub.mode": "subscribe", "hub.verify_token": tok, "hub.challenge": "123"})
    assert q(a["channel"], "tok-A").status_code == 200
    assert q(a["channel"], "tok-B").status_code == 403
    assert q(b["channel"], "tok-B").status_code == 200
    # Sin token propio ni global configurado, un token vacío NO debe pasar
    _set_channel_creds(b["channel"])
    assert q(b["channel"], "").status_code == 403
    monkeypatch.setattr(get_settings(), "meta_verify_token", "global-tok")
    assert q(b["channel"], "global-tok").status_code == 200


def test_channel_settings_never_return_secrets(two_tenants, monkeypatch):
    # La verificación con Meta (Graph API) se prueba aparte en test_meta_channels.py.
    monkeypatch.setattr("app.routers.settings._verify_channel", lambda *a, **k: None)
    client, a, b = two_tenants
    ha = {"Authorization": f"Bearer {a['token']}"}
    r = client.put(f"/api/settings/channels/{a['channel'].id}", headers=ha, json={"phone_number_id": "111", "waba_id": "222", "access_token": "tok", "app_secret": "SUPER-SECRET", "verify_token": "my-verify"})
    assert r.status_code == 200
    assert "SUPER-SECRET" not in r.text
    body = r.json()
    assert body["app_secret_own"] is True and body["app_secret_configured"] is True and body["verify_token"] == "my-verify"
    # Otra empresa no puede tocar el canal de A
    hb = {"Authorization": f"Bearer {b['token']}"}
    assert client.put(f"/api/settings/channels/{a['channel'].id}", headers=hb, json={"phone_number_id": "1", "waba_id": "2", "access_token": "x"}).status_code == 404


# ── 12. Una sola app de Meta para varias empresas: cada evento va a SU canal ──

def _wa_payload(waba_id: str, phone_id: str, msg_id: str = "wamid.X") -> bytes:
    return json.dumps({"entry": [{"id": waba_id, "changes": [{"field": "messages", "value": {
        "metadata": {"phone_number_id": phone_id}, "contacts": [{"profile": {"name": "Cli"}, "wa_id": "51999"}],
        "messages": [{"id": msg_id, "from": "51999", "type": "text", "text": {"body": "hola"}}]}}]}]}).encode()


def test_shared_meta_app_events_are_routed_by_phone_number(two_tenants, monkeypatch):
    """Una sola app de Meta: aunque Meta entregue todo a la URL de A, cada evento va al canal dueño del número."""
    from app.config import get_settings
    from app.models import WebhookEvent
    from sqlalchemy.orm import object_session
    monkeypatch.setattr(get_settings(), "meta_app_secret", "one-app-secret")  # misma app "nousar" para ambas
    client, a, b = two_tenants
    _set_channel_creds(a["channel"], phone_number_id="111", waba_id="AAA")
    _set_channel_creds(b["channel"], phone_number_id="222", waba_id="BBB")
    sess = object_session(a["channel"])
    count = lambda ch: sess.query(WebhookEvent).filter_by(channel_id=ch.id).count()
    post = lambda ch, body, secret="one-app-secret": client.post(f"/api/webhooks/{ch.id}", content=body, headers={"x-hub-signature-256": _sign(secret, body)})

    # Evento del número de B entregado a la URL de A → se enruta a B (y A no recibe nada)
    r = post(a["channel"], _wa_payload("BBB", "222"))
    assert r.status_code == 200 and r.json()["status"] == "accepted"
    assert count(a["channel"]) == 0 and count(b["channel"]) == 1

    # Número de B con WABA de A → no es de A; sigue a B por el número
    post(a["channel"], _wa_payload("AAA", "222", "wamid.Y"))
    assert count(a["channel"]) == 0 and count(b["channel"]) == 2

    # Número que no es de nadie → se ignora, no se guarda en ninguna empresa
    r = post(a["channel"], _wa_payload("ZZZ", "999"))
    assert r.json()["status"] == "ignored" and count(a["channel"]) == 0 and count(b["channel"]) == 2

    # El evento correcto de A entra en A
    r = post(a["channel"], _wa_payload("AAA", "111", "wamid.Z"))
    assert r.json()["status"] == "accepted" and count(a["channel"]) == 1 and count(b["channel"]) == 2

    # Firma inválida nunca enruta nada
    assert post(a["channel"], _wa_payload("BBB", "222", "wamid.W"), secret="otra").status_code == 401
    assert count(b["channel"]) == 2


def test_routing_keeps_events_without_ids(two_tenants):
    """Eventos sin metadata/id (p. ej. estados de plantilla) se quedan en el canal de la URL."""
    from app.routers.webhooks import route_entries
    from sqlalchemy.orm import object_session
    client, a, b = two_tenants
    _set_channel_creds(a["channel"], phone_number_id="111", waba_id="AAA")
    sess = object_session(a["channel"])
    p = {"entry": [{"changes": [{"field": "message_template_status_update", "value": {}}]}]}
    g = route_entries(sess, a["channel"], p)
    assert list(g) == [a["channel"].id] and g[a["channel"].id][1] == p["entry"]
    # Canal de la URL sin configurar → no contradice nada, se queda en él
    b["channel"].credentials_encrypted = None
    sess.commit()
    g = route_entries(sess, b["channel"], json.loads(_wa_payload("ZZZ", "999")))
    assert list(g) == [b["channel"].id]


# ── 13. Canales desde Ajustes: verify token propio y secretos nunca devueltos ──

def test_create_channel_generates_verify_token(two_tenants):
    client, a, b = two_tenants
    ha = {"Authorization": f"Bearer {a['token']}"}
    r = client.post("/api/settings/channels", headers=ha, json={"type": "instagram", "display_name": "IG"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["verify_token"] and len(body["verify_token"]) >= 20
    assert body["webhook_url"].endswith(f"/api/webhooks/{body['id']}")
    # B no lo ve ni lo puede borrar
    hb = {"Authorization": f"Bearer {b['token']}"}
    assert body["id"] not in {c["id"] for c in client.get("/api/settings/channels", headers=hb).json()}
    assert client.delete(f"/api/settings/channels/{body['id']}", headers=hb).status_code == 404
    assert client.delete(f"/api/settings/channels/{body['id']}", headers=ha).status_code == 204


def test_ai_settings_key_is_never_returned(two_tenants):
    client, a, b = two_tenants
    ha = {"Authorization": f"Bearer {a['token']}"}
    r = client.put("/api/settings/ai", headers=ha, json={"deepseek_api_key": "sk-test-1234567890ABCD"})
    assert r.status_code == 200, r.text
    assert "sk-ant-test" not in r.text
    st = r.json()["deepseek_api_key"]
    assert st == {"configured": True, "source": "panel", "last4": "ABCD"}
    # La otra empresa no hereda la clave
    hb = {"Authorization": f"Bearer {b['token']}"}
    assert client.get("/api/settings/ai", headers=hb).json()["deepseek_api_key"]["source"] != "panel"
    # "" borra la clave
    r = client.put("/api/settings/ai", headers=ha, json={"deepseek_api_key": ""})
    assert r.json()["deepseek_api_key"]["source"] != "panel"


def test_google_oauth_returns_redirect_uri(two_tenants):
    client, a, b = two_tenants
    r = client.get("/api/settings/google-oauth", headers={"Authorization": f"Bearer {a['token']}"})
    assert r.status_code == 200
    assert r.json()["redirect_uri"].endswith("/api/scheduling/google/callback")


# ── 14. Configuración inicial ──

def test_setup_blocked_when_users_exist(two_tenants):
    client, a, b = two_tenants
    assert client.get("/api/setup/status").json() == {"needs_setup": False}
    r = client.post("/api/setup", json={"business_name": "X", "full_name": "X", "email": "x@x.com", "password": "abcd1234"})
    assert r.status_code == 409

