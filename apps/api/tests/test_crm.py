import pytest
from datetime import datetime, timedelta, timezone
from app.models import Channel, Contact, ContactIdentity, ContactNote, ContactTag, Conversation, Message, Tag, Tenant, User
from app.phone import InvalidPhoneError, normalize_phone_pe
from app.routers.crm import require_admin
from app.services.crm import ContactFilters, anonymize_contact, list_contacts, merge_contacts, resolve_contact


# --- Phone normalization ---


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("987654321", "+51987654321"),
        ("+51 987 654 321", "+51987654321"),
        ("51987654321", "+51987654321"),
        ("987-654-321", "+51987654321"),
    ],
)
def test_normalize_phone_pe_valid_formats(raw, expected):
    assert normalize_phone_pe(raw) == expected


@pytest.mark.parametrize("raw", ["12345", "not-a-phone", "1234567890123"])
def test_normalize_phone_pe_rejects_invalid(raw):
    with pytest.raises(InvalidPhoneError):
        normalize_phone_pe(raw)


# --- Contact resolution by channel identity ---


def _make_tenant_and_channel(db_session, channel_type="whatsapp"):
    tenant = Tenant(name="Tenant de prueba")
    db_session.add(tenant)
    db_session.flush()
    channel = Channel(tenant_id=tenant.id, type=channel_type, display_name=channel_type)
    db_session.add(channel)
    db_session.flush()
    return tenant, channel


def test_resolve_contact_creates_contact_and_identity(db_session):
    tenant, _ = _make_tenant_and_channel(db_session)
    contact = resolve_contact(db_session, tenant.id, "whatsapp", "987654321", "María")
    db_session.commit()

    assert contact.name == "María"
    assert contact.phone_e164 == "+51987654321"
    identity = db_session.query(ContactIdentity).filter_by(contact_id=contact.id).one()
    assert identity.channel_type == "whatsapp"
    assert identity.external_id == "987654321"


def test_resolve_contact_reuses_existing_identity_instead_of_duplicating(db_session):
    tenant, _ = _make_tenant_and_channel(db_session)
    first = resolve_contact(db_session, tenant.id, "instagram", "igsid-1", "Carlos")
    db_session.commit()
    second = resolve_contact(db_session, tenant.id, "instagram", "igsid-1", "Carlos")
    db_session.commit()

    assert first.id == second.id
    assert db_session.query(Contact).count() == 1


def test_resolve_contact_lets_one_person_have_several_channel_identities(db_session):
    tenant, _ = _make_tenant_and_channel(db_session)
    wa = resolve_contact(db_session, tenant.id, "whatsapp", "987654321", "Ana")
    db_session.commit()
    # A second, distinct channel identity for a DIFFERENT external_id creates a
    # separate contact — merging across channels is a manual action (C5), not automatic.
    ig = resolve_contact(db_session, tenant.id, "instagram", "igsid-2", "Ana")
    db_session.commit()

    assert wa.id != ig.id
    assert db_session.query(ContactIdentity).count() == 2


# --- Tenant isolation ---


def test_list_contacts_does_not_leak_across_tenants(db_session):
    tenant_a, _ = _make_tenant_and_channel(db_session)
    tenant_b, _ = _make_tenant_and_channel(db_session)
    resolve_contact(db_session, tenant_a.id, "whatsapp", "111111111", "Contacto A")
    resolve_contact(db_session, tenant_b.id, "whatsapp", "222222222", "Contacto B")
    db_session.commit()

    items_a, total_a, _ = list_contacts(db_session, tenant_a.id, ContactFilters())
    items_b, total_b, _ = list_contacts(db_session, tenant_b.id, ContactFilters())

    assert total_a == 1 and items_a[0].name == "Contacto A"
    assert total_b == 1 and items_b[0].name == "Contacto B"


# --- Role permissions ---


def test_require_admin_rejects_agent():
    agent = User(tenant_id="t1", email="a@x.pe", password_hash="x", role="agent")
    with pytest.raises(Exception):
        require_admin(agent)


