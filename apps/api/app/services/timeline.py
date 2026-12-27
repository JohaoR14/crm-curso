import base64
from datetime import datetime
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from ..models import Channel, Contact, ContactNote, Conversation, Message
from ..schemas import TimelineEvent

# How many rows to pull from each source table before merge-sorting — generous
# enough that a page of `limit` mixed events is always complete, without
# scanning the whole history for an active contact.
FETCH_MULTIPLIER = 3


def _encode(occurred_at, kind: str, key: str) -> str:
    return base64.urlsafe_b64encode(f"{occurred_at.isoformat()}|{kind}|{key}".encode()).decode()


def _decode(cursor: str) -> tuple[str, str, str]:
    raw = base64.urlsafe_b64decode(cursor.encode()).decode()
    occurred_at, kind, key = raw.split("|", 2)
    return occurred_at, kind, key


def get_timeline(db: Session, contact: Contact, filter: str, cursor: str | None, limit: int) -> tuple[list[TimelineEvent], str | None]:
    events: list[TimelineEvent] = []

    if filter in ("all", "conversations"):
        # One entry per conversation thread (with its last message as a preview
        # and a jump-in link), not one per message — a contact who exchanged 40
        # messages across 3 chats should show 3 timeline rows, not 40.
        last_message = (
            select(Message.conversation_id, func.max(Message.created_at).label("last_at"))
            .where(Message.tenant_id == contact.tenant_id)
            .group_by(Message.conversation_id)
            .subquery()
        )
        counts = select(Message.conversation_id, func.count().label("n")).where(Message.tenant_id == contact.tenant_id).group_by(Message.conversation_id).subquery()
        rows = db.execute(
            select(Conversation, Channel.display_name, last_message.c.last_at, counts.c.n)
            .join(Channel, Channel.id == Conversation.channel_id)
            .join(last_message, last_message.c.conversation_id == Conversation.id)
            .join(counts, counts.c.conversation_id == Conversation.id)
            .where(Conversation.contact_id == contact.id, Conversation.tenant_id == contact.tenant_id)
            .order_by(last_message.c.last_at.desc())
            .limit(limit * FETCH_MULTIPLIER)
        ).all()
        for conversation, channel_name, last_at, count in rows:
            last = db.scalar(select(Message).where(Message.conversation_id == conversation.id).order_by(Message.created_at.desc()).limit(1))
            events.append(
                TimelineEvent(
                    type="conversation",
                    occurred_at=last_at,
                    title=f"Conversación por {channel_name}",
                    summary=(last.content[:140] if last else ""),
                    link=f"/conversations/{conversation.id}",
                    message_count=count,
                )
            )

    if filter in ("all", "notes"):
        notes = db.scalars(
            select(ContactNote).where(ContactNote.contact_id == contact.id, ContactNote.tenant_id == contact.tenant_id).order_by(ContactNote.created_at.desc()).limit(limit * FETCH_MULTIPLIER)
        ).all()
        for note in notes:
            events.append(TimelineEvent(type="note", occurred_at=note.created_at, title="Nota interna", summary=note.body[:140], link=None))

    events.sort(key=lambda e: e.occurred_at, reverse=True)

    if cursor:
        cursor_at, _kind, _key = _decode(cursor)
        cursor_dt = datetime.fromisoformat(cursor_at)
        events = [e for e in events if e.occurred_at.replace(tzinfo=None) < cursor_dt.replace(tzinfo=None)]

    page = events[:limit]
    next_cursor = _encode(page[-1].occurred_at, page[-1].type, page[-1].link or page[-1].title) if len(page) == limit and len(events) > limit else None
    return page, next_cursor
