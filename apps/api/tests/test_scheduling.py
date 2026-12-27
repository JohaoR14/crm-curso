"""Agenda: fecha actual para la IA, validación de citas, nodo "Agendar cita",
zona horaria del negocio y horario por defecto."""
import json
import os
import re
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

import sqlalchemy as sa

from app.auth import hash_password
from app.models import Appointment, Channel, Contact, Conversation, Tenant, User, UserSchedule
from app.services.ai_responder import _scheduling_enabled, build_system_prompt
from app.services.ai_scheduling import execute_tool
from app.services.flow_engine.node_handlers import ScheduleAppointmentHandler
from app.services.scheduling import get_available_slots, get_available_slots_multi_day, spread_slots
from app.services.timezones import MESES_ES, as_utc, format_fecha_es

ENGLISH_WORDS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday",
                 "January", "December", " AM", " PM")


def _setup(db, tz_name="America/Lima"):
    tenant = Tenant(name="Negocio", timezone=tz_name)
    db.add(tenant)
    db.flush()
    owner = User(tenant_id=tenant.id, email=f"owner-{tenant.id}@t.com", password_hash=hash_password("x"), role="owner")
    db.add(owner)
    channel = Channel(tenant_id=tenant.id, type="whatsapp", display_name="WA")
    db.add(channel)
    db.flush()
    contact = Contact(tenant_id=tenant.id, name="Ana", external_id="51999", pipeline_stage="nuevo")
    db.add(contact)
    db.flush()
    conv = Conversation(tenant_id=tenant.id, contact_id=contact.id, channel_id=channel.id, assigned_user_id=owner.id)
    db.add(conv)
    db.commit()
    return tenant, owner, contact, conv


def _next_weekday(tz_name: str, weekday: int, min_days: int = 2) -> date:
    """Próxima fecha (en la zona dada) que cae en `weekday` (0=lunes), al menos `min_days` adelante."""
    d = datetime.now(ZoneInfo(tz_name)).date() + timedelta(days=min_days)
    while d.weekday() != weekday:
        d += timedelta(days=1)
    return d


def _local(d: date, hour: int, minute: int, tz_name: str) -> datetime:
    return datetime(d.year, d.month, d.day, hour, minute, tzinfo=ZoneInfo(tz_name))


# --- 1. La IA recibe la fecha de hoy y los horarios con fecha completa ---

def test_system_prompt_includes_today_in_business_timezone(db_session):
    tenant, _owner, contact, conv = _setup(db_session, "Europe/Madrid")
    prompt = build_system_prompt(db_session, tenant.id, conv, contact)
    today = datetime.now(ZoneInfo("Europe/Madrid"))
    assert "FECHA Y HORA ACTUAL" in prompt
    assert format_fecha_es(today.date(), with_time=False) in prompt
    assert str(today.year) in prompt
    assert "Europe/Madrid" in prompt


def test_check_availability_returns_full_spanish_dates_with_year_and_iso(db_session):
    tenant, _owner, contact, conv = _setup(db_session)
    out = execute_tool("check_availability", {"num_days": 5}, db_session, tenant.id, contact, conv)
    assert "Horarios libres" in out
    assert any(m in out for m in MESES_ES)
    assert re.search(r"\d+ de [a-z]+ de 20\d\d", out)
    assert "-05:00" in out  # ISO con la zona de Lima
    for word in ENGLISH_WORDS:
        assert word not in out


def test_check_availability_spreads_slots_across_the_day(db_session):
    tenant, owner, contact, conv = _setup(db_session)
    monday = _next_weekday("America/Lima", 0)
    out = execute_tool("check_availability", {"num_days": 1, "date_from": monday.isoformat()},
                       db_session, tenant.id, contact, conv)
    times = [line.split("→")[0].strip(" -") for line in out.splitlines() if "→" in line]
    assert len(times) == 6
    assert times[0] == "09:00"
    assert times[-1] == "17:30"  # el último horario de 30 min antes de las 18:00


def test_spread_slots_picks_first_and_last():
    slots = [{"start": i} for i in range(18)]
    picked = spread_slots(slots, 4)
    assert picked[0]["start"] == 0 and picked[-1]["start"] == 17 and len(picked) == 4


# --- 2. create_appointment valida horario, días y fechas pasadas ---

def test_ai_create_rejects_past_date(db_session):
    tenant, _owner, contact, conv = _setup(db_session)
    past = (datetime.now(ZoneInfo("America/Lima")) - timedelta(days=3)).replace(hour=10, minute=0, second=0, microsecond=0)
    out = execute_tool("create_appointment", {"datetime_iso": past.isoformat()}, db_session, tenant.id, contact, conv)
    assert out.startswith("No se agendó")
    assert "ya pasó" in out
    assert db_session.query(Appointment).count() == 0


