import base64
import json
from dataclasses import dataclass
from datetime import datetime
from fastapi import HTTPException
from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session
from ..models import (
    AttributeDefinition,
    AuditLog,
    Consent,
    Contact,
    ContactAttribute,
    ContactIdentity,
    ContactNote,
    ContactTag,
    Conversation,
    Message,
    SavedSegment,
    Tag,
    User,
    utcnow,
)
from ..phone import InvalidPhoneError, normalize_phone_pe
from ..schemas import (
    AttributeDefinitionCreateRequest,
    ConsentOut,
    ContactAttributeOut,
    ContactDataExport,
    ContactDetailOut,
    ContactListItem,
    ContactNoteOut,
    DuplicateGroup,
    MessageOut,
    SavedSegmentOut,
    TagOut,
)

DEFAULT_PAGE_SIZE = 9


def resolve_contact(db: Session, tenant_id: str, channel_type: str, external_id: str, display_name: str) -> Contact:
    """Finds the contact for a channel-side identity, or creates both — this is
    what ChannelAdapter-driven webhook processing should call instead of
    querying Contact.external_id directly, so one person can hold several
    channel identities (see docs/decisiones.md)."""
    identity = db.scalar(
        select(ContactIdentity).where(
            ContactIdentity.tenant_id == tenant_id,
            ContactIdentity.channel_type == channel_type,
            ContactIdentity.external_id == external_id,
        )
    )
    if identity:
        contact = db.get(Contact, identity.contact_id)
        stale_names = ("", "...", external_id)
        if display_name and display_name not in stale_names and contact.name in stale_names:
            contact.name = display_name
            identity.handle = display_name
        return contact

    contact = Contact(tenant_id=tenant_id, external_id=external_id, name=display_name, source="inbound_chat", customer_since=utcnow())
    if channel_type == "whatsapp":
        try:
            contact.phone_e164 = normalize_phone_pe(external_id)
        except InvalidPhoneError:
            pass
    db.add(contact)
    db.flush()
    db.add(ContactIdentity(tenant_id=tenant_id, contact_id=contact.id, channel_type=channel_type, external_id=external_id, handle=display_name, first_seen_at=utcnow()))
    return contact


def _encode_cursor(updated_at, contact_id: str) -> str:
    return base64.urlsafe_b64encode(f"{updated_at.isoformat()}|{contact_id}".encode()).decode()


def _decode_cursor(cursor: str) -> tuple[str, str]:
    raw = base64.urlsafe_b64decode(cursor.encode()).decode()
    updated_at, contact_id = raw.split("|", 1)
    return updated_at, contact_id


# Etapas del embudo de ventas (clave, etiqueta). Las fija el asesor a mano.
PIPELINE_STAGES: list[tuple[str, str]] = [
    ("nuevo", "Nuevo"),
    ("contactado", "Contactado"),
    ("cotizando", "Cotizando"),
    ("negociando", "Negociando"),
    ("ganado", "Ganado"),
    ("perdido", "Perdido"),
]


@dataclass
class ContactFilters:
    q: str | None = None
    tag_id: str | None = None
    channel: str | None = None
    consent_status: str | None = None
    assigned_user_id: str | None = None
    city: str | None = None
    pipeline_stage: str | None = None
    cursor: str | None = None
    limit: int = DEFAULT_PAGE_SIZE


def _latest_consent_status(db: Session, tenant_id: str, contact_ids: list[str]) -> dict[str, str]:
    if not contact_ids:
        return {}
    rows = db.execute(
        select(Consent.contact_id, Consent.status, Consent.created_at)
        .where(Consent.tenant_id == tenant_id, Consent.contact_id.in_(contact_ids), Consent.purpose == "marketing_messages")
        .order_by(Consent.created_at.desc())
    ).all()
    latest: dict[str, str] = {}
    for contact_id, status, _created_at in rows:
        latest.setdefault(contact_id, status)
    result: dict[str, str] = {}
    for contact_id in contact_ids:
        raw = latest.get(contact_id)
        result[contact_id] = "vigente" if raw == "granted" else "pendiente" if raw == "pending" else "sin_opt_in"
    return result


