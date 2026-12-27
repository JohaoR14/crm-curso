"""Dramatiq entry points for production workers.

The HTTP process can continue using FastAPI BackgroundTasks locally. In production,
start Dramatiq with this module and route webhook/outbound jobs through these actors.
"""
import dramatiq
from dramatiq.brokers.redis import RedisBroker
from .config import get_settings

broker = RedisBroker(url=get_settings().redis_url)
dramatiq.set_broker(broker)


@dramatiq.actor(max_retries=5, min_backoff=1000, max_backoff=60000)
def process_webhook_job(channel_id: str, payload: dict) -> None:
    from .services.conversations import process_webhook
    process_webhook(channel_id, payload)


@dramatiq.actor(max_retries=5, min_backoff=1000, max_backoff=60000)
def send_message_job(message_id: str) -> None:
    from .services.conversations import send_queued_message
    send_queued_message(message_id)


@dramatiq.actor(max_retries=1, min_backoff=5000, max_backoff=60000)
def sync_google_calendars() -> None:
    from .db import get_db
    from .services.google_calendar import sync_all_connections
    db = next(get_db())
    try:
        sync_all_connections(db)
    finally:
        db.close()


@dramatiq.actor(max_retries=1, min_backoff=5000, max_backoff=30000)
def check_flow_expirations() -> None:
    from sqlalchemy import select
    from .db import get_db
    from .models import FlowExecution, utcnow

    db = next(get_db())
    try:
        now = utcnow()
        expired = db.execute(
            select(FlowExecution).where(
                FlowExecution.status.in_(["running", "waiting"]),
                FlowExecution.expires_at <= now,
            )
        ).scalars().all()
        for ex in expired:
            ex.status = "expired"
        if expired:
            db.commit()
    finally:
        db.close()
