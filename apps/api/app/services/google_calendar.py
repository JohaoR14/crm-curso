"""Google Calendar integration: OAuth helpers and bidirectional sync."""
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import (
    Appointment, GoogleCalendarConnection, Tenant, TimeBlock, utcnow,
)
from ..secrets import decrypt_credentials, encrypt_credentials

logger = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/calendar.events", "https://www.googleapis.com/auth/calendar.readonly"]


def _get_oauth_creds(db: Session | None = None, tenant_id: str | None = None) -> tuple[str, str, str]:
    """Return (client_id, client_secret, redirect_uri), checking tenant config first."""
    if db and tenant_id:
        tenant = db.get(Tenant, tenant_id)
        if tenant and tenant.google_oauth_encrypted:
            tc = decrypt_credentials(tenant.google_oauth_encrypted)
            cid = tc.get("client_id", "")
            csec = tc.get("client_secret", "")
            if cid and csec:
                s = get_settings()
                return cid, csec, s.effective_google_redirect_uri
    s = get_settings()
    if not s.google_client_id or not s.google_client_secret:
        raise RuntimeError("Google Calendar no configurado (GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET)")
    return s.google_client_id, s.google_client_secret, s.effective_google_redirect_uri


def get_auth_url(state: str, db: Session | None = None, tenant_id: str | None = None) -> str:
    client_id, _, redirect_uri = _get_oauth_creds(db, tenant_id)
    from urllib.parse import urlencode
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    }
    return f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}"


def exchange_code(code: str, db: Session | None = None, tenant_id: str | None = None) -> dict:
    import httpx
    client_id, client_secret, redirect_uri = _get_oauth_creds(db, tenant_id)
    resp = httpx.post("https://oauth2.googleapis.com/token", data={
        "code": code,
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
    })
    resp.raise_for_status()
    return resp.json()


def _refresh_token(creds: dict, db: Session | None = None, tenant_id: str | None = None) -> dict:
    import httpx
    client_id, client_secret, _ = _get_oauth_creds(db, tenant_id)
    resp = httpx.post("https://oauth2.googleapis.com/token", data={
        "client_id": client_id,
        "client_secret": client_secret,
        "refresh_token": creds["refresh_token"],
        "grant_type": "refresh_token",
    })
    resp.raise_for_status()
    data = resp.json()
    creds["access_token"] = data["access_token"]
    creds["expires_at"] = (datetime.now(timezone.utc) + timedelta(seconds=data.get("expires_in", 3600))).isoformat()
    return creds


def _get_access_token(db: Session, conn: GoogleCalendarConnection) -> str:
    creds = decrypt_credentials(conn.credentials_encrypted)
    expires_at = creds.get("expires_at", "")
    if expires_at:
        try:
            exp = datetime.fromisoformat(expires_at)
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if exp > datetime.now(timezone.utc) + timedelta(minutes=2):
                return creds["access_token"]
        except (ValueError, KeyError):
            pass
    creds = _refresh_token(creds, db=db, tenant_id=conn.tenant_id)
    conn.credentials_encrypted = encrypt_credentials(creds)
    db.commit()
    return creds["access_token"]


def _gcal_request(method: str, url: str, token: str, **kwargs):
    import httpx
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    resp = httpx.request(method, url, headers=headers, **kwargs)
    resp.raise_for_status()
    return resp.json() if resp.content else {}


BASE = "https://www.googleapis.com/calendar/v3"


def sync_appointment_to_google(db: Session, appointment: Appointment) -> str | None:
    conn = db.scalar(
        select(GoogleCalendarConnection).where(
            GoogleCalendarConnection.tenant_id == appointment.tenant_id,
            GoogleCalendarConnection.user_id == appointment.user_id,
            GoogleCalendarConnection.sync_enabled == True,
        )
    )
    if not conn:
        return None

    try:
        token = _get_access_token(db, conn)
    except Exception:
        logger.exception("Failed to get Google access token for user %s", appointment.user_id)
        return None

    calendar_id = conn.calendar_id or "primary"
    contact_name = appointment.contact.name if appointment.contact else "Cliente"
    # Hora con su desfase explícito + la zona horaria del negocio (las fechas se guardan en UTC).
    from .timezones import as_utc, get_tenant_tz
    tz = get_tenant_tz(db, appointment.tenant_id)
    event_body = {
        "summary": appointment.title if not contact_name or contact_name in appointment.title
        else f"{appointment.title} - {contact_name}",
        "description": appointment.notes or "",
        "start": {"dateTime": as_utc(appointment.start_at).astimezone(tz).isoformat(), "timeZone": tz.key},
        "end": {"dateTime": as_utc(appointment.end_at).astimezone(tz).isoformat(), "timeZone": tz.key},
        "reminders": {"useDefault": True},
    }
    if appointment.location:
        event_body["location"] = appointment.location

    try:
        if appointment.google_event_id:
            result = _gcal_request("PUT", f"{BASE}/calendars/{calendar_id}/events/{appointment.google_event_id}", token, json=event_body)
        else:
            result = _gcal_request("POST", f"{BASE}/calendars/{calendar_id}/events", token, json=event_body)
        event_id = result.get("id")
        if event_id and event_id != appointment.google_event_id:
            appointment.google_event_id = event_id
            db.commit()
        return event_id
    except Exception:
        logger.exception("Failed to sync appointment %s to Google Calendar", appointment.id)
        return None


def delete_google_event(db: Session, appointment: Appointment) -> None:
    if not appointment.google_event_id:
        return
    conn = db.scalar(
        select(GoogleCalendarConnection).where(
            GoogleCalendarConnection.tenant_id == appointment.tenant_id,
            GoogleCalendarConnection.user_id == appointment.user_id,
            GoogleCalendarConnection.sync_enabled == True,
        )
    )
    if not conn:
        return
    try:
        token = _get_access_token(db, conn)
        calendar_id = conn.calendar_id or "primary"
        import httpx
        httpx.delete(f"{BASE}/calendars/{calendar_id}/events/{appointment.google_event_id}", headers={"Authorization": f"Bearer {token}"})
    except Exception:
        logger.exception("Failed to delete Google event %s", appointment.google_event_id)


def sync_from_google(db: Session, tenant_id: str, user_id: str) -> int:
    """Only pushes app appointments to Google — does NOT import personal events."""
    conn = db.scalar(
        select(GoogleCalendarConnection).where(
            GoogleCalendarConnection.tenant_id == tenant_id,
            GoogleCalendarConnection.user_id == user_id,
            GoogleCalendarConnection.sync_enabled == True,
        )
    )
    if not conn:
        return 0

    synced = 0
    pending = db.scalars(
        select(Appointment).where(
            Appointment.tenant_id == tenant_id,
            Appointment.user_id == user_id,
            Appointment.status.in_(["scheduled", "confirmed"]),
            Appointment.google_event_id.is_(None),
        )
    ).all()
    for appt in pending:
        try:
            sync_appointment_to_google(db, appt)
            synced += 1
        except Exception:
            logger.exception("Failed to sync appointment %s", appt.id)

    conn.last_synced_at = utcnow()
    db.commit()
    return synced


def sync_all_connections(db: Session) -> int:
    connections = db.scalars(
        select(GoogleCalendarConnection).where(GoogleCalendarConnection.sync_enabled == True)
    ).all()
    total = 0
    for conn in connections:
        total += sync_from_google(db, conn.tenant_id, conn.user_id)
    return total