def _tags_by_contact(db: Session, tenant_id: str, contact_ids: list[str]) -> dict[str, list[TagOut]]:
    if not contact_ids:
        return {}
    rows = db.execute(
        select(ContactTag.contact_id, Tag).join(Tag, Tag.id == ContactTag.tag_id).where(ContactTag.tenant_id == tenant_id, ContactTag.contact_id.in_(contact_ids))
    ).all()
    out: dict[str, list[TagOut]] = {cid: [] for cid in contact_ids}
    for contact_id, tag in rows:
        out[contact_id].append(TagOut.model_validate(tag))
    return out


def _channels_by_contact(db: Session, tenant_id: str, contact_ids: list[str]) -> dict[str, list[str]]:
    if not contact_ids:
        return {}
    rows = db.execute(
        select(ContactIdentity.contact_id, ContactIdentity.channel_type).where(ContactIdentity.tenant_id == tenant_id, ContactIdentity.contact_id.in_(contact_ids)).distinct()
    ).all()
    out: dict[str, list[str]] = {cid: [] for cid in contact_ids}
    for contact_id, channel_type in rows:
        out[contact_id].append(channel_type)
    return out


def _assigned_names(db: Session, user_ids: list[str]) -> dict[str, str]:
    ids = [u for u in user_ids if u]
    if not ids:
        return {}
    rows = db.execute(select(User.id, User.email).where(User.id.in_(ids))).all()
    return {uid: email for uid, email in rows}


def list_contacts(db: Session, tenant_id: str, filters: ContactFilters) -> tuple[list[ContactListItem], int, str | None]:
    base = select(Contact).where(Contact.tenant_id == tenant_id, Contact.deleted_at.is_(None))

    if filters.q:
        pattern = f"%{filters.q}%"
        base = base.where(
            (Contact.name.ilike(pattern)) | (Contact.phone_e164.ilike(pattern)) | (Contact.email.ilike(pattern)) | (Contact.document_number.ilike(pattern))
        )
    if filters.channel:
        base = base.where(Contact.id.in_(select(ContactIdentity.contact_id).where(ContactIdentity.tenant_id == tenant_id, ContactIdentity.channel_type == filters.channel)))
    if filters.tag_id:
        base = base.where(Contact.id.in_(select(ContactTag.contact_id).where(ContactTag.tenant_id == tenant_id, ContactTag.tag_id == filters.tag_id)))
    if filters.assigned_user_id:
        base = base.where(Contact.assigned_user_id == filters.assigned_user_id)
    if filters.city:
        base = base.where(Contact.city.ilike(f"%{filters.city}%"))
    if filters.pipeline_stage:
        base = base.where(Contact.pipeline_stage == filters.pipeline_stage)

    total = db.scalar(select(func.count()).select_from(base.subquery()))

    ordered = base.order_by(Contact.updated_at.desc(), Contact.id.desc())
    if filters.cursor:
        cursor_updated_at, cursor_id = _decode_cursor(filters.cursor)
        ordered = ordered.where(tuple_(Contact.updated_at, Contact.id) < (datetime.fromisoformat(cursor_updated_at), cursor_id))

    contacts = db.scalars(ordered.limit(filters.limit + 1)).all()
    has_more = len(contacts) > filters.limit
    contacts = contacts[: filters.limit]
    contact_ids = [c.id for c in contacts]

    consent_by_contact = _latest_consent_status(db, tenant_id, contact_ids)
    tags_by_contact = _tags_by_contact(db, tenant_id, contact_ids)
    channels_by_contact = _channels_by_contact(db, tenant_id, contact_ids)
    assigned_names = _assigned_names(db, [c.assigned_user_id for c in contacts])

    if filters.consent_status:
        contacts = [c for c in contacts if consent_by_contact.get(c.id) == filters.consent_status]

    items = [
        _to_list_item(c, consent_by_contact.get(c.id, "sin_opt_in"), tags_by_contact.get(c.id, []), channels_by_contact.get(c.id, []), assigned_names)
        for c in contacts
    ]
    next_cursor = _encode_cursor(contacts[-1].updated_at, contacts[-1].id) if has_more and contacts else None
    return items, total, next_cursor


def _to_list_item(
    c: Contact,
    consent_status: str,
    tags: list[TagOut],
    channels: list[str],
    assigned_names: dict[str, str],
) -> ContactListItem:
    return ContactListItem(
        id=c.id,
        name=c.name,
        phone_e164=c.phone_e164,
        email=c.email,
        city=c.city,
        channels=channels,
        tags=tags,
        consent_status=consent_status,
        pipeline_stage=c.pipeline_stage,
        assigned_user_id=c.assigned_user_id,
        assigned_user_name=assigned_names.get(c.assigned_user_id or ""),
        updated_at=c.updated_at,
    )


