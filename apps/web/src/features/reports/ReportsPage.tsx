import { useEffect, useState } from 'react';
import type { Page } from '../../app/App';
import { DatePicker } from '../../components/DatePicker';
import { Sidebar } from '../../components/layout/Sidebar';
import { MobileTopbar } from '../../components/layout/MobileTopbar';
import { api } from '../../lib/api';
import { STAGE_CLS } from '../../lib/pipelineStages';
import { navigate, useRoute } from '../../lib/route';
import type { DashboardData, Tenant, User } from '../../lib/types';

type Tab = 'dashboard' | 'crm' | 'equipo';

/** Zona horaria del negocio (la configura el propietario; por defecto Lima). */
let businessTimeZone = 'America/Lima';

/** "Hoy" en la zona horaria del negocio, no en UTC (en Lima, a las 8 p. m.
 * UTC ya es mañana). Formato YYYY-MM-DD. */
function todayStr() {
  try {
    return new Intl.DateTimeFormat('en-CA', { timeZone: businessTimeZone, year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
  } catch {
    return new Date().toISOString().slice(0, 10);
  }
}

const TAB_LABELS: { value: Tab; label: string }[] = [
  { value: 'dashboard', label: 'Dashboard' },
  { value: 'crm', label: 'CRM' },
  { value: 'equipo', label: 'Equipo' },
];

function KPI({ label, value, sub }: { label: string; value: string | number; sub?: string }) {
  return (
    <div className="card pad" style={{ flex: 1, minWidth: 140, textAlign: 'center' }}>
      <div style={{ fontSize: 28, fontWeight: 700, lineHeight: 1.1 }}>{value}</div>
      <div className="hint" style={{ marginTop: 4 }}>{label}</div>
      {sub && <div className="hint" style={{ fontSize: 11, marginTop: 2 }}>{sub}</div>}
    </div>
  );
}

function BarChart({ data, labelKey, valueKey, color = 'var(--pr)' }: { data: { [k: string]: any }[]; labelKey: string; valueKey: string; color?: string }) {
  const max = Math.max(...data.map((d) => d[valueKey] as number), 1);
  return (
    <div style={{ display: 'flex', gap: 2, alignItems: 'end', height: 120 }}>
      {data.map((d, i) => (
        <div key={i} style={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 4 }}>
          <div style={{ fontSize: 10, color: 'var(--tx2)' }}>{d[valueKey]}</div>
          <div style={{ width: '100%', maxWidth: 32, background: color, borderRadius: 4, height: `${(d[valueKey] as number / max) * 80}px`, minHeight: 2 }} />
          <div style={{ fontSize: 10, color: 'var(--tx2)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', maxWidth: 50 }}>{d[labelKey]}</div>
        </div>
      ))}
    </div>
  );
}

function HBar({ items, color = 'var(--pr)' }: { items: { label: string; value: number }[]; color?: string }) {
  const max = Math.max(...items.map((i) => i.value), 1);
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      {items.map((item) => (
        <div key={item.label} style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <span style={{ width: 90, fontSize: 12, textAlign: 'right', flexShrink: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{item.label}</span>
          <div style={{ flex: 1, height: 18, background: 'var(--sf)', borderRadius: 4, overflow: 'hidden' }}>
            <div style={{ width: `${(item.value / max) * 100}%`, height: '100%', background: color, borderRadius: 4, minWidth: 2 }} />
          </div>
          <span style={{ width: 40, fontSize: 12, textAlign: 'right' }}>{item.value}</span>
        </div>
      ))}
    </div>
  );
}

function MiniTable({ headers, rows }: { headers: string[]; rows: (string | number)[][] }) {
  return (
    <div className="tw">
      <table className="tbl">
        <thead>
          <tr>{headers.map((h) => <th key={h}>{h}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i}>{row.map((cell, j) => <td key={j} className={typeof cell === 'number' ? 'num' : ''}>{typeof cell === 'number' ? cell.toLocaleString() : cell}</td>)}</tr>
          ))}
          {rows.length === 0 && (
            <tr><td colSpan={headers.length} className="hint">Sin datos</td></tr>
          )}
        </tbody>
      </table>
    </div>
  );
}

