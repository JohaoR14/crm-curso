"""Dramatiq entry points for production workers.

The HTTP process can continue using FastAPI BackgroundTasks locally. In production,
start Dramatiq with this module and route webhook/outbound jobs through these actors.
"""
import dramatiq
from dramatiq.brokers.redis import RedisBroker
from dramatiq.middleware import Middleware
from .config import get_settings


class PeriodicSchedulerMiddleware(Middleware):
    """Arranca el programador de tareas periódicas (app/scheduler.py) cuando
    cada proceso del worker termina de iniciar. La lista de tareas está en
    ``app.scheduler.PERIODIC_TASKS``; un candado en Redis evita que corran
    dos veces aunque Dramatiq levante varios procesos."""

    def after_worker_boot(self, broker, worker):
        from .scheduler import scheduler
        scheduler.start()

    def before_worker_shutdown(self, broker, worker):
        from .scheduler import scheduler
        scheduler.stop()


broker = RedisBroker(url=get_settings().redis_url)
broker.add_middleware(PeriodicSchedulerMiddleware())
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
    """Se mantiene por compatibilidad (encolable a mano). El programador de
    app/scheduler.py ya llama a la misma lógica cada 30 s."""
    from .services.flow_engine.timers import run_flow_timers
    run_flow_timers()
