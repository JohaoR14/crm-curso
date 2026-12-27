import csv
import io
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from ..auth import get_current_user
from ..db import get_db
from ..models import Consent, Contact, ContactNote, ContactTag, Tag, User, utcnow
from ..phone import InvalidPhoneError, normalize_phone_pe
from ..schemas import (
    AttributeDefinitionCreateRequest,
    AttributeDefinitionOut,
    BulkActionRequest,
    ConsentCreateRequest,
    ConsentOut,
    ContactAttributeOut,
    ContactAttributeSetRequest,
    ContactCreateRequest,
    ContactDataExport,
    ContactDetailOut,
    ContactListResponse,
    ContactNoteCreateRequest,
    ContactNoteOut,
    ContactUpdateRequest,
    DuplicateGroup,
    MergeRequest,
    PipelineStageOut,
    SavedSegmentCreateRequest,
    SavedSegmentOut,
    TagCreateRequest,
    TagOut,
    TagUpdateRequest,
    TimelineResponse,
)
from ..services import crm as crm_service
from ..services.crm import ContactFilters, list_contacts, to_contact_detail
from ..services.timeline import get_timeline

router = APIRouter(prefix="/api/crm", tags=["crm"])


def require_admin(user: User) -> None:
    if user.role not in {"owner", "admin"}:
        raise HTTPException(403, "Solo un administrador puede realizar esta acción")


def _get_contact(db: Session, user: User, contact_id: str) -> Contact:
    contact = db.scalar(select(Contact).where(Contact.id == contact_id, Contact.tenant_id == user.tenant_id, Contact.deleted_at.is_(None)))
    if not contact:
        raise HTTPException(404, "Contacto no encontrado")
    return contact


# --- Contacts ---