function DashboardTab({ d }: { d: DashboardData }) {
  const msg = d.messaging;
  const crm = d.crm;
  const daily = crm.new_contacts_daily ?? [];
  return (
    <>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: 12, marginBottom: 20 }}>
        <KPI label="Mensajes recibidos" value={msg.inbound} />
        <KPI label="Mensajes enviados" value={msg.outbound} />
        <KPI label="Contactos nuevos" value={crm.new_contacts} />
        <KPI label="No atendidos" value={msg.unattended} />
      </div>
      {daily.length > 0 && (
        <div className="card pad" style={{ marginBottom: 16 }}>
          <b style={{ fontSize: 13 }}>Contactos nuevos por día</b>
          <div style={{ marginTop: 8 }}>
            <BarChart data={daily.slice(-14)} labelKey="date" valueKey="count" />
          </div>
        </div>
      )}
      <div className="reportCols" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
        <div className="card pad">
          <b style={{ fontSize: 13 }}>Respuestas de la IA vs. del equipo</b>
          <div style={{ marginTop: 8 }}>
            <HBar items={[{ label: 'IA', value: msg.ai_messages }, { label: 'Equipo', value: msg.human_messages }]} />
          </div>
        </div>
        <div className="card pad">
          <b style={{ fontSize: 13 }}>Mensajes por canal</b>
          <div style={{ marginTop: 8 }}>
            <HBar items={Object.entries(msg.by_channel ?? {}).map(([k, v]) => ({ label: k, value: v }))} color="var(--ok)" />
          </div>
        </div>
      </div>
    </>
  );
}

const STAGE_COLORS: Record<string, string> = {
  nuevo: 'var(--tx2)',
  contactado: 'var(--pr)',
  cotizando: 'var(--wn)',
  negociando: 'var(--wn)',
  ganado: 'var(--ok)',
  perdido: 'var(--bad)',
};

function CrmTab({ crm }: { crm: DashboardData['crm'] }) {
  const funnelEntries = Object.entries(crm.funnel ?? {}).sort((a, b) => {
    const order = ['nuevo', 'contactado', 'cotizando', 'negociando', 'ganado', 'perdido'];
    return order.indexOf(a[0]) - order.indexOf(b[0]);
  });
  const funnelMax = Math.max(...funnelEntries.map(([, v]) => v), 1);

  return (
    <>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: 12, marginBottom: 20 }}>
        <KPI label="Tasa de conversión" value={`${crm.conversion_rate}%`} />
        <KPI label="Contactos nuevos" value={crm.new_contacts} />
      </div>

      <div className="card pad" style={{ marginBottom: 16 }}>
        <b style={{ fontSize: 13 }}>Embudo de ventas</b>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginTop: 12 }}>
          {funnelEntries.map(([stage, count]) => (
            <div key={stage} style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span style={{ width: 80, fontSize: 12, textAlign: 'right', textTransform: 'capitalize' }}>{stage}</span>
              <div style={{ flex: 1, height: 24, background: 'var(--sf)', borderRadius: 6, overflow: 'hidden' }}>
                <div style={{ width: `${(count / funnelMax) * 100}%`, height: '100%', background: STAGE_COLORS[stage] || 'var(--pr)', borderRadius: 6, minWidth: 2, display: 'flex', alignItems: 'center', paddingLeft: 8 }}>
                  <span style={{ fontSize: 11, fontWeight: 600, color: '#fff' }}>{count}</span>
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="reportCols" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12, marginBottom: 16 }}>
        <div className="card pad">
          <b style={{ fontSize: 13 }}>Contactos por ciudad</b>
          <MiniTable headers={['Ciudad', 'Contactos']} rows={(crm.by_city ?? []).map((c) => [c.city, c.count])} />
        </div>
        <div className="card pad">
          <b style={{ fontSize: 13 }}>Contactos por canal</b>
          <div style={{ marginTop: 8 }}>
            <HBar items={(crm.by_channel ?? []).map((c) => ({ label: c.channel, value: c.count }))} color="var(--ok)" />
          </div>
        </div>
      </div>
    </>
  );
}

