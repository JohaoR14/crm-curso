import json
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient
from app.db import Base, get_db
from app.main import app
from app.auth import hash_password, create_token
from app.models import (
    Channel, Contact, Conversation, ConversationFlow, ConversationFlowNode,
    ConversationFlowEdge, Message, Profile, Tag, Tenant, User, WhatsAppFlow,
)
from app.permissions import DEFAULT_PROFILES


# ── Standalone DB session fixture (for unit tests) ──

@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()


# ── Full TestClient fixture with two tenants ──

def _create_test_engine():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    # SQLite FK support
    @event.listens_for(engine, "connect")
    def _set_fk(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")
    return engine


def _seed_tenant(session, name: str, owner_email: str) -> dict:
    """Create a full tenant with owner, profiles, channel, contact, conversation, message, tag, flow, wa_flow."""
    tenant = Tenant(name=name)
    session.add(tenant)
    session.flush()

    # Profiles
    for key, data in DEFAULT_PROFILES.items():
        session.add(Profile(
            tenant_id=tenant.id, name=data["name"], level=key,
            is_default=True, permissions=json.dumps(data["permissions"]),
        ))
    session.flush()

    owner_profile = session.query(Profile).filter_by(tenant_id=tenant.id, level="owner").first()
    owner = User(
        tenant_id=tenant.id, email=owner_email,
        password_hash=hash_password("test1234"), role="owner",
        profile_id=owner_profile.id if owner_profile else None,
    )
    session.add(owner)
    session.flush()

    channel = Channel(tenant_id=tenant.id, type="whatsapp", display_name="WhatsApp Test")
    session.add(channel)
    session.flush()

    tag = Tag(tenant_id=tenant.id, name=f"tag-{name}")
    session.add(tag)
    session.flush()

    contact = Contact(tenant_id=tenant.id, name=f"Contact-{name}", external_id=f"ext-{name}")
    session.add(contact)
    session.flush()

    conversation = Conversation(tenant_id=tenant.id, contact_id=contact.id, channel_id=channel.id)
    session.add(conversation)
    session.flush()

    message = Message(tenant_id=tenant.id, conversation_id=conversation.id, direction="inbound", content="hello", external_id=f"msg-ext-{name}")
    session.add(message)
    session.flush()

    wa_flow = WhatsAppFlow(tenant_id=tenant.id, channel_id=channel.id, name=f"WAFlow-{name}", meta_flow_id=f"meta-{name}")
    session.add(wa_flow)
    session.flush()

    conv_flow = ConversationFlow(tenant_id=tenant.id, name=f"Flow-{name}", trigger_type="keyword", trigger_config_json='{"keyword":"test"}')
    session.add(conv_flow)
    session.flush()

    node = ConversationFlowNode(flow_id=conv_flow.id, type="start", config_json="{}", position_x=0, position_y=0)
    session.add(node)
    session.flush()

    token = create_token(owner)

    return {
        "tenant": tenant,
        "owner": owner,
        "token": token,
        "channel": channel,
        "tag": tag,
        "contact": contact,
        "conversation": conversation,
        "message": message,
        "wa_flow": wa_flow,
        "conv_flow": conv_flow,
        "node": node,
    }


@pytest.fixture
def two_tenants():
    """Yields (client, tenant_a_data, tenant_b_data) with independent data."""
    test_engine = _create_test_engine()
    Base.metadata.create_all(bind=test_engine)
    TestSession = sessionmaker(bind=test_engine, autoflush=False, expire_on_commit=False)
    session = TestSession()

    a = _seed_tenant(session, "Empresa A", "a@test.com")
    b = _seed_tenant(session, "Empresa B", "b@test.com")
    session.commit()

    def override_get_db():
        try:
            yield session
        except Exception:
            session.rollback()
            raise

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app, raise_server_exceptions=False)

    yield client, a, b

    app.dependency_overrides.clear()
    session.close()
    Base.metadata.drop_all(bind=test_engine)
    test_engine.dispose()
