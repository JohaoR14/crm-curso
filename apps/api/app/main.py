import asyncio
import logging
import socket
import time
import traceback
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path

# Force IPv4 DNS resolution — Docker containers often have broken IPv6 routing
_original_getaddrinfo = socket.getaddrinfo
def _ipv4_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    return _original_getaddrinfo(host, port, socket.AF_INET, type, proto, flags)
socket.getaddrinfo = _ipv4_getaddrinfo
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func
from .config import get_settings, check_production_secret
from .db import Base, engine, SessionLocal
from .realtime import redis_listener, set_main_loop
from .routers import attachments, auth, automations, conversations, crm, profiles, reports, scheduling, settings, setup, templates, users, wa_flow_endpoint, wa_flows, webhooks
from .seed import seed_profiles

UPLOAD_DIR = Path(__file__).resolve().parent.parent / "uploads"


@asynccontextmanager
async def lifespan(_: FastAPI):
    check_production_secret()
    # El esquema lo crean las migraciones (`alembic upgrade head`, lo corre el contenedor al
    # arrancar). En desarrollo con SQLite, create_all crea las tablas que falten.
    if engine.url.get_backend_name() == "sqlite":
        Base.metadata.create_all(bind=engine)
    seed_profiles()
    # Reintentar webhooks que quedaron sin procesar del arranque anterior
    import logging as _logging
    _log = _logging.getLogger("app.startup")
    try:
        from .models import WebhookEvent
        from sqlalchemy import select as _startup_sel
        with SessionLocal() as _sdb:
            pending = _sdb.scalar(
                _startup_sel(func.count()).select_from(WebhookEvent)
                .where(WebhookEvent.processed == False, WebhookEvent.error.is_(None))
            ) or 0
            failed = _sdb.scalar(
                _startup_sel(func.count()).select_from(WebhookEvent)
                .where(WebhookEvent.processed == False, WebhookEvent.error.isnot(None))
            ) or 0
            if pending:
                _log.warning("Hay %d webhooks pendientes de procesar (quedaron del arranque anterior)", pending)
                unprocessed = _sdb.scalars(
                    _startup_sel(WebhookEvent)
                    .where(WebhookEvent.processed == False, WebhookEvent.error.is_(None))
                    .order_by(WebhookEvent.created_at)
                    .limit(100)
                ).all()
                import json as _json
                from .services.conversations import process_webhook as _pw
                for evt in unprocessed:
                    try:
                        _pw(evt.channel_id, _json.loads(evt.payload), evt.id)
                    except Exception:
                        _log.exception("Reintento fallido para webhook %s", evt.id)
                _log.info("Reintentos de webhooks pendientes completados")
            if failed:
                _log.warning("Hay %d webhooks con error pendientes (tabla webhook_events)", failed)
    except Exception:
        _log.exception("Error al verificar webhooks pendientes al arranque")
    set_main_loop(asyncio.get_running_loop())
    _listener_task = asyncio.create_task(redis_listener())
    try:
        yield
    finally:
        _listener_task.cancel()


app = FastAPI(title="CRM API", version="0.1.0", lifespan=lifespan)
_settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=_settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

logger = logging.getLogger("app")


@app.exception_handler(Exception)
async def _unhandled_exception_handler(request: Request, exc: Exception):
    logger.error("Unhandled %s on %s %s: %s", type(exc).__name__, request.method, request.url.path, exc)
    traceback.print_exc()
    origin = request.headers.get("origin", "")
    headers: dict[str, str] = {}
    if origin and origin in _settings.cors_origin_list:
        headers = {"Access-Control-Allow-Origin": origin, "Access-Control-Allow-Credentials": "true", "Vary": "Origin"}
    return JSONResponse({"detail": str(exc)}, status_code=500, headers=headers)


request_windows: dict[str, deque[float]] = defaultdict(deque)


def _cors_headers_for(request: Request) -> dict[str, str]:
    """CORSMiddleware never sees a response returned directly from this
    middleware — it sits inside CORSMiddleware's wrapped app, but a response
    built here short-circuits before CORSMiddleware's send-wrapping takes
    effect, so a 429 would reach `fetch()` as a network failure. Add the same
    headers by hand so a 429 is still a normal, readable response."""
    origin = request.headers.get("origin")
    if not origin:
        return {}
    allowed = origin in _settings.cors_origin_list
    if not allowed:
        return {}
    return {"Access-Control-Allow-Origin": origin, "Access-Control-Allow-Credentials": "true", "Vary": "Origin"}


@app.middleware("http")
async def rate_limit(request: Request, call_next):
    ip = request.client.host if request.client else "unknown"
    path = request.url.path
    if path.startswith("/api/webhooks"):
        # Meta envía los webhooks de TODOS los canales desde unas pocas IPs: el cupo va por canal
        # (la ruta incluye el channel_id).
        key = f"wh:{path}"
    else:
        key = ip
    now = time.monotonic()
    window = request_windows[key]
    while window and now - window[0] > 60:
        window.popleft()
    limit = 300
    if len(window) >= limit:
        return JSONResponse(
            {"detail": "Demasiadas solicitudes. Intenta nuevamente en un minuto."},
            status_code=429,
            headers=_cors_headers_for(request),
        )
    window.append(now)
    return await call_next(request)


@app.get("/health")
def health() -> dict:
    from .models import Channel
    from .secrets import decrypt_credentials
    warnings = []
    from sqlalchemy import select as _sel
    try:
        with SessionLocal() as db:
            db.execute(_sel(Channel).limit(1))
    except Exception as e:
        warnings.append(f"db: {e}")
    try:
        with SessionLocal() as db:
            channels = db.scalars(_sel(Channel).where(Channel.credentials_encrypted.isnot(None)).limit(5)).all()
            for ch in channels:
                creds = decrypt_credentials(ch.credentials_encrypted)
                if not creds.get("access_token"):
                    warnings.append(f"Canal {ch.display_name} ({ch.id[:8]}): sin access_token")
    except Exception:
        pass
    return {"status": "degraded" if warnings else "ok", "warnings": warnings}


UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")


app.include_router(setup.router)
app.include_router(auth.router)
app.include_router(conversations.router)
app.include_router(attachments.router)
app.include_router(crm.router)
app.include_router(webhooks.router)
app.include_router(settings.router)
app.include_router(users.router)
app.include_router(profiles.router)
app.include_router(reports.router)
app.include_router(templates.router)
app.include_router(wa_flows.router)
app.include_router(automations.router)
app.include_router(wa_flow_endpoint.router)
app.include_router(scheduling.router)
app.include_router(scheduling.public_router)
