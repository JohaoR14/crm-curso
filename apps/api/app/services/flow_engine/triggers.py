"""Match incoming messages to active conversation flows.

Trigger types: keyword, new_conversation, ad_referral, manual.
"""
import json
import logging
from sqlalchemy import select
from sqlalchemy.orm import Session
from ...models import ConversationFlow, Conversation

logger = logging.getLogger(__name__)


def match_flow(db: Session, tenant_id: str, conversation: Conversation, text: str, *, referral: dict | None = None) -> ConversationFlow | None:
    flows = db.execute(
        select(ConversationFlow).where(
            ConversationFlow.tenant_id == tenant_id,
            ConversationFlow.status == "active",
        )
    ).scalars().all()

    for flow in flows:
        trigger_type = flow.trigger_type
        config = json.loads(flow.trigger_config_json) if flow.trigger_config_json else {}

        if trigger_type == "keyword":
            keywords = config.get("keywords", [])
            if any(kw.lower() in text.lower() for kw in keywords if kw):
                return flow

        elif trigger_type == "new_conversation":
            from ...models import Message
            from sqlalchemy import func
            msg_count = db.scalar(
                select(func.count()).select_from(Message).where(
                    Message.conversation_id == conversation.id,
                    Message.direction == "inbound",
                )
            ) or 0
            if msg_count <= 1:
                return flow

        elif trigger_type == "ad_referral":
            if referral and referral.get("source_type") == "ad":
                ad_ids = config.get("ad_ids", [])
                source_id = referral.get("source_id", "")
                if not ad_ids or source_id in ad_ids:
                    return flow

        elif trigger_type == "always":
            return flow

    return None
