"""Automatizaciones por reloj: Espera/Delay y tiempos límite, con el reloj simulado."""
import json
from datetime import timedelta

import pytest

from app import scheduler as sched
from app.models import (
    AttributeDefinition, Channel, Contact, ContactAttribute, ContactIdentity, Conversation,
    ConversationFlow, ConversationFlowEdge, ConversationFlowNode, FlowExecution, Message,
    MessageTemplate, Tenant, utcnow,
)
from app.services.flow_engine import engine
from app.services.flow_engine.node_handlers import normalize_list_sections
from app.services.flow_engine.timers import process_due_executions


class FakeAdapter:
    access_token = "token"

    def __init__(self):
        self.sent: list[tuple[str, str]] = []
        self.templates: list[dict] = []

    def send_text(self, recipient, text, **_):
        self.sent.append((recipient, text))
        return f"wamid.{len(self.sent)}"

    def send_interactive_buttons(self, recipient, text, buttons, **_):
        self.sent.append((recipient, text))
        return "wamid.btn"

    def send_template(self, recipient, name, language="es", *, components=None):
        self.templates.append({"to": recipient, "name": name, "language": language, "components": components})
        return "wamid.tpl"


@pytest.fixture
def fake_adapter(monkeypatch):
    adapter = FakeAdapter()
    monkeypatch.setattr("app.services.conversations.adapter_for", lambda channel: adapter)
    return adapter


@pytest.fixture
def world(db_session):
    db = db_session
    tenant = Tenant(name="T")
    db.add(tenant)
    db.flush()
    channel = Channel(tenant_id=tenant.id, type="whatsapp", display_name="WA")
    contact = Contact(tenant_id=tenant.id, name="Ana", external_id="51999")
    db.add_all([channel, contact])
    db.flush()
    db.add(ContactIdentity(tenant_id=tenant.id, contact_id=contact.id, channel_type="whatsapp", external_id="51999"))
    conversation = Conversation(tenant_id=tenant.id, contact_id=contact.id, channel_id=channel.id)
    db.add(conversation)
    db.commit()
    return {"db": db, "tenant": tenant, "channel": channel, "contact": contact, "conversation": conversation}


def _flow(db, tenant_id, nodes: list[tuple[str, str, dict]], edges: list[tuple[str, str, str]]):
    flow = ConversationFlow(tenant_id=tenant_id, name="f", trigger_type="always", status="active")
    db.add(flow)
    db.flush()
    ids = {}
    for i, (key, ntype, config) in enumerate(nodes):
        node = ConversationFlowNode(flow_id=flow.id, type=ntype, config_json=json.dumps(config), position_x=0, position_y=i * 100)
        db.add(node)
        db.flush()
        ids[key] = node.id
    for src, handle, tgt in edges:
        db.add(ConversationFlowEdge(flow_id=flow.id, source_node_id=ids[src], source_handle=handle, target_node_id=ids[tgt]))
    db.commit()
    return flow, ids


def _texts(adapter):
    return [t for _, t in adapter.sent]


def test_delay_advances_only_when_clock_passes(world, fake_adapter):
    db = world["db"]
    flow, ids = _flow(db, world["tenant"].id, [
        ("start", "start", {}),
        ("hola", "send_text", {"text": "Hola"}),
        ("delay", "delay", {"delay_minutes": 5}),
        ("seguimos", "send_text", {"text": "Seguimos"}),
    ], [("start", "default", "hola"), ("hola", "default", "delay"), ("delay", "default", "seguimos")])

    ex = engine.start_flow(db, flow, world["conversation"])
    assert _texts(fake_adapter) == ["Hola"]
    db.refresh(ex)
    assert ex.status == "waiting" and ex.current_node_id == ids["delay"]

    # Un mensaje del cliente no adelanta la espera.
    incoming = Message(tenant_id=world["tenant"].id, conversation_id=world["conversation"].id, direction="inbound", content="??")
    db.add(incoming)
    db.commit()
    assert engine.resume_flow(db, ex, incoming) is False

    now = utcnow()
    assert process_due_executions(db, now + timedelta(minutes=4)) == 0
    assert _texts(fake_adapter) == ["Hola"]

    assert process_due_executions(db, now + timedelta(minutes=6)) == 1
    db.refresh(ex)
    assert _texts(fake_adapter) == ["Hola", "Seguimos"]
    assert ex.status == "completed"

    # Volver a pasar no repite nada.
    assert process_due_executions(db, now + timedelta(minutes=10)) == 0
    assert _texts(fake_adapter) == ["Hola", "Seguimos"]


