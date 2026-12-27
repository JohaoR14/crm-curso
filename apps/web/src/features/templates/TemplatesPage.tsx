import { useCallback, useEffect, useState } from 'react';
import type { Page } from '../../app/App';
import { Sidebar } from '../../components/layout/Sidebar';
import { MobileTopbar } from '../../components/layout/MobileTopbar';
import { api, ApiError } from '../../lib/api';
import { can } from '../../lib/permissions';
import type { ChannelPublic, MessageTemplate, Tenant, User } from '../../lib/types';

const STATUS_LABEL: Record<string, { text: string; cls: string }> = {
  APPROVED: { text: 'Aprobada', cls: 'ok' },
  PENDING: { text: 'En revisión', cls: 'warn' },
  REJECTED: { text: 'Rechazada', cls: 'bad' },
  PAUSED: { text: 'Pausada', cls: 'warn' },
  DISABLED: { text: 'Desactivada', cls: 'bad' },
};

const CATEGORY_LABEL: Record<string, string> = {
  MARKETING: 'Marketing',
  UTILITY: 'Utilidad',
  AUTHENTICATION: 'Autenticación',
};

/** Plantillas de WhatsApp: lista y sincronización desde Meta. Las plantillas
 * se crean y se aprueban en el Administrador de WhatsApp de Meta; aquí se
 * traen para poder enviarlas desde el chat (fuera de la ventana de 24 h) o
 * desde una automatización. */
export function TemplatesPage({ ready, tenant, user, page, onNavigate }: {
  ready: boolean;
  tenant: Tenant | null;
  user: User;
  page: Page;
  onNavigate: (page: Page) => void;
}) {
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [templates, setTemplates] = useState<MessageTemplate[]>([]);
  const [channels, setChannels] = useState<ChannelPublic[]>([]);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ kind: 'ok' | 'bad'; text: string } | null>(null);
  const canSync = can(user, 'settings', 'edit');

  const load = useCallback(() => {
    if (!ready) return;
    setLoading(true);
    Promise.all([
      api.get<MessageTemplate[]>('/api/templates'),
      api.get<ChannelPublic[]>('/api/settings/channels').catch(() => [] as ChannelPublic[]),
    ]).then(([tpls, chs]) => {
      setTemplates(tpls);
      setChannels(chs.filter((c) => c.type === 'whatsapp'));
    }).catch((err) => {
      setNotice({ kind: 'bad', text: err instanceof ApiError ? err.message : 'No se pudieron cargar las plantillas' });
    }).finally(() => setLoading(false));
  }, [ready]);

  useEffect(load, [load]);

  const sync = async (channelId: string) => {
    setSyncing(channelId);
    setNotice(null);
    try {
      const res = await api.post<{ synced: number }>(`/api/templates/sync/${channelId}`);
      setNotice({ kind: 'ok', text: `Listo: ${res.synced} plantilla${res.synced === 1 ? '' : 's'} sincronizada${res.synced === 1 ? '' : 's'} desde Meta.` });
      load();
    } catch (err) {
      setNotice({ kind: 'bad', text: err instanceof ApiError ? err.message : 'No se pudo sincronizar con Meta' });
    } finally {
      setSyncing(null);
    }
  };

  const channelName = (id: string) => channels.find((c) => c.id === id)?.display_name ?? 'WhatsApp';

  return (
    <div className="app">
      <Sidebar tenant={tenant} sub="all" onSub={() => {}} page={page} onNavigate={onNavigate} user={user} mobileOpen={mobileNavOpen} onMobileClose={() => setMobileNavOpen(false)} />
      <div className="main">
        <MobileTopbar title="Plantillas" onMenu={() => setMobileNavOpen(true)} />
        <div className="content">
          <div className="ph">
            <div>
              <h1 className="t1">Plantillas de WhatsApp</h1>
              <p className="sub">Mensajes aprobados por Meta. Son lo único que se puede enviar cuando pasaron más de 24 h desde el último mensaje del cliente.</p>
            </div>
            {canSync && (
              <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                {channels.map((c) => (
                  <button key={c.id} type="button" className="btn p" disabled={syncing !== null} onClick={() => sync(c.id)}>
                    {syncing === c.id ? 'Sincronizando…' : channels.length > 1 ? `Sincronizar ${c.display_name}` : 'Sincronizar desde Meta'}
                  </button>
                ))}
              </div>
            )}
          </div>

          {notice && <div className={`banner ${notice.kind}`} style={{ marginBottom: 12 }}>{notice.text}</div>}
          {!loading && channels.length === 0 && (
            <div className="banner inf" style={{ marginBottom: 12 }}>Primero conecta un canal de WhatsApp en Configuración → Canales.</div>
          )}
          {!canSync && <p className="hint" style={{ marginBottom: 12 }}>Para sincronizar necesitas permiso de edición en Configuración.</p>}

          {loading ? (
            <p className="sub">Cargando…</p>
          ) : templates.length === 0 ? (
            <div className="card pad">
              <p className="sub" style={{ margin: 0 }}>
                Aún no hay plantillas. Créalas en el Administrador de WhatsApp de Meta, espera a que las aprueben y pulsa «Sincronizar desde Meta».
              </p>
            </div>
          ) : (
            <div style={{ display: 'grid', gap: 10, gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))' }}>
              {templates.map((t) => {
                const st = STATUS_LABEL[t.status.toUpperCase()] ?? { text: t.status, cls: '' };
                return (
                  <div key={t.id} className="card pad" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                    <div className="row" style={{ gap: 8, alignItems: 'center' }}>
                      <b style={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis' }}>{t.name}</b>
                      <span className={`chip ${st.cls}`}>{st.text}</span>
                    </div>
                    <div className="hint">
                      {CATEGORY_LABEL[t.category.toUpperCase()] ?? t.category} · {t.language}
                      {channels.length > 1 ? ` · ${channelName(t.channel_id)}` : ''}
                    </div>
                    <div style={{ fontSize: 13, whiteSpace: 'pre-wrap', background: 'var(--sf2)', borderRadius: 8, padding: 8 }}>
                      {t.body_text || '(sin texto)'}
                    </div>
                    {t.fields.length > 0 && (
                      <div className="hint">Variables: {t.fields.map((f) => f.label).join(' · ')}</div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
