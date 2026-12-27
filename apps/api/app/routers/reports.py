from datetime import datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.orm import Session
from ..auth import get_current_user
from ..db import get_db
from ..models import User

router = APIRouter(prefix="/api/reports", tags=["reports"])


DEFAULT_TZ = "America/Lima"


def _tenant_tz(db: Session, tenant_id: str) -> tzinfo:
    """Zona horaria del negocio (Tenant.timezone si existe; si no, Lima)."""
    from ..models import Tenant
    tenant = db.get(Tenant, tenant_id)
    name = getattr(tenant, "timezone", None) or DEFAULT_TZ
    try:
        return ZoneInfo(name)
    except Exception:
        try:
            return ZoneInfo(DEFAULT_TZ)
        except Exception:
            return timezone(timedelta(hours=-5))


def _parse_range(start_str: str | None, end_str: str | None, tz: tzinfo = timezone.utc) -> tuple[datetime, datetime]:
    """Las fechas (YYYY-MM-DD) son días del negocio: van de 00:00 a 24:00 en su
    zona horaria. Devuelve el rango en UTC."""
    now = datetime.now(timezone.utc)
    if start_str:
        start = datetime.fromisoformat(start_str[:10]).replace(tzinfo=tz)
    else:
        start = now.astimezone(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    if end_str:
        end = datetime.fromisoformat(end_str[:10]).replace(tzinfo=tz) + timedelta(days=1)
    else:
        end = now
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc)


def _crm(db: Session, tid: str, start: datetime, end: datetime, tz: tzinfo = timezone.utc) -> dict:
    p = {"tid": tid, "start": start.isoformat(), "end": end.isoformat()}

    funnel = {}
    for r in db.execute(text(
        "SELECT pipeline_stage, COUNT(*) as cnt FROM contacts WHERE tenant_id=:tid AND deleted_at IS NULL GROUP BY pipeline_stage"
    ), {"tid": tid}):
        funnel[r.pipeline_stage or "nuevo"] = r.cnt

    total_contacts = sum(funnel.values())
    ganados = funnel.get("ganado", 0)
    conv_rate = round(ganados / total_contacts * 100, 1) if total_contacts > 0 else 0

    new_contacts = db.execute(text(
        "SELECT COUNT(*) FROM contacts WHERE tenant_id=:tid AND deleted_at IS NULL AND created_at>=:start AND created_at<:end"
    ), p).scalar() or 0

    # Agrupado por día del negocio (no por día UTC).
    daily: dict[str, int] = {}
    for r in db.execute(text(
        "SELECT created_at FROM contacts "
        "WHERE tenant_id=:tid AND deleted_at IS NULL AND created_at>=:start AND created_at<:end"
    ), p):
        created = r.created_at
        if isinstance(created, str):
            created = datetime.fromisoformat(created)
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        key = created.astimezone(tz).date().isoformat()
        daily[key] = daily.get(key, 0) + 1
    new_daily = [{"date": d, "count": daily[d]} for d in sorted(daily)]

    by_city = []
    for r in db.execute(text(
        "SELECT city, COUNT(*) as cnt FROM contacts WHERE tenant_id=:tid AND deleted_at IS NULL AND city IS NOT NULL AND city!='' "
        "GROUP BY city ORDER BY cnt DESC LIMIT 10"
    ), {"tid": tid}):
        by_city.append({"city": r.city, "count": r.cnt})

    by_channel = []
    for r in db.execute(text(
        "SELECT channel_type, COUNT(DISTINCT contact_id) as cnt FROM contact_identities "
        "WHERE tenant_id=:tid GROUP BY channel_type ORDER BY cnt DESC"
    ), {"tid": tid}):
        by_channel.append({"channel": r.channel_type, "count": r.cnt})

    return {
        "funnel": funnel,
        "conversion_rate": conv_rate,
        "new_contacts": new_contacts,
        "new_contacts_daily": new_daily,
        "by_city": by_city,
        "by_channel": by_channel,
    }


