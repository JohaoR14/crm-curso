import { useEffect, useRef, useState, useMemo } from 'react';
import type { Page } from '../../app/App';
import { confirm } from '../../components/ConfirmDialog';
import { Sidebar } from '../../components/layout/Sidebar';
import { MobileTopbar } from '../../components/layout/MobileTopbar';
import { api } from '../../lib/api';
import type { Appointment, AppointmentType, Tenant, TimeBlock, User } from '../../lib/types';
import {
  DEFAULT_BUSINESS_TZ, dayKeyInTz, formatTimeInTz, isoToLocalInput, localInputToISO, minutesInTz, todayInTz, ymd,
} from './tz';

type SchedulingTab = 'calendar' | 'config';

const TYPE_LABELS: Record<string, string> = { call: 'Llamada', visit: 'Visita', meeting: 'Reunión' };
const STATUS_COLORS: Record<string, string> = {
  scheduled: 'var(--pr)',
  confirmed: '#2ecc71',
  completed: '#95a5a6',
  cancelled: '#e74c3c',
  no_show: '#e67e22',
};
const HOURS = Array.from({ length: 24 }, (_, i) => i); // 0-23

type TimezoneOption = { value: string; label: string };

/** Los días de la semana son "días de calendario": se comparan por sus componentes locales. */
const fmtDate = ymd;

function getWeekDates(base: Date): Date[] {
  const day = base.getDay();
  const monday = new Date(base);
  monday.setDate(base.getDate() - ((day + 6) % 7));
  return Array.from({ length: 7 }, (_, i) => {
    const d = new Date(monday);
    d.setDate(monday.getDate() + i);
    return d;
  });
}

const DAY_NAMES = ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom'];