def to_contact_detail(db: Session, contact: Contact) -> ContactDetailOut:
    consent = _latest_consent_status(db, contact.tenant_id, [contact.id]).get(contact.id, "sin_opt_in")
    tags = _tags_by_contact(db, contact.tenant_id, [contact.id]).get(contact.id, [])
    channels = _channels_by_contact(db, contact.tenant_id, [contact.id]).get(contact.id, [])
    assigned_name = _assigned_names(db, [contact.assigned_user_id]).get(contact.assigned_user_id or "")
    return ContactDetailOut(
        id=contact.id,
        name=contact.name,
        phone_e164=contact.phone_e164,
        phone=contact.phone,
        email=contact.email,
        document_type=contact.document_type,
        document_number=contact.document_number,
        city=contact.city,
        address=contact.address,
        customer_since=contact.customer_since,
        assigned_user_id=contact.assigned_user_id,
        assigned_user_name=assigned_name,
        notes_summary=contact.notes_summary,
        channels=channels,
        tags=tags,
        consent_status=consent,
        pipeline_stage=contact.pipeline_stage,
    )


# --- C3: notes, attributes ---


def list_notes(db: Session, contact: Contact) -> list[ContactNoteOut]:
    rows = db.scalars(select(ContactNote).where(ContactNote.tenant_id == contact.tenant_id, ContactNote.contact_id == contact.id).order_by(ContactNote.created_at.desc())).all()
    return [ContactNoteOut.model_validate(n) for n in rows]


def list_attribute_definitions(db: Session, tenant_id: str) -> list[AttributeDefinition]:
    return db.scalars(select(AttributeDefinition).where(AttributeDefinition.tenant_id == tenant_id).order_by(AttributeDefinition.name)).all()


def create_attribute_definition(db: Session, tenant_id: str, data: AttributeDefinitionCreateRequest) -> AttributeDefinition:
    if db.scalar(select(AttributeDefinition).where(AttributeDefinition.tenant_id == tenant_id, AttributeDefinition.name == data.name)):
        raise HTTPException(409, "Ya existe un atributo con ese nombre")
    definition = AttributeDefinition(tenant_id=tenant_id, **data.model_dump())
    db.add(definition)
    db.commit()
    db.refresh(definition)
    return definition


def list_contact_attributes(db: Session, contact: Contact) -> list[ContactAttributeOut]:
    rows = db.execute(
        select(ContactAttribute, AttributeDefinition)
        .join(AttributeDefinition, AttributeDefinition.id == ContactAttribute.definition_id)
        .where(ContactAttribute.tenant_id == contact.tenant_id, ContactAttribute.contact_id == contact.id)
    ).all()
    return [ContactAttributeOut(definition_id=d.id, name=d.name, type=d.type, value=a.value) for a, d in rows]


def set_contact_attribute(db: Session, contact: Contact, definition_id: str, value: str) -> ContactAttributeOut:
    definition = db.scalar(select(AttributeDefinition).where(AttributeDefinition.id == definition_id, AttributeDefinition.tenant_id == contact.tenant_id))
    if not definition:
        raise HTTPException(404, "Atributo no encontrado")
    existing = db.scalar(select(ContactAttribute).where(ContactAttribute.contact_id == contact.id, ContactAttribute.definition_id == definition_id))
    if existing:
        existing.value = value
    else:
        existing = ContactAttribute(tenant_id=contact.tenant_id, contact_id=contact.id, definition_id=definition_id, value=value)
        db.add(existing)
    db.commit()
    return ContactAttributeOut(definition_id=definition.id, name=definition.name, type=definition.type, value=value)


# --- C5: saved segments ---


def _filters_from_dict(raw: dict) -> ContactFilters:
    return ContactFilters(
        q=raw.get("q"),
        tag_id=raw.get("tag_id"),
        channel=raw.get("channel"),
        consent_status=raw.get("consent_status"),
        limit=1_000_000,
    )


