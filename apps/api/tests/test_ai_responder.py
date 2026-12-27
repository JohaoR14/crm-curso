from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest

from app.models import (
    Channel, Contact, ContactIdentity, Conversation, Message, Tenant, User,
)
from app.services.ai_responder import (
    DEFAULT_ESCALATION_MSG, ESCALATE_TOKEN, ORDER_READY_TOKEN,
    build_messages, build_system_prompt, _normalize_for_claude,
    handle_ai_response, maybe_update_qualification,
)


def _setup(db, *, pipeline_stage="nuevo", ai_active=True):
    tenant = Tenant(name="Test Tenant")
    db.add(tenant)
    db.flush()
    channel = Channel(tenant_id=tenant.id, type="whatsapp", display_name="WhatsApp")
    db.add(channel)
    db.flush()
    contact = Contact(
        tenant_id=tenant.id, name="Juan Pérez", external_id="5199999999",
        pipeline_stage=pipeline_stage,
    )
    db.add(contact)
    db.flush()
    identity = ContactIdentity(
        tenant_id=tenant.id, contact_id=contact.id,
        channel_type="whatsapp", external_id="5199999999", handle="Juan",
    )
    db.add(identity)
    db.flush()
    conversation = Conversation(
        tenant_id=tenant.id, contact_id=contact.id, channel_id=channel.id,
        ai_active=ai_active,
        last_customer_message_at=datetime.now(timezone.utc),
    )
    db.add(conversation)
    db.flush()
    return tenant, channel, contact, conversation


# --- build_system_prompt ---


def test_system_prompt_contains_key_info(db_session):
    tenant, channel, contact, conversation = _setup(db_session)
    prompt = build_system_prompt(db_session, tenant.id, conversation, contact)
    assert "Juan Pérez" in prompt
    assert "nuevo" in prompt
    assert ESCALATE_TOKEN in prompt
    assert ORDER_READY_TOKEN in prompt


# --- build_messages ---


def test_build_messages_limit_and_order(db_session):
    tenant, channel, contact, conversation = _setup(db_session)
    base = datetime(2024, 1, 1, tzinfo=timezone.utc)
    for i in range(25):
        direction = "inbound" if i % 2 == 0 else "outbound"
        db_session.add(Message(
            tenant_id=tenant.id, conversation_id=conversation.id,
            direction=direction, content=f"msg-{i}", status="delivered",
            created_at=base + timedelta(minutes=i),
        ))
    db_session.flush()

    msgs = build_messages(db_session, conversation.id, max_messages=20)
    # Los 20 últimos: los 12 más viejos van resumidos en un solo turno, los 8 últimos completos
    assert len(msgs) == 9
    assert msgs[0]["content"].startswith("RESUMEN DE CONVERSACIÓN ANTERIOR")
    assert "msg-5" in msgs[0]["content"] and "msg-4" not in msgs[0]["content"]
    assert msgs[1]["content"] == "msg-17"
    assert msgs[-1]["content"] == "msg-24"


def test_build_messages_role_mapping(db_session):
    tenant, channel, contact, conversation = _setup(db_session)
    base = datetime(2024, 1, 1, tzinfo=timezone.utc)
    db_session.add(Message(tenant_id=tenant.id, conversation_id=conversation.id, direction="inbound", content="hola", status="delivered", created_at=base))
    db_session.add(Message(tenant_id=tenant.id, conversation_id=conversation.id, direction="outbound", content="bienvenido", status="sent", created_at=base + timedelta(minutes=1)))
    db_session.flush()

    msgs = build_messages(db_session, conversation.id, max_messages=10)
    assert msgs[0]["role"] == "user"
    assert msgs[1]["role"] == "assistant"


# --- maybe_update_qualification ---


def test_qualification_nuevo_to_contactado(db_session):
    _, _, contact, conversation = _setup(db_session, pipeline_stage="nuevo")
    maybe_update_qualification(db_session, conversation, contact, "hola quiero información")
    assert contact.pipeline_stage == "contactado"


def test_qualification_contactado_to_cotizando(db_session):
    _, _, contact, conversation = _setup(db_session, pipeline_stage="contactado")
    maybe_update_qualification(db_session, conversation, contact, "cuánto cuesta el polo?")
    assert contact.pipeline_stage == "cotizando"
    assert conversation.segment == "warm"


def test_qualification_cotizando_to_negociando(db_session):
    _, _, contact, conversation = _setup(db_session, pipeline_stage="cotizando")
    maybe_update_qualification(db_session, conversation, contact, "quiero una docena para envío")
    assert contact.pipeline_stage == "negociando"
    assert conversation.segment == "hot"


def test_qualification_no_change_without_keywords(db_session):
    _, _, contact, conversation = _setup(db_session, pipeline_stage="contactado")
    maybe_update_qualification(db_session, conversation, contact, "hola buenos días")
    assert contact.pipeline_stage == "contactado"


# --- handle_ai_response ---


def test_handle_escalation(db_session):
    _, channel, contact, conversation = _setup(db_session)
    adapter = MagicMock()
    adapter.send_text.return_value = "ext-123"

    msg = handle_ai_response(db_session, conversation, contact, f"No puedo ayudarte {ESCALATE_TOKEN}", channel, adapter)

    assert conversation.ai_active is False
    assert conversation.needs_attention is True
    assert msg is not None
    assert msg.content == DEFAULT_ESCALATION_MSG
    assert msg.is_ai is True


def test_handle_order_ready(db_session):
    _, channel, contact, conversation = _setup(db_session)
    adapter = MagicMock()
    adapter.send_text.return_value = "ext-456"

    order_text = f"{ORDER_READY_TOKEN} Resumen: 1 docena Polo Blanco S/144"
    msg = handle_ai_response(db_session, conversation, contact, order_text, channel, adapter)

    assert conversation.is_sale is True
    assert conversation.needs_attention is True
    assert msg is not None
    assert "Resumen" in msg.content
    assert ORDER_READY_TOKEN not in msg.content


def test_handle_normal_response(db_session):
    _, channel, contact, conversation = _setup(db_session)
    adapter = MagicMock()
    adapter.send_text.return_value = "ext-789"

    msg = handle_ai_response(db_session, conversation, contact, "Hola! Tenemos polos desde S/15", channel, adapter)

    assert msg is not None
    assert msg.is_ai is True
    assert msg.sender_label == "Vendedor IA"
    assert msg.content == "Hola! Tenemos polos desde S/15"
    assert conversation.ai_active is True


def test_handle_escalation_advances_nuevo(db_session):
    _, channel, contact, conversation = _setup(db_session, pipeline_stage="nuevo")
    adapter = MagicMock()
    adapter.send_text.return_value = "ext-000"

    handle_ai_response(db_session, conversation, contact, ESCALATE_TOKEN, channel, adapter)
    assert contact.pipeline_stage == "contactado"


# --- _normalize_for_claude ---


def test_normalize_merges_roles_and_ends_on_user():
    msgs = [
        {"role": "assistant", "content": "hola"},
        {"role": "user", "content": "a"},
        {"role": "user", "content": "b"},
        {"role": "assistant", "content": "c"},
    ]
    out = _normalize_for_claude(msgs)
    assert out[0]["role"] == "user"
    assert out[-1]["role"] == "user"
    for prev, cur in zip(out, out[1:]):
        assert prev["role"] != cur["role"]
