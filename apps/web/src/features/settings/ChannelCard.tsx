import { useState, type FormEvent } from 'react';
import { ChannelBadge } from '../../components/ChannelBadge';
import { ApiError } from '../../lib/api';
import type { ChannelConfig, ChannelConfigRequest, WebhookInfo } from '../../lib/types';
import { CHANNEL_META } from './channelMeta';
import { CopyField } from './CopyField';

export function ChannelCard({ channel, webhook, onSave }: { channel: ChannelConfig; webhook: WebhookInfo | null; onSave: (id: string, data: ChannelConfigRequest) => Promise<ChannelConfig> }) {
  const meta = CHANNEL_META[channel.type];
  const [accountId, setAccountId] = useState(channel.account_id || '');
  const [wabaId, setWabaId] = useState(channel.waba_id || '');
  const [token, setToken] = useState('');
  const [appSecret, setAppSecret] = useState('');
  const [verifyToken, setVerifyToken] = useState('');
  const [pin, setPin] = useState('');
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ kind: 'ok' | 'bad'; text: string } | null>(null);

  const accountField = channel.type === 'whatsapp' ? 'phone_number_id' : 'page_id';
  const isInstagram = channel.type === 'instagram';
  const secretLabel = isInstagram ? 'Clave secreta de la app de Instagram (obligatoria)' : 'Clave secreta de la app de Meta (App Secret, obligatoria)';
  const secretWhere = isInstagram
    ? 'Meta for Developers → tu app → Instagram → Configuración de la API con inicio de sesión de Instagram → Clave secreta de la app de Instagram (no es la de Configuración → Básica).'
    : 'Meta for Developers → tu app → Configuración → Básica → Clave secreta de la app.';
  const active = channel.configured && channel.status === 'active';
  const expiresAt = channel.token_expires_at ? new Date(channel.token_expires_at) : null;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setMessage(null);
    try {
      const payload: ChannelConfigRequest = { [accountField]: accountId } as ChannelConfigRequest;
      if (token) payload.access_token = token;
      if (appSecret) payload.app_secret = appSecret;
      if (verifyToken) payload.verify_token = verifyToken;
      if (channel.type === 'whatsapp') {
        payload.waba_id = wabaId;
        if (pin) payload.two_step_pin = pin;
      }
      await onSave(channel.id, payload);
      setToken('');
      setAppSecret('');
      setVerifyToken('');
      setPin('');
      setMessage({ kind: 'ok', text: 'Conexión verificada con Meta y guardada. La cuenta quedó suscrita para recibir mensajes.' });
    } catch (err) {
      setMessage({ kind: 'bad', text: err instanceof ApiError ? err.message : 'No se pudo guardar la configuración.' });
    } finally {
      setSaving(false);
    }
  };

  return (
    <form className="card pad" style={{ display: 'flex', flexDirection: 'column', gap: 14 }} onSubmit={submit}>
      <div className="row" style={{ gap: 10 }}>
        <ChannelBadge channel={channel.type} size={32} />
        <div className="sp">
          <div className="t2">{channel.display_name}</div>
          <div className="hint">{channel.type === 'whatsapp' ? 'WhatsApp Business Platform (Cloud API)' : isInstagram ? 'API de Instagram con inicio de sesión de Instagram' : 'Messenger Platform'}</div>
        </div>
        <span className={active ? 'chip ok' : 'chip warn'}>{active ? 'Activo' : 'Pendiente'}</span>
      </div>

      <div className="sep" />

      <div>
        <div className="hint" style={{ fontWeight: 600, marginBottom: 8 }}>
          1. Configura esto en el panel de Meta for Developers
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <CopyField label="URL de verificación / Callback URL del webhook" value={channel.webhook_url} />
          <CopyField label="Verify Token (Token de verificación)" value={channel.verify_token || webhook?.verify_token || ''} />
        </div>
        {!(channel.verify_token || webhook?.verify_token) && (
          <div className="banner warn" style={{ marginTop: 8 }}>
            Este canal no tiene Verify Token. Escribe uno abajo (sección 2) y úsalo también en el webhook de tu app de Meta.
          </div>
        )}
        {!channel.app_secret_configured && (
          <div className="banner bad" style={{ marginTop: 8 }}>
            Falta la <b>{isInstagram ? 'Clave secreta de la app de Instagram' : 'Clave secreta de la app'}</b> (sección 2). Sin ella <b>todos los mensajes que llegan se rechazan</b>, porque no se puede comprobar que vienen de Meta.
          </div>
        )}
        {isInstagram && expiresAt && (
          <p className="hint" style={{ marginTop: 8 }}>
            El token vence el {expiresAt.toLocaleDateString('es', { day: 'numeric', month: 'long', year: 'numeric' })}. El CRM lo renueva solo cuando faltan menos de 15 días.
          </p>
        )}
      </div>

      <div className="sep" />

      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        <div className="hint" style={{ fontWeight: 600 }}>
          2. Ingresa aquí lo que te da Meta
        </div>
        <label className="fld">
          <span className="lbl">{meta.accountLabel}</span>
          <input className="inp" placeholder={meta.accountPlaceholder} value={accountId} onChange={(e) => setAccountId(e.target.value)} required />
        </label>
        {channel.type === 'whatsapp' && meta.wabaLabel && (
          <label className="fld">
            <span className="lbl">{meta.wabaLabel}</span>
            <input className="inp" placeholder={meta.wabaPlaceholder} value={wabaId} onChange={(e) => setWabaId(e.target.value)} required />
            {meta.wabaHint && <p className="hint" style={{ marginTop: 4 }}>{meta.wabaHint}</p>}
          </label>
        )}
        <label className="fld">
          <span className="lbl">{meta.tokenLabel}</span>
          <input
            className="inp"
            type="password"
            placeholder={channel.configured ? 'Escribe un token nuevo para reemplazarlo' : 'Pega el token de Meta'}
            value={token}
            onChange={(e) => setToken(e.target.value)}
            required={!channel.configured}
          />
        </label>
        <p className="hint">{meta.tokenHint}</p>
        {channel.type === 'whatsapp' && (
          <label className="fld">
            <span className="lbl">PIN de verificación en dos pasos (6 dígitos, opcional)</span>
            <input
              className="inp"
              type="password"
              inputMode="numeric"
              autoComplete="off"
              pattern="\d{6}"
              maxLength={6}
              placeholder="Solo la primera vez, con un número real"
              value={pin}
              onChange={(e) => setPin(e.target.value.replace(/\D/g, ''))}
            />
            <p className="hint" style={{ marginTop: 4 }}>Meta exige registrar los números reales. Si ya tienes un PIN de verificación en dos pasos, escribe ese; si no, el que escribas quedará como tu PIN. Si el número ya estaba registrado, no pasa nada. No se guarda.</p>
          </label>
        )}
        <label className="fld">
          <span className="lbl">{secretLabel}</span>
          <input
            className="inp"
            type="password"
            autoComplete="off"
            placeholder={channel.app_secret_own ? 'Configurada para este canal. Escribe otra para reemplazarla' : channel.app_secret_configured ? 'Se usa la clave del servidor (.env). Pega aquí la de tu app si es otra' : 'Pega aquí la clave secreta'}
            value={appSecret}
            onChange={(e) => setAppSecret(e.target.value)}
            required={!channel.app_secret_configured}
          />
          <p className="hint" style={{ marginTop: 4 }}>Está en {secretWhere} Sirve para comprobar que cada mensaje viene de Meta. Por seguridad no se vuelve a mostrar.</p>
        </label>
        <label className="fld">
          <span className="lbl">Verify Token propio (opcional)</span>
          <input className="inp" autoComplete="off" placeholder="Déjalo vacío para usar el token de arriba" value={verifyToken} onChange={(e) => setVerifyToken(e.target.value)} />
          <p className="hint" style={{ marginTop: 4 }}>Una palabra secreta que tú inventas; debe coincidir con la que pongas en el webhook de la app de Meta.</p>
        </label>
      </div>

      {message && <div className={`banner ${message.kind === 'ok' ? 'ok' : 'bad'}`}>{message.text}</div>}

      <div className="row" style={{ gap: 8 }}>
        <button type="submit" className="btn p" disabled={saving}>
          {saving ? 'Verificando con Meta…' : 'Guardar conexión'}
        </button>
        <a className="btn g sm" href={meta.docsUrl} target="_blank" rel="noopener noreferrer">
          {meta.docsLabel}
        </a>
      </div>
    </form>
  );
}
