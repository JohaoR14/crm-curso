import { useEffect, useState, type FormEvent } from 'react';
import { confirm } from '../../components/ConfirmDialog';
import { Sidebar } from '../../components/layout/Sidebar';
import { MobileTopbar } from '../../components/layout/MobileTopbar';
import { ChannelBadge } from '../../components/ChannelBadge';
import { useChannelSettings } from '../../hooks/useChannelSettings';
import { api, ApiError } from '../../lib/api';
import { can, isOwnerOrAdmin } from '../../lib/permissions';
import { navigate, useRoute } from '../../lib/route';
import { ChannelCard } from './ChannelCard';
import { CopyField } from './CopyField';
import { AiTab } from './AiTab';
import { ProfilesTab } from './ProfilesTab';
import { UsersTab } from './UsersTab';
import type { Page } from '../../app/App';
import type { ChannelConfig, Tenant, User } from '../../lib/types';

type SettingsTab = 'channels' | 'users' | 'ai' | 'profiles' | 'usage';

type WhatsAppUsage = { sent_this_month: number; free_limit: number; price_per_message: number; estimated_cost: number; period_start: string; period_end: string };

function UsageTab({ ready }: { ready: boolean }) {
  const [usage, setUsage] = useState<WhatsAppUsage | null>(null);

  useEffect(() => {
    if (!ready) return;
    api.get<WhatsAppUsage>('/api/settings/whatsapp-usage').then(setUsage).catch(() => {});
  }, [ready]);

  if (!usage) return <p className="hint">Cargando...</p>;

  const pct = Math.min((usage.sent_this_month / usage.free_limit) * 100, 100);
  const overLimit = usage.sent_this_month > usage.free_limit;
  const barColor = pct < 70 ? 'var(--ok)' : pct < 90 ? 'var(--wn)' : 'var(--bad)';
  const monthName = new Date(usage.period_start).toLocaleDateString('es', { month: 'long', year: 'numeric' });

  return (
    <div style={{ maxWidth: 520, padding: '16px 0' }}>
      <h3 style={{ margin: '0 0 4px', fontSize: 16, fontWeight: 600 }}>Uso de WhatsApp</h3>
      <p className="hint" style={{ margin: '0 0 16px' }}>{monthName.charAt(0).toUpperCase() + monthName.slice(1)}</p>

      <div style={{ background: 'var(--sf)', border: '1px solid var(--bd)', borderRadius: 12, padding: 20, display: 'flex', flexDirection: 'column', gap: 14 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
          <span style={{ fontSize: 28, fontWeight: 700 }}>{usage.sent_this_month.toLocaleString()}</span>
          <span style={{ fontSize: 14, color: 'var(--mu)' }}>de {usage.free_limit.toLocaleString()} gratis</span>
        </div>

        <div style={{ background: 'var(--sf2)', borderRadius: 6, height: 10, overflow: 'hidden' }}>
          <div style={{ width: `${Math.min(pct, 100)}%`, height: '100%', background: barColor, borderRadius: 6, transition: 'width 0.3s' }} />
        </div>

        <p style={{ fontSize: 13, color: 'var(--mu)', margin: 0 }}>
          {overLimit
            ? `Has superado el límite gratuito por ${(usage.sent_this_month - usage.free_limit).toLocaleString()} mensajes`
            : `Te quedan ${(usage.free_limit - usage.sent_this_month).toLocaleString()} mensajes gratuitos`}
        </p>

        {overLimit && (
          <div style={{ background: 'var(--bads)', border: '1px solid var(--bad)', borderRadius: 8, padding: '12px 14px' }}>
            <p style={{ margin: 0, fontSize: 14, fontWeight: 600, color: 'var(--bad)' }}>
              Costo estimado: $ {usage.estimated_cost.toFixed(2)}
            </p>
            <p style={{ margin: '4px 0 0', fontSize: 12, color: 'var(--bad)' }}>
              {(usage.sent_this_month - usage.free_limit).toLocaleString()} mensajes × $ {usage.price_per_message.toFixed(4)}
            </p>
          </div>
        )}

        <div style={{ borderTop: '1px solid var(--bd)', paddingTop: 12, fontSize: 12, color: 'var(--mu)' }}>
          <p style={{ margin: 0 }}>Después de {usage.free_limit.toLocaleString()} mensajes, cada mensaje de servicio se cobra aprox. <b>$ {usage.price_per_message.toFixed(4)}</b></p>
          <p style={{ margin: '6px 0 0' }}>Los mensajes recibidos de clientes son siempre gratuitos. Cifras referenciales: revisa los precios actuales en Meta.</p>
        </div>
      </div>
    </div>
  );
}

function GoogleOAuthCard() {
  const [clientId, setClientId] = useState('');
  const [clientSecret, setClientSecret] = useState('');
  const [configured, setConfigured] = useState(false);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ kind: 'ok' | 'bad'; text: string } | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [redirectUri, setRedirectUri] = useState('');

  const [gcalStatus, setGcalStatus] = useState<{ connected: boolean; last_synced_at?: string | null }>({ connected: false });
  const [gcalLoading, setGcalLoading] = useState(false);

  useEffect(() => {
    api.get<{ configured?: boolean; client_id?: string | null; client_secret?: string | null; redirect_uri?: string | null }>('/api/settings/google-oauth')
      .then((d) => {
        setClientId(d.client_id ?? '');
        setClientSecret(d.client_secret ?? '');
        setConfigured(Boolean(d.configured));
        setRedirectUri(typeof d.redirect_uri === 'string' ? d.redirect_uri : '');
        setLoaded(true);
      })
      .catch(() => setLoaded(true));
    api.get<{ connected: boolean; last_synced_at?: string | null }>('/api/scheduling/google/status')
      .then(setGcalStatus)
      .catch(() => {});
  }, []);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setMessage(null);
    try {
      const res = await api.put<{ configured?: boolean; redirect_uri?: string | null }>('/api/settings/google-oauth', { client_id: clientId, client_secret: clientSecret });
      setConfigured(Boolean(res?.configured));
      if (typeof res?.redirect_uri === 'string') setRedirectUri(res.redirect_uri);
      setMessage({ kind: 'ok', text: 'Credenciales guardadas.' });
    } catch (err) {
      setMessage({ kind: 'bad', text: err instanceof ApiError ? err.message : 'Error al guardar.' });
    } finally {
      setSaving(false);
    }
  };

  const connectGoogle = async () => {
    setGcalLoading(true);
    try {
      const { url } = await api.get<{ url: string }>('/api/scheduling/google/auth-url');
      window.open(url, '_blank', 'width=500,height=600');
      setTimeout(() => {
        api.get<{ connected: boolean; last_synced_at?: string | null }>('/api/scheduling/google/status')
          .then(setGcalStatus).catch(() => {});
        setGcalLoading(false);
      }, 5000);
    } catch (err: any) {
      setMessage({ kind: 'bad', text: err.message || 'Error al conectar Google' });
      setGcalLoading(false);
    }
  };

  const disconnectGoogle = async () => {
    const ok = await confirm({ title: 'Desconectar Google', message: '¿Desconectar Google Calendar?', confirmLabel: 'Desconectar', danger: true });
    if (!ok) return;
    await api.delete('/api/scheduling/google/disconnect');
    setGcalStatus({ connected: false });
  };

  if (!loaded) return null;

  return (
    <form className="card pad" style={{ display: 'flex', flexDirection: 'column', gap: 14 }} onSubmit={submit}>
      <div className="row" style={{ gap: 10 }}>
        <span style={{ fontSize: 28, lineHeight: 1 }}>📅</span>
        <div className="sp">
          <div className="t2">Google Calendar</div>
          <div className="hint">Sincronización de citas con Google Calendar</div>
        </div>
        <span className={configured ? 'chip ok' : 'chip warn'}>{configured ? 'Activo' : 'Pendiente'}</span>
      </div>

      <div className="sep" />

      {/* Connection status */}
      {configured && (
        <>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            <div className="hint" style={{ fontWeight: 600 }}>Mi cuenta de Google</div>
            {gcalStatus.connected ? (
              <div>
                <p style={{ fontSize: 13, color: 'var(--ok)', marginBottom: 4 }}>
                  ✓ Google Calendar conectado
                  {gcalStatus.last_synced_at && <span style={{ color: 'var(--mu)', marginLeft: 8 }}>Última sync: {new Date(gcalStatus.last_synced_at).toLocaleString('es')}</span>}
                </p>
                <p className="hint" style={{ marginBottom: 8 }}>La sincronización es automática.</p>
                <button type="button" className="btn" style={{ color: 'var(--dg)' }} onClick={disconnectGoogle}>Desconectar</button>
              </div>
            ) : (
              <div>
                <p className="hint" style={{ marginBottom: 8 }}>Conecta tu cuenta de Google para sincronizar citas automáticamente.</p>
                <button type="button" className="btn p" onClick={connectGoogle} disabled={gcalLoading}>
                  {gcalLoading ? 'Conectando…' : 'Conectar Google Calendar'}
                </button>
              </div>
            )}
          </div>
          <div className="sep" />
        </>
      )}

      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        <div className="hint" style={{ fontWeight: 600 }}>
          Credenciales de OAuth 2.0 (Google Cloud Console)
        </div>
        {redirectUri && (
          <div>
            <CopyField label="URI de redireccionamiento autorizado" value={redirectUri} />
            <p className="hint" style={{ marginTop: 4 }}>Pega esta dirección en Google Cloud Console → URI de redireccionamiento autorizados.</p>
          </div>
        )}
        <label className="fld">
          <span className="lbl">Client ID</span>
          <input className="inp" value={clientId} onChange={(e) => setClientId(e.target.value)} placeholder="xxxxxx.apps.googleusercontent.com" />
        </label>
        <label className="fld">
          <span className="lbl">Client Secret</span>
          <input className="inp" type="password" autoComplete="off" value={clientSecret} onChange={(e) => setClientSecret(e.target.value)} placeholder={configured ? 'Configurado. Escribe otro para reemplazarlo' : 'GOCSPX-...'} />
          <p className="hint" style={{ marginTop: 4 }}>Lo encuentras en Google Cloud Console → APIs & Services → Credentials → OAuth 2.0 Client IDs.</p>
        </label>
      </div>

      {message && <div className={`banner ${message.kind === 'ok' ? 'ok' : 'bad'}`}>{message.text}</div>}

      <div className="row" style={{ gap: 8 }}>
        <button type="submit" className="btn p" disabled={saving}>
          {saving ? 'Guardando...' : 'Guardar conexión'}
        </button>
        <a className="btn g sm" href="https://console.cloud.google.com/apis/credentials" target="_blank" rel="noopener noreferrer">
          Google Cloud Console
        </a>
      </div>
    </form>
  );
}