export function SchedulingPage({
  ready,
  tenant,
  user,
  page,
  onNavigate,
}: {
  ready: boolean;
  tenant: Tenant | null;
  user: User;
  page: Page;
  onNavigate: (page: Page) => void;
}) {
  const [tab, setTab] = useState<SchedulingTab>('calendar');
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  // Zona horaria del negocio: todas las horas de la agenda se muestran y se guardan en esta zona.
  const [businessTz, setBusinessTz] = useState(DEFAULT_BUSINESS_TZ);
  const [tzOptions, setTzOptions] = useState<TimezoneOption[]>([]);
  const [tzDraft, setTzDraft] = useState(DEFAULT_BUSINESS_TZ);
  const [weekBase, setWeekBase] = useState(() => todayInTz(DEFAULT_BUSINESS_TZ));
  const [appointments, setAppointments] = useState<Appointment[]>([]);
  const [blocks, setBlocks] = useState<TimeBlock[]>([]);
  const [loading, setLoading] = useState(false);
  const [agents, setAgents] = useState<{ id: string; email: string }[]>([]);
  const [selectedAgent, setSelectedAgent] = useState<string>('');
  const [contacts, setContacts] = useState<{ id: string; name: string; phone?: string }[]>([]);

  // Modal state
  const [showApptModal, setShowApptModal] = useState(false);
  const [showBlockModal, setShowBlockModal] = useState(false);
  const [editAppt, setEditAppt] = useState<Appointment | null>(null);
  const [prefillStart, setPrefillStart] = useState<string>('');

  // Appointment form
  const [apptTitle, setApptTitle] = useState('');
  const [apptType, setApptType] = useState<AppointmentType>('call');
  const [apptStart, setApptStart] = useState('');
  const [apptEnd, setApptEnd] = useState('');
  const [apptContact, setApptContact] = useState('');
  const [apptNotes, setApptNotes] = useState('');
  const [apptLocation, setApptLocation] = useState('');
  const [apptAgent, setApptAgent] = useState('');

  // Block form
  const [blockStart, setBlockStart] = useState('');
  const [blockEnd, setBlockEnd] = useState('');
  const [blockReason, setBlockReason] = useState('personal');
  const [blockTitle, setBlockTitle] = useState('');

  // Schedule config
  const [scheduleData, setScheduleData] = useState<Record<string, { open: string; close: string }>>({});
  const [hasCustom, setHasCustom] = useState(false);
  const [configAgent, setConfigAgent] = useState('');

  const [banner, setBanner] = useState<{ kind: 'ok' | 'bad'; text: string } | null>(null);
  const calGridRef = useRef<HTMLDivElement>(null);

  const weekDates = useMemo(() => getWeekDates(weekBase), [weekBase]);
  const isAdmin = user.role === 'owner' || user.role === 'admin';

  const fmt = (iso: string) => formatTimeInTz(iso, businessTz);

  useEffect(() => {
    if (!ready) return;
    api.get<{ timezone: string; timezones: TimezoneOption[] }>('/api/scheduling/business-settings')
      .then((r) => {
        setBusinessTz(r.timezone);
        setTzDraft(r.timezone);
        setTzOptions(r.timezones);
        setWeekBase(todayInTz(r.timezone));
      })
      .catch(() => {});
    api.get<{ id: string; email: string }[]>('/api/users').then(setAgents).catch(() => {});
    api.get<{ items: { id: string; name: string; phone_e164?: string; phone?: string }[] }>('/api/crm/contacts?limit=200').then((r) => setContacts((r.items || []).map(c => ({ id: c.id, name: c.name, phone: c.phone_e164 || c.phone })))).catch(() => {});
  }, [ready]);

  useEffect(() => {
    if (!ready) return;
    const from = fmtDate(weekDates[0]);
    const to = fmtDate(weekDates[6]);
    setLoading(true);
    const agentParam = selectedAgent ? `&user_id=${selectedAgent}` : '';
    Promise.all([
      api.get<Appointment[]>(`/api/scheduling/appointments?date_from=${from}&date_to=${to}${agentParam}`),
      api.get<TimeBlock[]>(`/api/scheduling/time-blocks?date_from=${from}&date_to=${to}${agentParam}`),
    ])
      .then(([a, b]) => { setAppointments(a); setBlocks(b); })
      .catch(() => setBanner({ kind: 'bad', text: 'Error cargando agenda' }))
      .finally(() => setLoading(false));
  }, [ready, weekDates, selectedAgent]);

  const reload = () => {
    const from = fmtDate(weekDates[0]);
    const to = fmtDate(weekDates[6]);
    const agentParam = selectedAgent ? `&user_id=${selectedAgent}` : '';
    Promise.all([
      api.get<Appointment[]>(`/api/scheduling/appointments?date_from=${from}&date_to=${to}${agentParam}`),
      api.get<TimeBlock[]>(`/api/scheduling/time-blocks?date_from=${from}&date_to=${to}${agentParam}`),
    ]).then(([a, b]) => { setAppointments(a); setBlocks(b); });
  };

  const openNewAppt = (startIso?: string) => {
    setEditAppt(null);
    setApptTitle('');
    setApptType('call');
    setApptStart(startIso || '');
    setApptEnd('');
    setApptContact('');
    setApptNotes('');
    setApptLocation('');
    setApptAgent(selectedAgent || user.id);
    setShowApptModal(true);
  };

  const openEditAppt = (a: Appointment) => {
    setEditAppt(a);
    setApptTitle(a.title);
    setApptType(a.appointment_type);
    setApptStart(isoToLocalInput(a.start_at, businessTz));
    setApptEnd(isoToLocalInput(a.end_at, businessTz));
    setApptContact(a.contact_id || '');
    setApptNotes(a.notes || '');
    setApptLocation(a.location || '');
    setApptAgent(a.user_id);
    setShowApptModal(true);
  };

  const saveAppt = async () => {
    setBanner(null);
    if (apptStart && apptEnd && apptEnd <= apptStart) {
      setBanner({ kind: 'bad', text: 'La hora de fin debe ser posterior a la hora de inicio' });
      return;
    }
    try {
      if (editAppt) {
        await api.patch(`/api/scheduling/appointments/${editAppt.id}`, {
          title: apptTitle, start_at: localInputToISO(apptStart, businessTz), end_at: localInputToISO(apptEnd, businessTz), notes: apptNotes || null, location: apptLocation || null, user_id: apptAgent,
        });
      } else {
        await api.post('/api/scheduling/appointments', {
          user_id: apptAgent || user.id,
          title: apptTitle,
          appointment_type: apptType,
          start_at: localInputToISO(apptStart, businessTz),
          end_at: localInputToISO(apptEnd, businessTz),
          contact_id: apptContact || null,
          notes: apptNotes || null,
          location: apptLocation || null,
        });
      }
      setShowApptModal(false);
      reload();
    } catch (err: any) {
      setBanner({ kind: 'bad', text: err.message || 'Error al guardar la cita' });
    }
  };

  const cancelAppt = async (id: string) => {
    const ok = await confirm({ title: 'Cancelar cita', message: '¿Cancelar esta cita?', confirmLabel: 'Cancelar cita', danger: true });
    if (!ok) return;
    await api.delete(`/api/scheduling/appointments/${id}`);
    reload();
  };

  const openNewBlock = () => {
    setBlockStart('');
    setBlockEnd('');
    setBlockReason('personal');
    setBlockTitle('');
    setShowBlockModal(true);
  };

  const saveBlock = async () => {
    setBanner(null);
    try {
      await api.post('/api/scheduling/time-blocks', {
        user_id: selectedAgent || user.id,
        start_at: localInputToISO(blockStart, businessTz),
        end_at: localInputToISO(blockEnd, businessTz),
        reason: blockReason,
        title: blockTitle || null,
      });
      setShowBlockModal(false);
      reload();
    } catch (err: any) {
      setBanner({ kind: 'bad', text: err.message || 'Error al crear el bloque' });
    }
  };

  const deleteBlock = async (b: TimeBlock) => {
    const ok = await confirm({
      title: 'Eliminar bloqueo',
      message: `¿Eliminar el bloqueo "${b.title || b.reason}" (${fmt(b.start_at)} - ${fmt(b.end_at)})? Ese horario volverá a quedar libre para agendar.`,
      confirmLabel: 'Eliminar bloqueo',
      danger: true,
    });
    if (!ok) return;
    try {
      await api.delete(`/api/scheduling/time-blocks/${b.id}`);
      reload();
    } catch (err: any) {
      setBanner({ kind: 'bad', text: err.message || 'No se pudo eliminar el bloqueo' });
    }
  };

  const saveTimezone = async () => {
    try {
      const r = await api.put<{ timezone: string }>('/api/scheduling/business-settings', { timezone: tzDraft });
      setBusinessTz(r.timezone);
      setTzDraft(r.timezone);
      setBanner({ kind: 'ok', text: 'Zona horaria guardada. La agenda, la IA y las automatizaciones usarán esta hora.' });
      reload();
    } catch (err: any) {
      setBanner({ kind: 'bad', text: err.message || 'No se pudo guardar la zona horaria' });
    }
  };

  // Schedule config
  const loadScheduleConfig = (uid: string) => {
    api.get<{ schedule: Record<string, { open: string; close: string }>; timezone: string; has_custom_schedule: boolean }>(`/api/scheduling/user-schedule/${uid}`)
      .then((r) => { setScheduleData(r.schedule); setHasCustom(r.has_custom_schedule); })
      .catch(() => {});
  };

  useEffect(() => {
    if (tab === 'config' && ready) {
      const uid = configAgent || user.id;
      loadScheduleConfig(uid);
    }
  }, [tab, configAgent, ready]);

  const saveSchedule = async () => {
    const uid = configAgent || user.id;
    try {
      await api.put(`/api/scheduling/user-schedule/${uid}`, {
        schedule_json: JSON.stringify({ timezone: businessTz, schedule: scheduleData }),
      });
      setBanner({ kind: 'ok', text: 'Horario guardado' });
      setHasCustom(true);
    } catch (err: any) {
      setBanner({ kind: 'bad', text: err.message || 'Error al guardar' });
    }
  };

  const resetSchedule = async () => {
    const uid = configAgent || user.id;
    await api.delete(`/api/scheduling/user-schedule/${uid}`);
    loadScheduleConfig(uid);
    setBanner({ kind: 'ok', text: 'Horario restablecido al de la empresa' });
  };

  // Auto-scroll a las 7am al montar
  useEffect(() => {
    if (tab === 'calendar' && calGridRef.current) {
      calGridRef.current.scrollTop = 7 * 48;
    }
  }, [tab]);

  // Sync automática al cargar si Google Calendar está conectado
  useEffect(() => {
    if (!ready) return;
    api.get<{ connected: boolean }>('/api/scheduling/google/status')
      .then((s) => { if (s.connected) api.post('/api/scheduling/google/sync', {}).catch(() => {}); })
      .catch(() => {});
  }, [ready]);

  // Calendar helpers
  /** Minuto de inicio y fin (hora del negocio) dentro del día; null si no empieza ese día. */
  const spanInDay = (startIso: string, endIso: string, dayDate: Date): [number, number] | null => {
    if (dayKeyInTz(startIso, businessTz) !== fmtDate(dayDate)) return null;
    const startMin = minutesInTz(startIso, businessTz);
    const endMin = dayKeyInTz(endIso, businessTz) === fmtDate(dayDate) ? minutesInTz(endIso, businessTz) : 24 * 60;
    return [startMin, endMin];
  };

  const getApptStyle = (a: Appointment, dayDate: Date): React.CSSProperties | null => {
    const span = spanInDay(a.start_at, a.end_at, dayDate);
    if (!span) return null;
    const [startMin, endMin] = span;
    const topOffset = ((startMin - HOURS[0] * 60) / 60) * 48;
    const height = ((endMin - startMin) / 60) * 48;
    if (height <= 0) return null;
    return { position: 'absolute', top: topOffset, height: Math.max(height, 18), left: 2, right: 2, background: STATUS_COLORS[a.status] || 'var(--pr)', borderRadius: 4, padding: '2px 4px', fontSize: 10, color: '#fff', overflow: 'hidden', cursor: 'pointer', zIndex: 2 };
  };

  const getBlockStyle = (b: TimeBlock, dayDate: Date): React.CSSProperties | null => {
    const span = spanInDay(b.start_at, b.end_at, dayDate);
    if (!span) return null;
    const [startMin, endMin] = span;
    const topOffset = ((startMin - HOURS[0] * 60) / 60) * 48;
    const height = ((endMin - startMin) / 60) * 48;
    if (height <= 0) return null;
    return { position: 'absolute', top: topOffset, height: Math.max(height, 18), left: 2, right: 2, background: 'var(--sf2)', borderRadius: 4, padding: '2px 4px', fontSize: 10, color: 'var(--mu)', overflow: 'hidden', cursor: 'pointer', zIndex: 1, border: '1px dashed var(--bd)', opacity: 0.8 };
  };

  const prevWeek = () => { const d = new Date(weekBase); d.setDate(d.getDate() - 7); setWeekBase(d); };
  const nextWeek = () => { const d = new Date(weekBase); d.setDate(d.getDate() + 7); setWeekBase(d); };
  const goToday = () => setWeekBase(todayInTz(businessTz));
  const tzLabel = tzOptions.find((z) => z.value === businessTz)?.label || businessTz;

  return (
    <div className="app">
      <Sidebar tenant={tenant} sub="all" onSub={() => {}} page={page} onNavigate={onNavigate} user={user} mobileOpen={mobileNavOpen} onMobileClose={() => setMobileNavOpen(false)} />
      <div className="main">
        <MobileTopbar title="Agenda" onMenu={() => setMobileNavOpen(true)} />
        <div className="content">
          <div className="ph">
            <div>
              <h1 className="t1">Agenda</h1>
              <p className="sub">Gestiona citas, bloqueos y horarios.</p>
            </div>
          </div>

          <div className="tabs" role="tablist">
            <button type="button" className="tab" role="tab" aria-selected={tab === 'calendar'} onClick={() => setTab('calendar')}>Calendario</button>
            <button type="button" className="tab" role="tab" aria-selected={tab === 'config'} onClick={() => setTab('config')}>Configuración</button>
          </div>

          {banner && <div className={`banner ${banner.kind}`} style={{ marginTop: 12 }}>{banner.text}</div>}

          {tab === 'calendar' && (
            <div className="scrollArea">
              <div className="row" style={{ gap: 8, flexWrap: 'wrap', margin: '12px 0' }}>
                <button type="button" className="btn p" onClick={() => openNewAppt()}>+ Nueva cita</button>
                <button type="button" className="btn" onClick={openNewBlock}>+ Bloquear horario</button>
              </div>
              <div className="row" style={{ gap: 8, margin: '12px 0', alignItems: 'center', flexWrap: 'wrap' }}>
                <button type="button" className="btn sm" onClick={prevWeek}>← Anterior</button>
                <button type="button" className="btn sm" onClick={goToday}>Hoy</button>
                <button type="button" className="btn sm" onClick={nextWeek}>Siguiente →</button>
                <span style={{ fontSize: 13, fontWeight: 600 }}>
                  {weekDates[0].toLocaleDateString('es', { day: 'numeric', month: 'short' })} — {weekDates[6].toLocaleDateString('es', { day: 'numeric', month: 'short', year: 'numeric' })}
                </span>
                <span className="hint" style={{ fontSize: 12 }}>Horas en {tzLabel}</span>
                {isAdmin && (
                  <select className="inp" style={{ width: 200, height: 34 }} value={selectedAgent} onChange={(e) => setSelectedAgent(e.target.value)}>
                    <option value="">Todos los agentes</option>
                    {agents.map((a) => <option key={a.id} value={a.id}>{a.email}</option>)}
                  </select>
                )}
              </div>

              {/* Weekly calendar grid */}
              <div style={{ border: '1px solid var(--bd)', borderRadius: 8, overflow: 'hidden', display: 'flex', flexDirection: 'column', flex: 1, minHeight: 0 }}>
                {/* Sticky header */}
                <div style={{ display: 'grid', gridTemplateColumns: '50px repeat(7, 1fr)', fontSize: 12, flexShrink: 0 }}>
                  <div style={{ background: 'var(--sf)', borderBottom: '1px solid var(--bd)', padding: '6px 4px', textAlign: 'center', fontWeight: 600 }} />
                  {weekDates.map((d, i) => (
                    <div key={i} style={{ background: 'var(--sf)', borderBottom: '1px solid var(--bd)', borderLeft: '1px solid var(--bd)', padding: '6px 4px', textAlign: 'center', fontWeight: 600, fontSize: 12 }}>
                      {DAY_NAMES[i]} {d.getDate()}
                    </div>
                  ))}
                </div>
                {/* Scrollable body */}
                <div ref={calGridRef} style={{ flex: 1, overflowY: 'scroll', display: 'grid', gridTemplateColumns: '50px repeat(7, 1fr)' }}>
                  {/* Time column */}
                  <div style={{ display: 'flex', flexDirection: 'column' }}>
                    {HOURS.map((h) => (
                      <div key={h} style={{ height: 48, padding: '2px 4px', textAlign: 'right', color: 'var(--mu)', fontSize: 10, borderBottom: '1px solid var(--bd)' }}>
                        {String(h).padStart(2, '0')}:00
                      </div>
                    ))}
                  </div>
                  {/* Day columns */}
                  {weekDates.map((dayDate, di) => (
                    <div key={di} style={{ position: 'relative', borderLeft: '1px solid var(--bd)' }}>
                      {HOURS.map((h) => (
                        <div
                          key={h}
                          style={{ height: 48, borderBottom: '1px solid var(--bd)', cursor: 'pointer' }}
                          onClick={() => {
                            const iso = `${fmtDate(dayDate)}T${String(h).padStart(2, '0')}:00`;
                            openNewAppt(iso);
                          }}
                        />
                      ))}
                      {appointments.filter((a) => a.status !== 'cancelled').map((a) => {
                        const style = getApptStyle(a, dayDate);
                        if (!style) return null;
                        return (
                          <div key={a.id} style={{...style, overflow: 'hidden', display: 'flex', flexDirection: 'column', gap: 1, lineHeight: 1.3}} onClick={() => openEditAppt(a)} title={`${a.title}${a.contact_name ? ` — ${a.contact_name}` : ''}\n${fmt(a.start_at)} - ${fmt(a.end_at)}${a.notes ? `\n${a.notes}` : ''}`}>
                            <div><strong>{fmt(a.start_at)}</strong> {a.title}</div>
                            {a.contact_name && <div style={{fontSize: 10, opacity: .85}}>{a.contact_name}</div>}
                          </div>
                        );
                      })}
                      {blocks.map((b) => {
                        const style = getBlockStyle(b, dayDate);
                        if (!style) return null;
                        return (
                          <div key={b.id} style={style} onClick={() => deleteBlock(b)} title={`Bloqueado: ${b.title || b.reason}\n${fmt(b.start_at)} - ${fmt(b.end_at)}\nClic para eliminar`}>
                            {b.title || b.reason}
                          </div>
                        );
                      })}
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}

          {tab === 'config' && (
            <div className="scrollArea">
              <div style={{ maxWidth: 520 }}>
                <div style={{ border: '1px solid var(--bd)', borderRadius: 8, padding: 12, marginBottom: 20 }}>
                  <label className="fld">
                    <span className="lbl">Zona horaria del negocio</span>
                    <select className="inp" value={tzDraft} onChange={(e) => setTzDraft(e.target.value)} disabled={!isAdmin}>
                      {!tzOptions.some((z) => z.value === tzDraft) && <option value={tzDraft}>{tzDraft}</option>}
                      {tzOptions.map((z) => <option key={z.value} value={z.value}>{z.label}</option>)}
                    </select>
                  </label>
                  <p className="hint" style={{ margin: '8px 0' }}>
                    La usan la agenda, los horarios de atención, la IA al agendar, las automatizaciones y Google Calendar.
                    {!isAdmin && ' Solo el dueño o un administrador puede cambiarla.'}
                  </p>
                  {isAdmin && (
                    <button type="button" className="btn p" onClick={saveTimezone} disabled={tzDraft === businessTz}>Guardar zona horaria</button>
                  )}
                </div>
                {isAdmin && (
                  <label className="fld" style={{ marginBottom: 16 }}>
                    <span className="lbl">Configurar horario de:</span>
                    <select className="inp" value={configAgent} onChange={(e) => setConfigAgent(e.target.value)}>
                      <option value="">Mi horario</option>
                      {agents.map((a) => <option key={a.id} value={a.id}>{a.email}</option>)}
                    </select>
                  </label>
                )}
                <p className="hint" style={{ marginBottom: 12 }}>{hasCustom ? 'Horario personalizado activo.' : 'Usando horario de la empresa (por defecto).'}</p>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  {['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'].map((day) => {
                    const dayLabel: Record<string, string> = { monday: 'Lunes', tuesday: 'Martes', wednesday: 'Miércoles', thursday: 'Jueves', friday: 'Viernes', saturday: 'Sábado', sunday: 'Domingo' };
                    const cfg = scheduleData[day];
                    const enabled = !!cfg;
                    return (
                      <div key={day} className="row" style={{ gap: 8, alignItems: 'center' }}>
                        <label style={{ width: 90, fontSize: 13, fontWeight: 500 }}>
                          <input
                            type="checkbox"
                            checked={enabled}
                            onChange={(e) => {
                              const next = { ...scheduleData };
                              if (e.target.checked) next[day] = { open: '09:00', close: '18:00' };
                              else delete next[day];
                              setScheduleData(next);
                            }}
                            style={{ marginRight: 6 }}
                          />
                          {dayLabel[day]}
                        </label>
                        {enabled && (
                          <>
                            <input type="time" className="inp" style={{ width: 100, height: 32 }} value={cfg.open} onChange={(e) => setScheduleData({ ...scheduleData, [day]: { ...cfg, open: e.target.value } })} />
                            <span style={{ fontSize: 12 }}>a</span>
                            <input type="time" className="inp" style={{ width: 100, height: 32 }} value={cfg.close} onChange={(e) => setScheduleData({ ...scheduleData, [day]: { ...cfg, close: e.target.value } })} />
                          </>
                        )}
                      </div>
                    );
                  })}
                </div>
                <div className="row" style={{ gap: 8, marginTop: 16 }}>
                  <button type="button" className="btn p" onClick={saveSchedule}>Guardar horario</button>
                  {hasCustom && <button type="button" className="btn" onClick={resetSchedule}>Usar horario de la empresa</button>}
                </div>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Appointment modal */}
      {showApptModal && (
        <>
          <div className="scrim" onClick={() => setShowApptModal(false)} />
          <div className="modal" style={{ width: 420, padding: 20, display: 'flex', flexDirection: 'column', gap: 12 }}>
            <h2 style={{ fontSize: 16, fontWeight: 600, margin: 0 }}>{editAppt ? 'Editar cita' : 'Nueva cita'}</h2>
            <label className="fld"><span className="lbl">Título</span><input className="inp" value={apptTitle} onChange={(e) => setApptTitle(e.target.value)} placeholder="Ej: Llamada con cliente" /></label>
            {!editAppt && (
              <label className="fld"><span className="lbl">Tipo</span>
                <select className="inp" value={apptType} onChange={(e) => setApptType(e.target.value as AppointmentType)}>
                  <option value="call">Llamada</option>
                  <option value="visit">Visita</option>
                  <option value="meeting">Reunión</option>
                </select>
              </label>
            )}
            {isAdmin && (
              <label className="fld"><span className="lbl">Agente</span>
                <select className="inp" value={apptAgent} onChange={(e) => setApptAgent(e.target.value)}>
                  {agents.map((a) => <option key={a.id} value={a.id}>{a.email}</option>)}
                </select>
              </label>
            )}
            <label className="fld"><span className="lbl">Contacto (opcional)</span>
              <select className="inp" value={apptContact} onChange={(e) => setApptContact(e.target.value)}>
                <option value="">Sin contacto</option>
                {contacts.map((c) => <option key={c.id} value={c.id}>{c.name}{c.phone ? ` — ${c.phone}` : ''}</option>)}
              </select>
            </label>
            {(() => {
              const sel = contacts.find(c => c.id === apptContact);
              const cName = editAppt?.contact_name || sel?.name;
              const cPhone = editAppt?.contact_phone || sel?.phone;
              return cPhone ? (
                <div style={{ background: 'var(--sf2)', borderRadius: 8, padding: '10px 12px', display: 'flex', alignItems: 'center', gap: 10 }}>
                  <div style={{ flex: 1 }}>
                    {cName && <div style={{ fontSize: 14, fontWeight: 600 }}>{cName}</div>}
                    <a href={`tel:${cPhone}`} style={{ fontSize: 13, color: 'var(--p)', textDecoration: 'none' }}>{cPhone}</a>
                  </div>
                  <a href={`https://wa.me/${cPhone.replace(/[^0-9]/g, '')}`} target="_blank" rel="noreferrer" style={{ fontSize: 12, color: '#25d366', fontWeight: 600, textDecoration: 'none' }}>WhatsApp</a>
                </div>
              ) : null;
            })()}
            <div className="row" style={{ gap: 8 }}>
              <label className="fld" style={{ flex: 1 }}><span className="lbl">Inicio</span><input type="datetime-local" className="inp" value={apptStart} onChange={(e) => setApptStart(e.target.value)} /></label>
              <label className="fld" style={{ flex: 1 }}><span className="lbl">Fin</span><input type="datetime-local" className="inp" value={apptEnd} onChange={(e) => setApptEnd(e.target.value)} /></label>
            </div>
            <label className="fld"><span className="lbl">Ubicación (opcional)</span><input className="inp" value={apptLocation} onChange={(e) => setApptLocation(e.target.value)} /></label>
            <label className="fld"><span className="lbl">Notas (opcional)</span><textarea className="inp" rows={Math.max(2, Math.min(8, (apptNotes.match(/\n/g) || []).length + 1))} value={apptNotes} onChange={(e) => setApptNotes(e.target.value)} /></label>
            <div className="row" style={{ gap: 8, justifyContent: 'flex-end' }}>
              {editAppt && <button type="button" className="btn" style={{ color: 'var(--dg)' }} onClick={() => { cancelAppt(editAppt.id); setShowApptModal(false); }}>Cancelar cita</button>}
              <button type="button" className="btn" onClick={() => setShowApptModal(false)}>Cerrar</button>
              <button type="button" className="btn p" onClick={saveAppt} disabled={!apptTitle || !apptStart || !apptEnd}>Guardar</button>
            </div>
          </div>
        </>
      )}

      {/* Block modal */}
      {showBlockModal && (
        <>
          <div className="scrim" onClick={() => setShowBlockModal(false)} />
          <div className="modal" style={{ width: 380, padding: 20, display: 'flex', flexDirection: 'column', gap: 12 }}>
            <h2 style={{ fontSize: 16, fontWeight: 600, margin: 0 }}>Bloquear horario</h2>
            <label className="fld"><span className="lbl">Razón</span>
              <select className="inp" value={blockReason} onChange={(e) => setBlockReason(e.target.value)}>
                <option value="visit">Visita presencial</option>
                <option value="personal">Personal</option>
              </select>
            </label>
            <label className="fld"><span className="lbl">Título (opcional)</span><input className="inp" value={blockTitle} onChange={(e) => setBlockTitle(e.target.value)} placeholder="Ej: Reunión con proveedor" /></label>
            <div className="row" style={{ gap: 8 }}>
              <label className="fld" style={{ flex: 1 }}><span className="lbl">Inicio</span><input type="datetime-local" className="inp" value={blockStart} onChange={(e) => setBlockStart(e.target.value)} /></label>
              <label className="fld" style={{ flex: 1 }}><span className="lbl">Fin</span><input type="datetime-local" className="inp" value={blockEnd} onChange={(e) => setBlockEnd(e.target.value)} /></label>
            </div>
            <div className="row" style={{ gap: 8, justifyContent: 'flex-end' }}>
              <button type="button" className="btn" onClick={() => setShowBlockModal(false)}>Cerrar</button>
              <button type="button" className="btn p" onClick={saveBlock} disabled={!blockStart || !blockEnd}>Bloquear</button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
