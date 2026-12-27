import asyncio
import json
import logging
from collections import defaultdict
from typing import Any

import redis
import redis.asyncio as aioredis

from .config import get_settings

logger = logging.getLogger(__name__)

# Single channel all processes publish to. Events carry their tenant_id in the
# payload so the API-side listener can route them to the right SSE subscribers.
CHANNEL = "realtime:events"

# Local registry of SSE subscriber queues, keyed by tenant. Only the API process
# that holds the open SSE connections uses this; the worker never touches it.
subscribers: dict[str, set[asyncio.Queue[dict[str, Any]]]] = defaultdict(set)

_main_loop: asyncio.AbstractEventLoop | None = None
_sync_redis: redis.Redis | None = None


def set_main_loop(loop: asyncio.AbstractEventLoop) -> None:
    global _main_loop
    _main_loop = loop


def _get_sync_redis() -> redis.Redis | None:
    global _sync_redis
    if _sync_redis is None:
        try:
            _sync_redis = redis.Redis.from_url(get_settings().redis_url)
        except Exception:
            logger.exception("No se pudo crear el cliente Redis de realtime")
            return None
    return _sync_redis


async def publish(tenant_id: str, event: dict[str, Any]) -> None:
    """Deliver an event to all local SSE subscriber queues for a tenant."""
    for queue in list(subscribers.get(tenant_id, set())):
        await queue.put(event)


def publish_threadsafe(tenant_id: str, event: dict[str, Any]) -> None:
    """Publish an event from any process or thread.

    Events go through Redis so that those emitted by the Dramatiq worker (a
    separate process) still reach the SSE
    clients connected to the API process. If Redis is unavailable, falls back to
    same-process delivery via the captured main loop."""
    payload = json.dumps({"tenant_id": tenant_id, "event": event})
    client = _get_sync_redis()
    if client is not None:
        try:
            client.publish(CHANNEL, payload)
            return
        except Exception:
            logger.exception("Falló la publicación a Redis; usando fallback local")
    if _main_loop is not None:
        asyncio.run_coroutine_threadsafe(publish(tenant_id, event), _main_loop)


async def redis_listener() -> None:
    """Runs in the API process: subscribes to the Redis channel and forwards
    every event to the local SSE subscriber queues. Reconnects on failure."""
    settings = get_settings()
    while True:
        try:
            client = aioredis.from_url(settings.redis_url)
            pubsub = client.pubsub()
            await pubsub.subscribe(CHANNEL)
            logger.info("Realtime: suscrito al canal Redis '%s'", CHANNEL)
            async for message in pubsub.listen():
                if message.get("type") != "message":
                    continue
                try:
                    data = json.loads(message["data"])
                    await publish(data["tenant_id"], data["event"])
                except Exception:
                    logger.exception("Error procesando evento realtime de Redis")
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("El listener de Redis cayó; reconectando en 2s")
            await asyncio.sleep(2)


async def stream(tenant_id: str):
    queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
    subscribers[tenant_id].add(queue)
    try:
        while True:
            yield await queue.get()
    finally:
        subscribers[tenant_id].discard(queue)