def test_ai_create_rejects_outside_business_hours(db_session):
    tenant, _owner, contact, conv = _setup(db_session)
    monday = _next_weekday("America/Lima", 0)
    late = _local(monday, 20, 0, "America/Lima")
    out = execute_tool("create_appointment", {"datetime_iso": late.isoformat()}, db_session, tenant.id, contact, conv)
    assert "fuera del horario de atención" in out
    # termina después del cierre (17:45 + 30 min > 18:00)
    edge = _local(monday, 17, 45, "America/Lima")
    out = execute_tool("create_appointment", {"datetime_iso": edge.isoformat()}, db_session, tenant.id, contact, conv)
    assert "fuera del horario de atención" in out
    assert db_session.query(Appointment).count() == 0


def test_ai_create_rejects_non_working_day(db_session):
    tenant, _owner, contact, conv = _setup(db_session)
    sunday = _next_weekday("America/Lima", 6)
    out = execute_tool("create_appointment", {"datetime_iso": _local(sunday, 10, 0, "America/Lima").isoformat()},
                       db_session, tenant.id, contact, conv)
    assert "no es un día de atención" in out
    assert "domingo" in out


def test_ai_create_valid_slot_uses_type_and_duration(db_session):
    tenant, owner, contact, conv = _setup(db_session)
    tuesday = _next_weekday("America/Lima", 1)
    start = _local(tuesday, 15, 0, "America/Lima")
    out = execute_tool("create_appointment", {"datetime_iso": start.isoformat(), "appointment_type": "meeting"},
                       db_session, tenant.id, contact, conv)
    assert "Cita creada" in out, out
    assert str(tuesday.year) in out
    appt = db_session.query(Appointment).one()
    assert appt.appointment_type == "meeting"
    assert appt.title.startswith("Reunión")
    assert as_utc(appt.start_at) == start.astimezone(timezone.utc)
    assert (as_utc(appt.end_at) - as_utc(appt.start_at)) == timedelta(minutes=60)


def test_ai_offers_sunday_when_configured(db_session):
    tenant, owner, contact, conv = _setup(db_session)
    schedule = {"sunday": {"open": "10:00", "close": "13:00"}}
    db_session.add(UserSchedule(tenant_id=tenant.id, user_id=owner.id, schedule_json=json.dumps({"schedule": schedule})))
    db_session.commit()
    out = execute_tool("check_availability", {"num_days": 1}, db_session, tenant.id, contact, conv)
    assert "Domingo" in out


# --- 3. Nodo "Agendar cita" de automatizaciones ---

def test_schedule_node_sends_list_with_local_times(db_session):
    tenant, owner, contact, conv = _setup(db_session, "America/Bogota")
    adapter = MagicMock()
    adapter.send_interactive_list.return_value = "wamid.1"
    execution = SimpleNamespace(tenant_id=tenant.id, conversation_id=conv.id, contact_id=contact.id)
    handler = ScheduleAppointmentHandler()
    with patch("app.services.conversations.adapter_for", return_value=adapter), \
         patch("app.services.conversations.get_recipient_id", return_value="51999"):
        result = handler.execute(db_session, {"duration_minutes": 30, "days_ahead": 7}, execution, {})

    assert result.get("wait") is True, result
    assert result["state_updates"]["schedule_timezone"] == "America/Bogota"
    sections = adapter.send_interactive_list.call_args[0][3]
    rows = [r for s in sections for r in s["rows"]]
    assert 0 < len(rows) <= 10
    assert all(len(s["title"]) <= 24 for s in sections)
    assert all(len(r["id"]) <= 200 for r in rows)
    # Las horas de la lista están en hora local (horario por defecto 9-18), no en UTC
    for r in rows:
        hh = int(r["title"][:2])
        assert 9 <= hh < 18, r["title"]

    # El cliente elige un horario: la confirmación usa la hora local
    msg = SimpleNamespace(content=rows[0]["id"], metadata_json=None)
    reply = handler.on_message({}, msg, result["state_updates"])
    upd = reply["state_updates"]
    assert upd["_create_appointment"] is True
    assert upd["appointment_time"] == rows[0]["title"][:5]

    # Respuesta real de WhatsApp: el texto es el título de la fila y el id va en la metadata
    import json as _json
    real = SimpleNamespace(content=rows[0]["title"], metadata_json=_json.dumps(
        {"interactive_reply": {"id": rows[0]["id"], "title": rows[0]["title"]}}))
    upd2 = handler.on_message({}, real, result["state_updates"])["state_updates"]
    assert upd2["_create_appointment"] is True
    assert upd2["appointment_time"] == rows[0]["title"][:5]