def test_wait_timeout_follows_timeout_handle(world, fake_adapter):
    db = world["db"]
    flow, ids = _flow(db, world["tenant"].id, [
        ("start", "start", {}),
        ("wait", "wait", {"timeout_minutes": 10}),
        ("respondio", "send_text", {"text": "Gracias"}),
        ("nada", "send_text", {"text": "¿Sigues ahí?"}),
    ], [("start", "default", "wait"), ("wait", "default", "respondio"), ("wait", "timeout", "nada")])

    ex = engine.start_flow(db, flow, world["conversation"])
    db.refresh(ex)
    assert ex.status == "waiting"
    assert process_due_executions(db, utcnow() + timedelta(minutes=11)) == 1
    db.refresh(ex)
    assert _texts(fake_adapter) == ["¿Sigues ahí?"]
    assert ex.status == "completed"
    assert json.loads(ex.state_json)["timed_out"] is True


def test_wait_timeout_without_handle_expires_and_message_ignores_timeout_edge(world, fake_adapter):
    db = world["db"]
    flow, ids = _flow(db, world["tenant"].id, [
        ("start", "start", {}),
        ("wait", "wait", {"timeout_minutes": 10}),
        ("nada", "send_text", {"text": "timeout"}),
    ], [("start", "default", "wait"), ("wait", "timeout", "nada")])
    ex = engine.start_flow(db, flow, world["conversation"])
    # Un mensaje no debe salir por la rama "Sin respuesta".
    incoming = Message(tenant_id=world["tenant"].id, conversation_id=world["conversation"].id, direction="inbound", content="hola")
    db.add(incoming)
    db.commit()
    engine.resume_flow(db, ex, incoming)
    db.refresh(ex)
    assert ex.status == "completed"
    assert _texts(fake_adapter) == []

    # Sin salida de timeout: expira.
    flow2, _ = _flow(db, world["tenant"].id, [("start", "start", {}), ("wait", "wait", {"timeout_minutes": 1})], [("start", "default", "wait")])
    ex2 = engine.start_flow(db, flow2, world["conversation"])
    process_due_executions(db, utcnow() + timedelta(minutes=2))
    db.refresh(ex2)
    assert ex2.status == "expired"


def test_scheduler_runs_each_task_once_per_interval(monkeypatch):
    calls = []
    monkeypatch.setattr(sched, "acquire_lock", lambda name, ttl: True)
    task = sched.PeriodicTask("t", 30, f"{__name__}:_dummy")
    monkeypatch.setattr(sys_modules_target(), "_dummy", lambda: calls.append(1), raising=False)
    assert sched.run_due_tasks(now=100.0, tasks=[task]) == ["t"]
    assert sched.run_due_tasks(now=110.0, tasks=[task]) == []
    assert sched.run_due_tasks(now=131.0, tasks=[task]) == ["t"]
    assert len(calls) == 2


def test_scheduler_skips_when_another_process_has_the_lock(monkeypatch):
    calls = []
    monkeypatch.setattr(sched, "acquire_lock", lambda name, ttl: False)
    monkeypatch.setattr(sys_modules_target(), "_dummy", lambda: calls.append(1), raising=False)
    task = sched.PeriodicTask("t2", 30, f"{__name__}:_dummy")
    assert sched.run_due_tasks(now=1.0, tasks=[task]) == []
    assert calls == []


def test_scheduler_lock_without_redis_does_not_break(monkeypatch):
    def boom():
        raise ConnectionError("sin redis")
    monkeypatch.setattr(sched, "_get_redis", boom)
    assert sched.acquire_lock("x", 10) is True


def test_flow_timers_task_is_registered():
    assert any(t.name == "flow_timers" for t in sched.PERIODIC_TASKS)
    for t in sched.PERIODIC_TASKS:
        assert callable(t.resolve())