@router.get("/contacts", response_model=ContactListResponse)
def get_contacts(
    q: str | None = None,
    tag_id: str | None = None,
    channel: str | None = None,
    consent_status: str | None = None,
    assigned_user_id: str | None = None,
    city: str | None = None,
    pipeline_stage: str | None = None,
    cursor: str | None = None,
    limit: int = Query(9, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    filters = ContactFilters(
        q=q, tag_id=tag_id, channel=channel, consent_status=consent_status, assigned_user_id=assigned_user_id, city=city, pipeline_stage=pipeline_stage, cursor=cursor, limit=limit
    )
    items, total, next_cursor = list_contacts(db, user.tenant_id, filters)
    return ContactListResponse(items=items, total=total, next_cursor=next_cursor)


@router.get("/pipeline-stages", response_model=list[PipelineStageOut])
def get_pipeline_stages(user: User = Depends(get_current_user)):
    return [PipelineStageOut(value=v, label=l) for v, l in crm_service.PIPELINE_STAGES]


@router.get("/contacts/export")
def export_contacts(
    q: str | None = None,
    tag_id: str | None = None,
    channel: str | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_admin(user)
    filters = ContactFilters(q=q, tag_id=tag_id, channel=channel, limit=10000)
    items, _total, _cursor = list_contacts(db, user.tenant_id, filters)

    def escape_formula(value: str) -> str:
        # Prevents CSV formula injection when the export is opened in a spreadsheet.
        return "'" + value if value and value[0] in ("=", "+", "-", "@") else value

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["nombre", "telefono", "correo", "ciudad", "canales", "etiquetas", "etapa", "consentimiento"])
    for c in items:
        writer.writerow(
            [
                escape_formula(c.name),
                c.phone_e164 or "",
                c.email or "",
                c.city or "",
                "|".join(c.channels),
                "|".join(t.name for t in c.tags),
                c.pipeline_stage,
                c.consent_status,
            ]
        )
    buffer.seek(0)
    return StreamingResponse(buffer, media_type="text/csv", headers={"Content-Disposition": "attachment; filename=contactos.csv"})


@router.get("/contacts/duplicates", response_model=list[DuplicateGroup])
def get_duplicate_groups(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_admin(user)
    return crm_service.find_duplicate_groups(db, user.tenant_id)


@router.post("/contacts", response_model=ContactDetailOut)
def create_contact(data: ContactCreateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    contact = Contact(tenant_id=user.tenant_id, external_id=f"manual-{utcnow().timestamp()}", source="manual", customer_since=utcnow(), **data.model_dump())
    if contact.phone:
        try:
            contact.phone_e164 = normalize_phone_pe(contact.phone)
        except InvalidPhoneError as exc:
            raise HTTPException(422, str(exc)) from exc
    db.add(contact)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Ya existe un contacto con ese teléfono en este negocio. Revisa Contactos > Segmentos > Duplicados.")
    db.refresh(contact)
    return to_contact_detail(db, contact)


@router.get("/contacts/{contact_id}", response_model=ContactDetailOut)
def get_contact(contact_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return to_contact_detail(db, _get_contact(db, user, contact_id))


@router.get("/contacts/{contact_id}/conversation")
def get_contact_conversation(contact_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Conversación a abrir desde el CRM ("Abrir chat"): la abierta más
    reciente del contacto; si no hay, la última cerrada."""
    from ..models import Conversation
    from ..permissions import get_level
    contact = _get_contact(db, user, contact_id)
    query = select(Conversation).where(Conversation.tenant_id == user.tenant_id, Conversation.contact_id == contact.id)
    if get_level(user) == "agent":
        query = query.where(Conversation.assigned_user_id == user.id)
    rows = db.scalars(query.order_by(Conversation.updated_at.desc())).all()
    if not rows:
        raise HTTPException(404, "Este contacto todavía no tiene conversaciones")
    chosen = next((c for c in rows if c.status != "closed"), rows[0])
    return {"conversation_id": chosen.id, "status": chosen.status}


@router.patch("/contacts/{contact_id}", response_model=ContactDetailOut)
def update_contact(contact_id: str, data: ContactUpdateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    contact = _get_contact(db, user, contact_id)
    changes = data.model_dump(exclude_unset=True)
    if "phone" in changes and changes["phone"]:
        try:
            changes["phone_e164"] = normalize_phone_pe(changes["phone"])
        except InvalidPhoneError as exc:
            raise HTTPException(422, str(exc)) from exc
    for field, value in changes.items():
        setattr(contact, field, value)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Ya existe otro contacto con ese teléfono en este negocio.")
    db.refresh(contact)
    return to_contact_detail(db, contact)


@router.delete("/contacts/{contact_id}")
def delete_contact(contact_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Right to erasure (Ley 29733): anonymizes personal data, keeps sales
    aggregates, deletes message content — see services/crm.anonymize_contact."""
    require_admin(user)
    contact = _get_contact(db, user, contact_id)
    crm_service.anonymize_contact(db, contact, user.id)
    return {"status": "anonymized"}


@router.get("/contacts/{contact_id}/data-export", response_model=ContactDataExport)
def export_contact_data(contact_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Right to access/portability (Ley 29733): full JSON export of everything
    held about this contact."""
    contact = _get_contact(db, user, contact_id)
    return crm_service.build_data_export(db, contact)


# --- Timeline ---


@router.get("/contacts/{contact_id}/timeline", response_model=TimelineResponse)
def get_contact_timeline(
    contact_id: str,
    filter: str = Query("all", pattern="^(all|conversations|notes)$"),
    cursor: str | None = None,
    limit: int = Query(20, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    contact = _get_contact(db, user, contact_id)
    items, next_cursor = get_timeline(db, contact, filter, cursor, limit)
    return TimelineResponse(items=items, next_cursor=next_cursor)


# --- Notes ---


@router.get("/contacts/{contact_id}/notes", response_model=list[ContactNoteOut])
def get_notes(contact_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return crm_service.list_notes(db, _get_contact(db, user, contact_id))


@router.post("/contacts/{contact_id}/notes", response_model=ContactNoteOut)
def add_note(contact_id: str, data: ContactNoteCreateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    contact = _get_contact(db, user, contact_id)
    note = ContactNote(tenant_id=user.tenant_id, contact_id=contact.id, author_id=user.id, body=data.body)
    db.add(note)
    db.commit()
    db.refresh(note)
    return note


# --- Custom attributes ---


@router.get("/attributes", response_model=list[AttributeDefinitionOut])
def get_attribute_definitions(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return crm_service.list_attribute_definitions(db, user.tenant_id)


@router.post("/attributes", response_model=AttributeDefinitionOut)
def create_attribute_definition(data: AttributeDefinitionCreateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return crm_service.create_attribute_definition(db, user.tenant_id, data)


@router.get("/contacts/{contact_id}/attributes", response_model=list[ContactAttributeOut])
def get_contact_attributes(contact_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return crm_service.list_contact_attributes(db, _get_contact(db, user, contact_id))


@router.put("/contacts/{contact_id}/attributes/{definition_id}", response_model=ContactAttributeOut)
def set_contact_attribute(contact_id: str, definition_id: str, data: ContactAttributeSetRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    contact = _get_contact(db, user, contact_id)
    return crm_service.set_contact_attribute(db, contact, definition_id, data.value)


# --- Consents ---


@router.get("/contacts/{contact_id}/consents", response_model=list[ConsentOut])
def list_consents(contact_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    contact = _get_contact(db, user, contact_id)
    rows = db.scalars(select(Consent).where(Consent.tenant_id == user.tenant_id, Consent.contact_id == contact.id).order_by(Consent.created_at.desc())).all()
    return rows


@router.post("/contacts/{contact_id}/consents", response_model=ConsentOut)
def add_consent(contact_id: str, data: ConsentCreateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    contact = _get_contact(db, user, contact_id)
    consent = Consent(tenant_id=user.tenant_id, contact_id=contact.id, recorded_by=user.id, **data.model_dump())
    db.add(consent)
    db.commit()
    db.refresh(consent)
    return consent


# --- Tags ---


@router.get("/tags", response_model=list[TagOut])
def list_tags(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.scalars(select(Tag).where(Tag.tenant_id == user.tenant_id).order_by(Tag.name)).all()


@router.post("/tags", response_model=TagOut)
def create_tag(data: TagCreateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_admin(user)
    if db.scalar(select(Tag).where(Tag.tenant_id == user.tenant_id, Tag.name == data.name)):
        raise HTTPException(409, "Ya existe una etiqueta con ese nombre")
    tag = Tag(tenant_id=user.tenant_id, **data.model_dump())
    db.add(tag)
    db.commit()
    db.refresh(tag)
    return tag


@router.patch("/tags/{tag_id}", response_model=TagOut)
def update_tag(tag_id: str, data: TagUpdateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_admin(user)
    tag = db.scalar(select(Tag).where(Tag.id == tag_id, Tag.tenant_id == user.tenant_id))
    if not tag:
        raise HTTPException(404, "Etiqueta no encontrada")
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(tag, field, value)
    db.commit()
    db.refresh(tag)
    return tag


@router.delete("/tags/{tag_id}")
def delete_tag(tag_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_admin(user)
    tag = db.scalar(select(Tag).where(Tag.id == tag_id, Tag.tenant_id == user.tenant_id))
    if not tag:
        raise HTTPException(404, "Etiqueta no encontrada")
    affected = db.scalar(select(ContactTag).where(ContactTag.tag_id == tag_id).limit(1))
    db.query(ContactTag).filter(ContactTag.tag_id == tag_id).delete()
    db.delete(tag)
    db.commit()
    return {"status": "deleted", "had_assignments": bool(affected)}


@router.post("/contacts/{contact_id}/tags/{tag_id}")
def assign_tag(contact_id: str, tag_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    contact = _get_contact(db, user, contact_id)
    tag = db.scalar(select(Tag).where(Tag.id == tag_id, Tag.tenant_id == user.tenant_id))
    if not tag:
        raise HTTPException(404, "Etiqueta no encontrada")
    if not db.scalar(select(ContactTag).where(ContactTag.contact_id == contact.id, ContactTag.tag_id == tag_id)):
        db.add(ContactTag(tenant_id=user.tenant_id, contact_id=contact.id, tag_id=tag_id))
        contact.updated_at = utcnow()
        db.commit()
    return {"status": "assigned"}


@router.delete("/contacts/{contact_id}/tags/{tag_id}")
def remove_tag(contact_id: str, tag_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    contact = _get_contact(db, user, contact_id)
    db.query(ContactTag).filter(ContactTag.contact_id == contact.id, ContactTag.tag_id == tag_id).delete()
    contact.updated_at = utcnow()
    db.commit()
    return {"status": "removed"}


# --- Bulk actions ---


@router.post("/contacts/bulk")
def bulk_action(data: BulkActionRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    contacts = db.scalars(select(Contact).where(Contact.id.in_(data.ids), Contact.tenant_id == user.tenant_id)).all()
    if data.action == "add_tag":
        if not data.tag_id:
            raise HTTPException(422, "Falta tag_id")
        # Brecha 1: validar que la etiqueta pertenezca al tenant
        tag = db.scalar(select(Tag).where(Tag.id == data.tag_id, Tag.tenant_id == user.tenant_id))
        if not tag:
            raise HTTPException(404, "Etiqueta no encontrada")
        for c in contacts:
            if not db.scalar(select(ContactTag).where(ContactTag.contact_id == c.id, ContactTag.tag_id == data.tag_id)):
                db.add(ContactTag(tenant_id=user.tenant_id, contact_id=c.id, tag_id=data.tag_id))
            c.updated_at = utcnow()
    elif data.action == "remove_tag":
        if not data.tag_id:
            raise HTTPException(422, "Falta tag_id")
        tag = db.scalar(select(Tag).where(Tag.id == data.tag_id, Tag.tenant_id == user.tenant_id))
        if not tag:
            raise HTTPException(404, "Etiqueta no encontrada")
        db.query(ContactTag).filter(ContactTag.contact_id.in_([c.id for c in contacts]), ContactTag.tag_id == data.tag_id).delete(synchronize_session=False)
        for c in contacts:
            c.updated_at = utcnow()
    elif data.action == "assign_user":
        # Brecha 2: validar que el usuario pertenezca al tenant
        if data.user_id:
            target_user = db.scalar(select(User).where(User.id == data.user_id, User.tenant_id == user.tenant_id))
            if not target_user:
                raise HTTPException(404, "Usuario no encontrado")
        for c in contacts:
            c.assigned_user_id = data.user_id
            c.updated_at = utcnow()
    db.commit()
    return {"status": "ok", "affected": len(contacts)}


# --- Saved segments (C5) ---


@router.get("/segments", response_model=list[SavedSegmentOut])
def get_segments(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return crm_service.list_segments(db, user.tenant_id)


@router.post("/segments", response_model=SavedSegmentOut)
def create_segment(data: SavedSegmentCreateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return crm_service.create_segment(db, user.tenant_id, user.id, data.name, data.filter, data.shared)


@router.delete("/segments/{segment_id}")
def delete_segment(segment_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    crm_service.delete_segment(db, user.tenant_id, segment_id)
    return {"status": "deleted"}


# --- Merge (C5) — duplicate GET moved above, next to the other static /contacts
# paths: FastAPI matches routes in declaration order, so a GET here would
# otherwise be shadowed by GET /contacts/{contact_id}.


@router.post("/contacts/merge", response_model=ContactDetailOut)
def merge_contacts(data: MergeRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_admin(user)
    if not data.confirm:
        raise HTTPException(422, "Debes confirmar la unificación: es irreversible")
    keep = crm_service.merge_contacts(db, user.tenant_id, user.id, data.keep_id, data.merge_ids)
    return to_contact_detail(db, keep)