def count_contacts_matching(db: Session, tenant_id: str, filters: ContactFilters) -> int:
    """Separate from list_contacts' fast SQL count because consent_status is
    computed from a separate append-only table and filtered in memory (see
    docs/decisiones.md) — this walks every matching id once instead."""
    base = select(Contact.id).where(Contact.tenant_id == tenant_id, Contact.deleted_at.is_(None))
    if filters.q:
        pattern = f"%{filters.q}%"
        base = base.where((Contact.name.ilike(pattern)) | (Contact.phone_e164.ilike(pattern)) | (Contact.email.ilike(pattern)) | (Contact.document_number.ilike(pattern)))
    if filters.channel:
        base = base.where(Contact.id.in_(select(ContactIdentity.contact_id).where(ContactIdentity.tenant_id == tenant_id, ContactIdentity.channel_type == filters.channel)))
    if filters.tag_id:
        base = base.where(Contact.id.in_(select(ContactTag.contact_id).where(ContactTag.tenant_id == tenant_id, ContactTag.tag_id == filters.tag_id)))
    ids = list(db.scalars(base).all())
    if filters.consent_status:
        consent_map = _latest_consent_status(db, tenant_id, ids)
        ids = [i for i in ids if consent_map.get(i) == filters.consent_status]
    return len(ids)


def list_segments(db: Session, tenant_id: str) -> list[SavedSegmentOut]:
    rows = db.scalars(select(SavedSegment).where(SavedSegment.tenant_id == tenant_id).order_by(SavedSegment.created_at.desc())).all()
    out = []
    for s in rows:
        filter_dict = json.loads(s.filter)
        count = count_contacts_matching(db, tenant_id, _filters_from_dict(filter_dict))
        out.append(SavedSegmentOut(id=s.id, name=s.name, filter=filter_dict, shared=s.shared, count=count, created_at=s.created_at))
    return out


def create_segment(db: Session, tenant_id: str, user_id: str, name: str, filter_dict: dict, shared: bool) -> SavedSegmentOut:
    segment = SavedSegment(tenant_id=tenant_id, name=name, filter=json.dumps(filter_dict), created_by=user_id, shared=shared)
    db.add(segment)
    db.commit()
    db.refresh(segment)
    count = count_contacts_matching(db, tenant_id, _filters_from_dict(filter_dict))
    return SavedSegmentOut(id=segment.id, name=segment.name, filter=filter_dict, shared=segment.shared, count=count, created_at=segment.created_at)


def delete_segment(db: Session, tenant_id: str, segment_id: str) -> None:
    segment = db.scalar(select(SavedSegment).where(SavedSegment.id == segment_id, SavedSegment.tenant_id == tenant_id))
    if not segment:
        raise HTTPException(404, "Segmento no encontrado")
    db.delete(segment)
    db.commit()


# --- C5: duplicate detection + merge ---


def find_duplicate_groups(db: Session, tenant_id: str) -> list[DuplicateGroup]:
    groups: list[DuplicateGroup] = []
    for match_field, match_on in ((Contact.phone_e164, "phone_e164"), (Contact.email, "email")):
        dupe_values = db.execute(
            select(match_field, func.count()).where(Contact.tenant_id == tenant_id, Contact.deleted_at.is_(None), match_field.isnot(None)).group_by(match_field).having(func.count() > 1)
        ).all()
        for value, _count in dupe_values:
            contacts = db.scalars(select(Contact).where(Contact.tenant_id == tenant_id, match_field == value, Contact.deleted_at.is_(None))).all()
            contact_ids = [c.id for c in contacts]
            tags_by = _tags_by_contact(db, tenant_id, contact_ids)
            channels_by = _channels_by_contact(db, tenant_id, contact_ids)
            consent_by = _latest_consent_status(db, tenant_id, contact_ids)
            assigned = _assigned_names(db, [c.assigned_user_id for c in contacts])
            items = [_to_list_item(c, consent_by.get(c.id, "sin_opt_in"), tags_by.get(c.id, []), channels_by.get(c.id, []), assigned) for c in contacts]
            groups.append(DuplicateGroup(match_on=match_on, match_value=value, contacts=items))
    return groups