function ChannelPublicCard({ channel }: { channel: ChannelConfig }) {
  const typeLabel = channel.type === 'whatsapp' ? 'WhatsApp' : channel.type === 'instagram' ? 'Instagram' : 'Messenger';
  return (
    <div className="card pad" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <div className="row" style={{ gap: 10 }}>
        <ChannelBadge channel={channel.type} size={32} />
        <div className="sp">
          <div className="t2">{channel.display_name}</div>
          <div className="hint">{typeLabel}</div>
        </div>
        <span className={channel.configured && channel.status === 'active' ? 'chip ok' : 'chip warn'}>{channel.configured && channel.status === 'active' ? 'Conectado' : 'Pendiente'}</span>
      </div>
      {(channel as any).phone_number && (
        <p className="hint" style={{ margin: 0 }}>Número: {(channel as any).phone_number}</p>
      )}
      <p className="hint" style={{ margin: 0, fontSize: 12 }}>Solo un administrador puede cambiar la conexión de este canal.</p>
    </div>
  );
}

export function SettingsPage({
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
  const { channels, webhook, loadError, save } = useChannelSettings(ready);
  const TABS: SettingsTab[] = ['channels', 'users', 'ai', 'profiles', 'usage'];
  const seg = useRoute()[1] as SettingsTab | undefined;
  const tab: SettingsTab = seg && TABS.includes(seg) ? seg : 'channels';
  const setTab = (t: SettingsTab) => navigate(['settings', t]);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const canManageUsers = can(user, 'settings', 'view');
  const canEditChannels = isOwnerOrAdmin(user) || can(user, 'settings', 'edit');

  return (
    <div className="app">
      <Sidebar tenant={tenant} sub="all" onSub={() => {}} page={page} onNavigate={onNavigate} user={user} mobileOpen={mobileNavOpen} onMobileClose={() => setMobileNavOpen(false)} />
      <div className="main">
        <MobileTopbar title="Configuración" onMenu={() => setMobileNavOpen(true)} />
        <div className="content">
          <div className="ph">
            <div>
              <h1 className="t1">Configuración</h1>
              <p className="sub">Canales de mensajería{canManageUsers ? ' y usuarios' : ''} del negocio.</p>
            </div>
          </div>

          {canManageUsers && (
            <div className="tabs" role="tablist" aria-label="Secciones de configuración">
              <button type="button" className="tab" role="tab" aria-selected={tab === 'channels'} onClick={() => setTab('channels')}>
                Canales
              </button>
              <button type="button" className="tab" role="tab" aria-selected={tab === 'ai'} onClick={() => setTab('ai')}>
                Vendedor IA
              </button>
              <button type="button" className="tab" role="tab" aria-selected={tab === 'users'} onClick={() => setTab('users')}>
                Usuarios
              </button>
              <button type="button" className="tab" role="tab" aria-selected={tab === 'profiles'} onClick={() => setTab('profiles')}>
                Perfiles
              </button>
              <button type="button" className="tab" role="tab" aria-selected={tab === 'usage'} onClick={() => setTab('usage')}>
                Uso
              </button>
            </div>
          )}

          <div className="scrollArea">
          {tab === 'usage' && canManageUsers ? (
            <UsageTab ready={ready} />
          ) : tab === 'profiles' && canManageUsers ? (
            <ProfilesTab currentUser={user} />
          ) : tab === 'users' && canManageUsers ? (
            <UsersTab currentUser={user} />
          ) : tab === 'ai' && canManageUsers ? (
            <AiTab />
          ) : loadError ? (
            <div className="banner bad">{loadError}</div>
          ) : (
            <>
              {canEditChannels && (
                <div className="banner inf">
                  Para conectar un canal: copia la <b>URL del webhook</b> y el <b>Verify Token</b> de cada tarjeta con el botón <b>Copiar</b> y pégalos en tu app de Meta for Developers.
                  Después pega aquí el ID y el token que te da Meta, y presiona <b>Guardar conexión</b>.
                </div>
              )}

              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(380px, 1fr))', gap: 16 }}>
                {channels.map((channel) => (
                  canEditChannels
                    ? <ChannelCard key={channel.id} channel={channel} webhook={webhook} onSave={save} />
                    : <ChannelPublicCard key={channel.id} channel={channel} />
                ))}
              </div>

              <h2 style={{ fontSize: 16, fontWeight: 600, margin: '28px 0 12px' }}>Integraciones</h2>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(380px, 1fr))', gap: 16 }}>
                <GoogleOAuthCard />
              </div>
            </>
          )}
          </div>
        </div>
      </div>
    </div>
  );
}