def test_require_admin_allows_owner_and_admin():
    for role in ("owner", "admin"):
        require_admin(User(tenant_id="t1", email="a@x.pe", password_hash="x", role=role))


# --- Merge (C5) ---


def _make_user(db_session, tenant_id, role="owner"):
    user = User(tenant_id=tenant_id, email=f"{role}@x.pe", password_hash="x", role=role)
    db_session.add(user)
    db_session.flush()
    return user


def test_merge_moves_tags_notes_and_deletes_the_losing_contact(db_session):
    tenant, _ = _make_tenant_and_channel(db_session)
    actor = _make_user(db_session, tenant.id)
    keep = resolve_contact(db_session, tenant.id, "whatsapp", "900000001", "Pedro")
    loser = resolve_contact(db_session, tenant.id, "instagram", "igsid-pedro", "Pedro (duplicado)")
    db_session.commit()

    tag = Tag(tenant_id=tenant.id, name="VIP")
    db_session.add(tag)
    db_session.flush()
    db_session.add(ContactTag(tenant_id=tenant.id, contact_id=loser.id, tag_id=tag.id))
    db_session.add(ContactNote(tenant_id=tenant.id, contact_id=loser.id, author_id=actor.id, body="Prefiere la tarde"))
    db_session.commit()

    merged = merge_contacts(db_session, tenant.id, actor.id, keep.id, [loser.id])

    assert merged.id == keep.id
    assert db_session.get(Contact, loser.id) is None
    assert db_session.query(ContactTag).filter_by(contact_id=keep.id, tag_id=tag.id).count() == 1
    assert db_session.query(ContactNote).filter_by(contact_id=keep.id).count() == 1
    # the two channel identities both now point at the kept contact
    assert db_session.query(ContactIdentity).filter_by(contact_id=keep.id).count() == 2


def test_merge_dedupes_a_tag_both_contacts_already_share(db_session):
    tenant, _ = _make_tenant_and_channel(db_session)
    actor = _make_user(db_session, tenant.id)
    keep = resolve_contact(db_session, tenant.id, "whatsapp", "900000002", "Ana")
    loser = resolve_contact(db_session, tenant.id, "instagram", "igsid-ana", "Ana (duplicado)")
    db_session.commit()

    tag = Tag(tenant_id=tenant.id, name="Frecuente")
    db_session.add(tag)
    db_session.flush()
    db_session.add(ContactTag(tenant_id=tenant.id, contact_id=keep.id, tag_id=tag.id))
    db_session.add(ContactTag(tenant_id=tenant.id, contact_id=loser.id, tag_id=tag.id))
    db_session.commit()

    merge_contacts(db_session, tenant.id, actor.id, keep.id, [loser.id])

    # would violate unique(contact_id, tag_id) if the loser's row had just been
    # moved over without checking the keeper's own tags first
    assert db_session.query(ContactTag).filter_by(contact_id=keep.id, tag_id=tag.id).count() == 1


# --- Anonymization (right to erasure, Ley 29733) ---


def test_anonymize_scrubs_pii(db_session):
    tenant, channel = _make_tenant_and_channel(db_session)
    actor = _make_user(db_session, tenant.id)
    contact = resolve_contact(db_session, tenant.id, "whatsapp", "900000003", "Luis")
    contact.email = "luis@correo.pe"
    db_session.commit()

    conversation = Conversation(tenant_id=tenant.id, contact_id=contact.id, channel_id=channel.id)
    db_session.add(conversation)
    db_session.flush()
    db_session.add(Message(tenant_id=tenant.id, conversation_id=conversation.id, direction="inbound", content="Hola, quiero comprar"))
    db_session.commit()

    anonymize_contact(db_session, contact, actor.id)

    assert contact.name == "Contacto eliminado"
    assert contact.phone_e164 is None
    assert contact.email is None
    assert contact.deleted_at is not None
    assert db_session.query(Message).filter_by(conversation_id=conversation.id).count() == 0
    assert db_session.query(ContactIdentity).filter_by(contact_id=contact.id).count() == 0
