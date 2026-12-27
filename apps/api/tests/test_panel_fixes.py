"""Permiso propio de automatizaciones, plantillas, adjuntos, "Abrir chat" y contraseñas."""
import json
from datetime import timedelta

from app.auth import create_token, hash_password
from app.models import Message, MessageTemplate, Profile, User, utcnow


def _agent(client_session, tenant_id):
    session = client_session
    profile = session.query(Profile).filter_by(tenant_id=tenant_id, level="agent").first()
    agent = User(tenant_id=tenant_id, email=f"vendedor-{tenant_id[:4]}@test.com", password_hash=hash_password("12345678"), role="agent", profile_id=profile.id)
    session.add(agent)
    session.commit()
    return agent, {"Authorization": f"Bearer {create_token(agent)}"}


def _session(client):
    from app.db import get_db
    from app.main import app
    return next(app.dependency_overrides[get_db]())


def test_agent_cannot_edit_or_activate_automations(two_tenants):
    client, a, _ = two_tenants
    session = _session(client)
    _, headers = _agent(session, a["tenant"].id)
    flow_id = a["conv_flow"].id
    assert client.get("/api/automations", headers=headers).status_code == 403
    assert client.post(f"/api/automations/{flow_id}/activate", headers=headers).status_code == 403
    assert client.put(f"/api/automations/{flow_id}", json={"name": "x"}, headers=headers).status_code == 403
    me = client.get("/api/auth/me", headers=headers).json()
    assert me["permissions"]["automations"]["edit"] is False
    # El propietario sí.
    owner = {"Authorization": f"Bearer {a['token']}"}
    assert client.get("/api/automations", headers=owner).status_code == 200
    assert client.get("/api/auth/me", headers=owner).json()["permissions"]["automations"]["edit"] is True


def test_profiles_list_fills_missing_automations_module(two_tenants):
    client, a, _ = two_tenants
    owner = {"Authorization": f"Bearer {a['token']}"}
    profiles = client.get("/api/profiles", headers=owner).json()
    admin = next(p for p in profiles if p["level"] == "admin")
    assert admin["permissions"]["automations"]["edit"] is True
    agent = next(p for p in profiles if p["level"] == "agent")
    assert agent["permissions"]["automations"]["view"] is False


def test_new_user_password_needs_8_chars(two_tenants):
    client, a, _ = two_tenants
    session = _session(client)
    owner = {"Authorization": f"Bearer {a['token']}"}
    profile = session.query(Profile).filter_by(tenant_id=a["tenant"].id, level="agent").first()
    r = client.post("/api/users", json={"email": "n@test.com", "profile_id": profile.id, "password": "1234"}, headers=owner)
    assert r.status_code == 422
    r = client.post("/api/users", json={"email": "n@test.com", "profile_id": profile.id, "password": "12345678"}, headers=owner)
    assert r.status_code in (200, 201)


def test_contact_conversation_endpoint(two_tenants):
    client, a, b = two_tenants
    owner = {"Authorization": f"Bearer {a['token']}"}
    r = client.get(f"/api/crm/contacts/{a['contact'].id}/conversation", headers=owner)
    assert r.status_code == 200 and r.json()["conversation_id"] == a["conversation"].id
    # Otro tenant: 404
    assert client.get(f"/api/crm/contacts/{b['contact'].id}/conversation", headers=owner).status_code == 404


def test_send_template_with_closed_window(two_tenants, monkeypatch):
    client, a, _ = two_tenants
    session = _session(client)
    sent = {}

    class Fake:
        access_token = "t"

        def within_response_window(self, _):
            return False

        def send_template(self, to, name, language="es", *, components=None):
            sent.update(to=to, name=name, components=components)
            return "wamid.tpl"

    monkeypatch.setattr("app.services.conversations.adapter_for", lambda ch: Fake())
    conv = a["conversation"]
    conv.last_customer_message_at = utcnow() - timedelta(days=3)
    tpl = MessageTemplate(tenant_id=a["tenant"].id, channel_id=a["channel"].id, name="hola", language="es",
                          status="APPROVED", components_json=json.dumps([{"type": "BODY", "text": "Hola {{nombre}}"}]))
    session.add(tpl)
    session.commit()
    owner = {"Authorization": f"Bearer {a['token']}"}

    listed = client.get(f"/api/templates?channel_id={a['channel'].id}&approved_only=true", headers=owner).json()
    assert listed[0]["fields"] == [{"key": "body.nombre", "label": "Mensaje {{nombre}}", "example": ""}]

    r = client.post("/api/templates/send", json={"conversation_id": conv.id, "template_id": tpl.id, "values": {}}, headers=owner)
    assert r.status_code == 422  # falta la variable
    r = client.post("/api/templates/send", json={"conversation_id": conv.id, "template_id": tpl.id, "values": {"body.nombre": "Ana"}}, headers=owner)
    assert r.status_code == 200, r.text
    assert r.json()["content"] == "Hola Ana"
    assert sent["components"] == [{"type": "body", "parameters": [{"type": "text", "text": "Ana", "parameter_name": "nombre"}]}]


def test_send_attachment_in_development(two_tenants, monkeypatch, tmp_path):
    client, a, _ = two_tenants
    session = _session(client)
    import app.routers.attachments as att
    monkeypatch.setattr(att, "UPLOAD_DIR", tmp_path)

    class Fake:
        access_token = ""

        def within_response_window(self, _):
            return True

    monkeypatch.setattr(att, "adapter_for", lambda ch: Fake())
    owner = {"Authorization": f"Bearer {a['token']}"}
    conv = a["conversation"]
    r = client.post(f"/api/conversations/{conv.id}/attachments", files={"file": ("x.exe", b"MZ", "application/octet-stream")}, headers=owner)
    assert r.status_code == 422
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 20
    r = client.post(f"/api/conversations/{conv.id}/attachments", files={"file": ("foto.png", png, "image/png")}, data={"caption": "mira"}, headers=owner)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["message_subtype"] == "image" and body["content"] == "mira" and body["status"] == "sent"
    meta = json.loads(body["metadata_json"])
    assert meta["media_id"].startswith("local:outbound/")
    assert (tmp_path / meta["media_id"].split(":", 1)[1]).read_bytes() == png
    assert session.get(Message, body["id"]) is not None


def test_reports_range_uses_business_timezone():
    from zoneinfo import ZoneInfo
    from app.routers.reports import _parse_range
    start, end = _parse_range("2026-12-26", "2026-12-26", ZoneInfo("America/Lima"))
    assert start.isoformat() == "2026-12-26T05:00:00+00:00"
    assert end.isoformat() == "2026-12-27T05:00:00+00:00"


def test_reports_dashboard_ok(two_tenants):
    client, a, _ = two_tenants
    r = client.get("/api/reports/dashboard", headers={"Authorization": f"Bearer {a['token']}"})
    assert r.status_code == 200
    data = r.json()
    assert "error" not in data["crm"], data["crm"]
    assert data["timezone"]