def sys_modules_target():
    import sys
    return sys.modules[__name__]


def test_list_sections_respect_whatsapp_limits():
    sections = [{"title": "S" * 40, "rows": [{"title": f"Fila {i} con un título muy largo", "description": "d" * 100} for i in range(8)]},
                {"title": "", "rows": [{"title": f"x{i}"} for i in range(8)]}]
    out = normalize_list_sections(sections)
    total = sum(len(s["rows"]) for s in out)
    assert total == 10
    assert all(len(s["title"]) <= 24 for s in out)
    assert out[1]["title"] == "Opciones"
    row = out[0]["rows"][0]
    assert len(row["title"]) <= 24 and len(row["description"]) <= 72 and row["id"]


def test_send_template_node_builds_named_and_positional_params(world, fake_adapter):
    db = world["db"]
    tpl = MessageTemplate(
        tenant_id=world["tenant"].id, channel_id=world["channel"].id, name="recordatorio", language="es_PE",
        status="APPROVED", components_json=json.dumps([
            {"type": "HEADER", "format": "TEXT", "text": "Hola {{nombre}}"},
            {"type": "BODY", "text": "Tu cita es el {{1}} a las {{2}}"},
            {"type": "BUTTONS", "buttons": [{"type": "URL", "text": "Ver", "url": "https://x.pe/c/{{1}}"}]},
        ]),
    )
    db.add(tpl)
    db.commit()
    flow, _ = _flow(db, world["tenant"].id, [
        ("start", "start", {}),
        ("tpl", "send_template", {"template_id": tpl.id, "values": {
            "header.nombre": "{{nombre}}", "body.1": "lunes", "body.2": "10:00", "button.0": "abc"}}),
    ], [("start", "default", "tpl")])
    ex = FlowExecution(tenant_id=world["tenant"].id, flow_id=flow.id, conversation_id=world["conversation"].id,
                       contact_id=world["contact"].id, state_json=json.dumps({"nombre": "Ana"}))
    db.add(ex)
    db.flush()
    start = db.get(ConversationFlowNode, ex.current_node_id) if ex.current_node_id else engine._find_start_node(db, flow.id)
    engine._execute_from(db, ex, start)
    assert len(fake_adapter.templates) == 1
    sent = fake_adapter.templates[0]
    assert sent["name"] == "recordatorio" and sent["language"] == "es_PE"
    comps = {c["type"]: c for c in sent["components"]}
    assert comps["header"]["parameters"] == [{"type": "text", "text": "Ana", "parameter_name": "nombre"}]
    assert comps["body"]["parameters"] == [{"type": "text", "text": "lunes"}, {"type": "text", "text": "10:00"}]
    assert comps["button"] == {"type": "button", "sub_type": "url", "index": "0", "parameters": [{"type": "text", "text": "abc"}]}
    msg = db.query(Message).filter_by(message_type="template").one()
    assert msg.content == "Tu cita es el lunes a las 10:00"


def test_flow_response_saved_as_contact_attributes(world):
    from app.services.flow_engine.flow_responses import readable_fields, save_flow_response_to_contact
    db = world["db"]
    resp = {"nombre": "Ana", "tipo_cita": "visita", "acepta": True, "flow_token": "x",
            "horario": "slot_u1_2027-01-05T10:00:00_2027-01-05T10:30:00"}
    fields = dict(readable_fields(resp))
    assert "Flow token" not in fields
    assert fields["Tipo cita"] == "visita" and fields["Acepta"] == "Sí"
    assert fields["Horario"] == "05/01/2027 10:00"
    assert save_flow_response_to_contact(db, world["tenant"].id, world["contact"].id, resp) == 4
    db.commit()
    # Una segunda respuesta actualiza, no duplica.
    save_flow_response_to_contact(db, world["tenant"].id, world["contact"].id, {"nombre": "Ana María"})
    db.commit()
    rows = {d.name: a.value for a, d in db.query(ContactAttribute, AttributeDefinition).join(AttributeDefinition, AttributeDefinition.id == ContactAttribute.definition_id)}
    assert rows["Nombre"] == "Ana María" and len(rows) == 4