function EquipoTab({ agents, msg }: { agents: DashboardData['agents']; msg: DashboardData['messaging'] }) {
  return (
    <>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: 12, marginBottom: 20 }}>
        <KPI label="Mensajes totales" value={msg.total_messages} />
        <KPI label="Entrantes" value={msg.inbound} />
        <KPI label="Salientes" value={msg.outbound} />
        <KPI label="No atendidos" value={msg.unattended} />
      </div>

      <div className="reportCols" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12, marginBottom: 16 }}>
        <div className="card pad">
          <b style={{ fontSize: 13 }}>Mensajes IA vs Humano</b>
          <div style={{ marginTop: 8 }}>
            <HBar items={[{ label: 'IA', value: msg.ai_messages }, { label: 'Humano', value: msg.human_messages }]} />
          </div>
        </div>
        <div className="card pad">
          <b style={{ fontSize: 13 }}>Mensajes por canal</b>
          <div style={{ marginTop: 8 }}>
            <HBar items={Object.entries(msg.by_channel ?? {}).map(([k, v]) => ({ label: k, value: v }))} color="var(--ok)" />
          </div>
        </div>
      </div>


      {(agents.conversations_handled ?? []).length > 0 && (
        <div className="card pad" style={{ marginBottom: 16 }}>
          <b style={{ fontSize: 13 }}>Conversaciones por agente</b>
          <MiniTable
            headers={['Agente', 'Total', 'Cerradas', '% Cierre']}
            rows={agents.conversations_handled.map((a) => [
              a.email.split('@')[0],
              a.total,
              a.closed,
              a.total > 0 ? `${Math.round((a.closed / a.total) * 100)}%` : '0%',
            ])}
          />
        </div>
      )}

      {(agents.contacts_assigned ?? []).length > 0 && (
        <div className="card pad">
          <b style={{ fontSize: 13 }}>Contactos por agente</b>
          <MiniTable
            headers={['Agente', 'Asignados', 'Ganados']}
            rows={agents.contacts_assigned.map((a) => [a.email.split('@')[0], a.total, a.ganados])}
          />
        </div>
      )}
    </>
  );
}

export function ReportsPage({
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
  const TABS: Tab[] = ['dashboard', 'crm', 'equipo'];
  const seg = useRoute()[1] as Tab | undefined;
  const tab: Tab = seg && TABS.includes(seg) ? seg : 'dashboard';
  const setTab = (t: Tab) => navigate(['reports', t]);
  businessTimeZone = (tenant as { timezone?: string } | null)?.timezone || 'America/Lima';
  const [startDate, setStartDate] = useState(todayStr);
  const [endDate, setEndDate] = useState(todayStr);
  const [data, setData] = useState<DashboardData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  useEffect(() => {
    if (!ready) return;
    setLoading(true);
    setError('');
    api.get<DashboardData>(`/api/reports/dashboard?start=${startDate}&end=${endDate}`)
      .then(setData)
      .catch((e) => setError(e.message || 'Error cargando reportes'))
      .finally(() => setLoading(false));
  }, [ready, startDate, endDate]);

  return (
    <div className="app">
      <Sidebar tenant={tenant} sub="all" onSub={() => {}} page={page} onNavigate={onNavigate} user={user} mobileOpen={mobileNavOpen} onMobileClose={() => setMobileNavOpen(false)} />
      <div className="main">
        <MobileTopbar title="Reportes" onMenu={() => setMobileNavOpen(true)} />
        <div className="content">
          <div className="ph">
            <div>
              <h1 className="t1">Reportes</h1>
              <p className="sub">Conversaciones, contactos y tiempos de tu equipo</p>
            </div>
            <div className="row" style={{ gap: 8, alignItems: 'center' }}>
              <button type="button" className="btn sm" onClick={() => { const t = todayStr(); setStartDate(t); setEndDate(t); }}>
                Hoy
              </button>
              <DatePicker label="Desde" value={startDate} onChange={setStartDate} />
              <DatePicker label="Hasta" value={endDate} onChange={setEndDate} />
            </div>
          </div>

          <div className="tabs" role="tablist" aria-label="Secciones de reportes">
            {TAB_LABELS.map((t) => (
              <button key={t.value} type="button" className="tab" role="tab" aria-selected={tab === t.value} onClick={() => setTab(t.value)}>
                {t.label}
              </button>
            ))}
          </div>

          {error && <div className="banner bad">{error}</div>}

          <div className="scrollArea" style={{ padding: '16px 0' }}>
            {loading && <div className="hint" style={{ textAlign: 'center', padding: 40 }}>Cargando…</div>}
            {!loading && data && (
              <>
                {tab === 'dashboard' && <DashboardTab d={data} />}
                {tab === 'crm' && <CrmTab crm={data.crm} />}
                {tab === 'equipo' && <EquipoTab agents={data.agents} msg={data.messaging} />}
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