def merge_contacts(db: Session, tenant_id: str, actor_user_id: str, keep_id: str, merge_ids: list[str]) -> Contact:
    keep = db.scalar(select(Contact).where(Contact.id == keep_id, Contact.tenant_id == tenant_id))
    if not keep:
        raise HTTPException(404, "Contacto a conservar no encontrado")

    for other_id in merge_ids:
        if other_id == keep_id:
            continue
        other = db.scalar(select(Contact).where(Contact.id == other_id, Contact.tenant_id == tenant_id))
        if not other:
            continue

        # Tags/attributes have a unique(contact_id, X) constraint — drop the
        # loser's row wherever the keeper already has the same tag/attribute,
        # then move the rest.
        keep_tag_ids = {t.tag_id for t in db.scalars(select(ContactTag).where(ContactTag.contact_id == keep_id))}
        db.query(ContactTag).filter(ContactTag.contact_id == other_id, ContactTag.tag_id.in_(keep_tag_ids)).delete(synchronize_session=False)
        db.query(ContactTag).filter(ContactTag.contact_id == other_id).update({"contact_id": keep_id}, synchronize_session=False)

        keep_attr_ids = {a.definition_id for a in db.scalars(select(ContactAttribute).where(ContactAttribute.contact_id == keep_id))}
        db.query(ContactAttribute).filter(ContactAttribute.contact_id == other_id, ContactAttribute.definition_id.in_(keep_attr_ids)).delete(synchronize_session=False)
        db.query(ContactAttribute).filter(ContactAttribute.contact_id == other_id).update({"contact_id": keep_id}, synchronize_session=False)

        db.query(ContactIdentity).filter(ContactIdentity.contact_id == other_id).update({"contact_id": keep_id}, synchronize_session=False)
        db.query(ContactNote).filter(ContactNote.contact_id == other_id).update({"contact_id": keep_id}, synchronize_session=False)
        db.query(Consent).filter(Consent.contact_id == other_id).update({"contact_id": keep_id}, synchronize_session=False)
        db.query(Conversation).filter(Conversation.contact_id == other_id).update({"contact_id": keep_id}, synchronize_session=False)

        keep.phone_e164 = keep.phone_e164 or other.phone_e164
        keep.email = keep.email or other.email

        db.add(AuditLog(tenant_id=tenant_id, actor_user_id=actor_user_id, action="merge_contact", target_type="contact", target_id=keep_id, detail=f"merged_from={other_id}"))
        db.flush()
        db.delete(other)

    keep.updated_at = utcnow()
    db.flush()
    db.commit()
    db.refresh(keep)
    return keep


# --- C5: data rights (Ley 29733) ---


def build_data_export(db: Session, contact: Contact) -> ContactDataExport:
    detail = to_contact_detail(db, contact)
    notes = list_notes(db, contact)
    consents = db.scalars(select(Consent).where(Consent.tenant_id == contact.tenant_id, Consent.contact_id == contact.id).order_by(Consent.created_at.desc())).all()
    conv_ids = db.scalars(select(Conversation.id).where(Conversation.contact_id == contact.id)).all()
    messages = db.scalars(select(Message).where(Message.conversation_id.in_(conv_ids)).order_by(Message.created_at)).all() if conv_ids else []
    return ContactDataExport(
        contact=detail,
        notes=notes,
        consents=[ConsentOut.model_validate(c) for c in consents],
        messages=[MessageOut.model_validate(m) for m in messages],
    )


def anonymize_contact(db: Session, contact: Contact, actor_user_id: str) -> None:
    """Keeps consent records (never deleted) but scrubs personal data and
    deletes message content and identities — matches the Ley 29733 deletion
    right described in the CRM spec."""
    conv_ids = db.scalars(select(Conversation.id).where(Conversation.contact_id == contact.id)).all()
    if conv_ids:
        db.query(Message).filter(Message.conversation_id.in_(conv_ids)).delete(synchronize_session=False)
    db.query(ContactNote).filter(ContactNote.contact_id == contact.id).delete(synchronize_session=False)
    db.query(ContactIdentity).filter(ContactIdentity.contact_id == contact.id).delete(synchronize_session=False)
    db.query(ContactAttribute).filter(ContactAttribute.contact_id == contact.id).delete(synchronize_session=False)
    db.query(ContactTag).filter(ContactTag.contact_id == contact.id).delete(synchronize_session=False)

    contact.name = "Contacto eliminado"
    contact.phone = None
    contact.phone_e164 = None
    contact.email = None
    contact.document_type = None
    contact.document_number = None
    contact.city = None
    contact.address = None
    contact.notes_summary = None
    contact.assigned_user_id = None
    contact.deleted_at = utcnow()

    db.add(AuditLog(tenant_id=contact.tenant_id, actor_user_id=actor_user_id, action="anonymize_contact", target_type="contact", target_id=contact.id, detail=None))
    db.commit()
