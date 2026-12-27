from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Conversation, User


def pick_agent(db: Session, tenant_id: str) -> str | None:
    agents = db.scalars(
        select(User).where(
            User.tenant_id == tenant_id,
            User.role == "agent",
            User.is_active.is_(True),
        )
    ).all()
    if not agents:
        return None

    load = dict(
        db.execute(
            select(Conversation.assigned_user_id, func.count(Conversation.id))
            .where(
                Conversation.tenant_id == tenant_id,
                Conversation.status == "open",
                Conversation.assigned_user_id.isnot(None),
            )
            .group_by(Conversation.assigned_user_id)
        ).all()
    )

    return min(agents, key=lambda a: load.get(a.id, 0)).id


def assign_conversation(db: Session, conversation: Conversation) -> str | None:
    agent_id = pick_agent(db, conversation.tenant_id)
    if agent_id:
        conversation.assigned_user_id = agent_id
    return agent_id