def test_multi_day_slots_is_dict_of_days(db_session):
    tenant, owner, _contact, _conv = _setup(db_session)
    res = get_available_slots_multi_day(db_session, tenant.id, owner.id, date.today(), 7, 30)
    assert isinstance(res, dict)
    for day_key, slots in res.items():
        date.fromisoformat(day_key)
        assert all(isinstance(s["start"], datetime) for s in slots)


# --- 5. Zona horaria del negocio ---

def test_slots_follow_business_timezone(db_session):
    tenant, owner, _c, _v = _setup(db_session, "Europe/Madrid")
    monday = _next_weekday("Europe/Madrid", 0)
    slots = get_available_slots(db_session, tenant.id, owner.id, monday, 30)
    first = slots[0]["start"].astimezone(ZoneInfo("Europe/Madrid"))
    assert (first.hour, first.minute) == (9, 0)
    # 09:00 en Madrid no son las 09:00 UTC
    assert slots[0]["start"].astimezone(timezone.utc).hour in (7, 8)


def test_business_settings_endpoint(two_tenants):
    client, a, b = two_tenants
    h = {"Authorization": f"Bearer {a['token']}"}
    r = client.get("/api/scheduling/business-settings", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["timezone"] == "America/Lima"
    assert any(z["value"] == "Europe/Madrid" for z in r.json()["timezones"])

    r = client.put("/api/scheduling/business-settings", json={"timezone": "America/Mexico_City"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["timezone"] == "America/Mexico_City"

    r = client.put("/api/scheduling/business-settings", json={"timezone": "Marte/Olympus"}, headers=h)
    assert r.status_code == 422

    # El otro negocio no cambia
    hb = {"Authorization": f"Bearer {b['token']}"}
    assert client.get("/api/scheduling/business-settings", headers=hb).json()["timezone"] == "America/Lima"


def test_google_event_uses_business_timezone(db_session):
    from app.models import GoogleCalendarConnection
    from app.services import google_calendar

    tenant, owner, contact, _conv = _setup(db_session, "America/Santiago")
    db_session.add(GoogleCalendarConnection(tenant_id=tenant.id, user_id=owner.id, credentials_encrypted="x"))
    start = datetime(2027, 1, 5, 15, 0, tzinfo=timezone.utc)
    appt = Appointment(tenant_id=tenant.id, user_id=owner.id, contact_id=contact.id, title="Llamada",
                       appointment_type="call", start_at=start, end_at=start + timedelta(minutes=30))
    db_session.add(appt)
    db_session.commit()
    with patch.object(google_calendar, "_get_access_token", return_value="tok"), \
         patch.object(google_calendar, "_gcal_request", return_value={"id": "ev1"}) as req:
        google_calendar.sync_appointment_to_google(db_session, appt)
    body = req.call_args.kwargs["json"]
    assert body["start"]["timeZone"] == "America/Santiago"
    assert body["start"]["dateTime"] == "2027-01-05T12:00:00-03:00"


def test_migration_0002_upgrade_and_downgrade(tmp_path):
    api_dir = Path(__file__).resolve().parents[1]
    db_file = tmp_path / "mig.db"
    url = f"sqlite:///{db_file.as_posix()}"
    env = {**os.environ, "DATABASE_URL": url}

    def alembic(*args):
        res = subprocess.run([sys.executable, "-m", "alembic", *args], cwd=api_dir, env=env,
                             capture_output=True, text=True)
        assert res.returncode == 0, res.stderr

    def tenant_columns():
        eng = sa.create_engine(url)
        try:
            return {c["name"] for c in sa.inspect(eng).get_columns("tenants")}
        finally:
            eng.dispose()

    alembic("upgrade", "0002")
    assert "timezone" in tenant_columns()
    alembic("downgrade", "0001")
    assert "timezone" not in tenant_columns()


# --- 7. Sin horario guardado se usa el horario por defecto ---

def test_ai_scheduling_enabled_without_user_schedule(db_session):
    tenant, owner, contact, conv = _setup(db_session)
    assert db_session.query(UserSchedule).count() == 0
    assert _scheduling_enabled(db_session, tenant.id) is True
    out = execute_tool("check_availability", {"num_days": 3}, db_session, tenant.id, contact, conv)
    assert "Horarios libres" in out
    assert "Domingo" not in out  # el horario por defecto no atiende domingos