def _agents(db: Session, tid: str, start: datetime, end: datetime) -> dict:
    p = {"tid": tid, "start": start.isoformat(), "end": end.isoformat()}

    convos = []
    for r in db.execute(text(
        "SELECT u.email, COUNT(*) as total, "
        "SUM(CASE WHEN cv.status='closed' THEN 1 ELSE 0 END) as closed "
        "FROM conversations cv JOIN users u ON cv.assigned_user_id=u.id "
        "WHERE cv.tenant_id=:tid AND cv.updated_at>=:start AND cv.updated_at<:end "
        "GROUP BY u.id, u.email ORDER BY total DESC"
    ), p):
        convos.append({"email": r.email, "total": r.total, "closed": r.closed})

    contacts = []
    for r in db.execute(text(
        "SELECT u.email, COUNT(*) as total, "
        "SUM(CASE WHEN c.pipeline_stage='ganado' THEN 1 ELSE 0 END) as ganados "
        "FROM contacts c JOIN users u ON c.assigned_user_id=u.id "
        "WHERE c.tenant_id=:tid AND c.deleted_at IS NULL "
        "GROUP BY u.id, u.email ORDER BY total DESC"
    ), {"tid": tid}):
        contacts.append({"email": r.email, "total": r.total, "ganados": r.ganados})

    return {"conversations_handled": convos, "contacts_assigned": contacts}


def _messaging(db: Session, tid: str, start: datetime, end: datetime) -> dict:
    p = {"tid": tid, "start": start.isoformat(), "end": end.isoformat()}

    total = db.execute(text(
        "SELECT COUNT(*) FROM messages WHERE tenant_id=:tid AND created_at>=:start AND created_at<:end"
    ), p).scalar() or 0

    inbound = db.execute(text(
        "SELECT COUNT(*) FROM messages WHERE tenant_id=:tid AND created_at>=:start AND created_at<:end AND direction='inbound'"
    ), p).scalar() or 0

    ai = db.execute(text(
        "SELECT COUNT(*) FROM messages WHERE tenant_id=:tid AND created_at>=:start AND created_at<:end AND is_ai=true"
    ), p).scalar() or 0

    human_out = db.execute(text(
        "SELECT COUNT(*) FROM messages WHERE tenant_id=:tid AND created_at>=:start AND created_at<:end AND direction='outbound' AND is_ai=false"
    ), p).scalar() or 0

    by_channel: dict[str, int] = {}
    for r in db.execute(text(
        "SELECT ch.type, COUNT(*) as cnt FROM messages m "
        "JOIN conversations cv ON m.conversation_id=cv.id "
        "JOIN channels ch ON cv.channel_id=ch.id "
        "WHERE m.tenant_id=:tid AND m.created_at>=:start AND m.created_at<:end "
        "GROUP BY ch.type"
    ), p):
        by_channel[r.type] = r.cnt

    unattended = db.execute(text(
        "SELECT COUNT(*) FROM conversations WHERE tenant_id=:tid AND needs_attention=true"
    ), {"tid": tid}).scalar() or 0

    wa_out = db.execute(text(
        "SELECT COUNT(*) FROM messages m JOIN conversations cv ON m.conversation_id=cv.id "
        "JOIN channels ch ON cv.channel_id=ch.id "
        "WHERE m.tenant_id=:tid AND m.direction='outbound' AND ch.type='whatsapp' "
        "AND m.created_at>=:start AND m.created_at<:end"
    ), p).scalar() or 0

    return {
        "total_messages": total,
        "inbound": inbound,
        "outbound": total - inbound,
        "ai_messages": ai,
        "human_messages": human_out,
        "by_channel": by_channel,
        "unattended": unattended,
        "whatsapp_cost": round(wa_out * 0.0998, 2),
    }


@router.get("/dashboard")
def get_dashboard(
    start: str | None = Query(None),
    end: str | None = Query(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role not in ("owner", "admin"):
        raise HTTPException(403, "Acceso denegado")
    tid = user.tenant_id
    tz = _tenant_tz(db, tid)
    dt_start, dt_end = _parse_range(start, end, tz)
    sections: dict = {"start": dt_start.isoformat(), "end": dt_end.isoformat(), "timezone": str(tz)}
    for name, fn in [("crm", _crm), ("agents", _agents), ("messaging", _messaging)]:
        try:
            sections[name] = fn(db, tid, dt_start, dt_end, tz) if name == "crm" else fn(db, tid, dt_start, dt_end)
        except Exception as exc:
            sections[name] = {"error": str(exc)}
    return sections
