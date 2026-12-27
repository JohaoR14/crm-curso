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
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ kind: 'ok' | 'bad'; text: string } | null>(null);

  const accountField = channel.type === 'whatsapp' ? 'phone_number_id' : 'page_id';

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
      }
      await onSave(channel.id, payload);
      setToken('');
      setAppSecret('');
      setVerifyToken('');
      setMessage({ kind: 'ok', text: 'Conexión guardada correctamente.' });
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
          <div className="hint">{channel.type === 'whatsapp' ? 'WhatsApp Business Platform (Cloud API)' : channel.type === 'instagram' ? 'Instagram Messaging' : 'Messenger Platform'}</div>
        </div>
        <span className={channel.configured ? 'chip ok' : 'chip warn'}>{channel.configured ? 'Activo' : 'Pendiente'}</span>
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
          <div className="banner warn" style={{ marginTop: 8 }}>
            Falta la <b>Clave secreta de la app</b> de Meta (sección 2): sin ella los mensajes que llegan se rechazan porque no se puede comprobar que vienen de Meta.
          </div>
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
        <label className="fld">
          <span className="lbl">Clave secreta de la app de Meta (App Secret, opcional)</span>
          <input
            className="inp"
            type="password"
            autoComplete="off"
            placeholder={channel.app_secret_own ? 'Configurada para este canal. Escribe otra para reemplazarla' : channel.app_secret_configured ? 'Se usa la clave del servidor. Pega aquí la de tu app si quieres usar otra' : 'Meta for Developers → tu app → Configuración → Básica'}
            value={appSecret}
            onChange={(e) => setAppSecret(e.target.value)}
          />
          <p className="hint" style={{ marginTop: 4 }}>Valida la firma de los mensajes entrantes. Pégala desde Meta for Developers → tu app → Configuración → Básica → Clave secreta. Por seguridad no se vuelve a mostrar.</p>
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
          Guardar conexión
        </button>
        <a className="btn g sm" href={meta.docsUrl} target="_blank" rel="noopener noreferrer">
          {meta.docsLabel}
        </a>
      </div>
    </form>
  );
}
