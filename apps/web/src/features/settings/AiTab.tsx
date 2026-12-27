import { useEffect, useState } from 'react';
import { api, ApiError } from '../../lib/api';
import { PasswordInput } from '../../components/PasswordInput';

type AiSettings = {
  system_prompt: string | null;
  escalation_message: string | null;
  max_messages_before_escalation: number;
  temperature: number;
};

type KeyStatus = { configured: boolean; last4: string | null; source: string | null };

/** El backend nunca devuelve la clave, solo si existe (y quizá sus últimos 4
 * caracteres). Aceptamos varias formas para no depender del nombre exacto:
 *   deepseek_api_key: { configured, last4, source }   ← forma preferida
 *   has_deepseek_key / deepseek_key_last4
 *   has_api_key / api_key_last4                       ← solo para DeepSeek */
function readKeyStatus(raw: unknown, name: 'deepseek' | 'deepgram'): KeyStatus {
  const r = (raw ?? {}) as Record<string, unknown>;
  const obj = (r[`${name}_api_key`] ?? r[`${name}_key`] ?? r[`${name}_api_key_status`] ?? r[`${name}_key_status`]) as Record<string, unknown> | undefined;
  if (obj && typeof obj === 'object') {
    return {
      configured: Boolean(obj.configured ?? obj.has_key),
      last4: typeof obj.last4 === 'string' ? obj.last4 : null,
      source: typeof obj.source === 'string' ? obj.source : null,
    };
  }
  const flag = r[`has_${name}_key`] ?? r[`has_${name}_api_key`] ?? (name === 'deepseek' ? r.has_api_key : undefined);
  const last4 = r[`${name}_key_last4`] ?? r[`${name}_api_key_last4`] ?? (name === 'deepseek' ? r.api_key_last4 : undefined);
  return { configured: Boolean(flag), last4: typeof last4 === 'string' ? last4 : null, source: null };
}

function keyPlaceholder(status: KeyStatus, empty: string): string {
  if (!status.configured) return empty;
  const tail = status.last4 ? ` (termina en ${status.last4})` : '';
  return `Guardada${tail}. Pega otra para reemplazarla`;
}

const EMPTY: AiSettings = {
  system_prompt: null,
  escalation_message: null,
  max_messages_before_escalation: 10,
  temperature: 0.7,
};

export function AiTab() {
  const [settings, setSettings] = useState<AiSettings>(EMPTY);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [saved, setSaved] = useState(false);
  const [deepseekKey, setDeepseekKey] = useState('');
  const [deepgramKey, setDeepgramKey] = useState('');
  const [deepseekStatus, setDeepseekStatus] = useState<KeyStatus>({ configured: false, last4: null, source: null });
  const [deepgramStatus, setDeepgramStatus] = useState<KeyStatus>({ configured: false, last4: null, source: null });

  const applyResponse = (data: AiSettings) => {
    setSettings({ ...EMPTY, ...data });
    setDeepseekStatus(readKeyStatus(data, 'deepseek'));
    setDeepgramStatus(readKeyStatus(data, 'deepgram'));
  };

  useEffect(() => {
    api
      .get<AiSettings>('/api/settings/ai')
      .then(applyResponse)
      .catch(() => setError('No se pudo cargar la configuración de IA.'))
      .finally(() => setLoading(false));
  }, []);

  const set = <K extends keyof AiSettings>(key: K, value: AiSettings[K]) => {
    setSettings((s) => ({ ...s, [key]: value }));
    setSaved(false);
  };

  const save = async () => {
    setSaving(true);
    setError('');
    try {
      const payload: Record<string, unknown> = {
        system_prompt: settings.system_prompt,
        escalation_message: settings.escalation_message,
        max_messages_before_escalation: settings.max_messages_before_escalation,
      };
      // Las claves solo se envían si el usuario escribió algo nuevo.
      if (deepseekKey.trim()) payload.deepseek_api_key = deepseekKey.trim();
      if (deepgramKey.trim()) payload.deepgram_api_key = deepgramKey.trim();
      const result = await api.put<AiSettings>('/api/settings/ai', payload);
      applyResponse(result);
      setDeepseekKey('');
      setDeepgramKey('');
      setSaved(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'No se pudo guardar');
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <div className="skel" style={{ height: 20, width: 200 }} />;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16, maxWidth: 720 }}>
      <div className="banner inf">
        El Vendedor IA usa DeepSeek para responder automáticamente los mensajes de tus clientes. Puedes personalizar cómo
        se comporta editando el prompt del sistema. El interruptor "Vendedor IA activo" de cada conversación permite
        encender o apagar la IA en ese chat.
      </div>

      {error && <div className="banner bad">{error}</div>}
      {saved && <div className="banner ok">Configuración guardada correctamente.</div>}

      <div className="card pad" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <div className="row" style={{ gap: 8 }}>
          <b className="sp">Claves de IA</b>
          <span className={deepseekStatus.configured ? 'chip ok' : 'chip warn'}>{deepseekStatus.configured ? 'DeepSeek conectado' : 'Falta la clave de DeepSeek'}</span>
        </div>
        <p className="hint" style={{ margin: 0 }}>
          Se guardan cifradas y nunca se vuelven a mostrar. Si ya hay una guardada, deja el campo vacío para mantenerla.
        </p>
        <label className="fld">
          <span className="lbl">API key de DeepSeek</span>
          <PasswordInput
            className="inp"
            autoComplete="off"
            value={deepseekKey}
            onChange={(e) => { setDeepseekKey(e.target.value); setSaved(false); }}
            placeholder={keyPlaceholder(deepseekStatus, 'sk-...')}
          />
          <span className="hint">
            Créala en{' '}
            <a href="https://platform.deepseek.com/api_keys" target="_blank" rel="noopener noreferrer">platform.deepseek.com → API keys</a> y recarga saldo en Top up
            {deepseekStatus.source === 'env' ? '. Ahora se está usando la clave del servidor (.env).' : '.'}
          </span>
        </label>
        <label className="fld">
          <span className="lbl">API key de Deepgram (opcional, para transcribir audios)</span>
          <PasswordInput
            className="inp"
            autoComplete="off"
            value={deepgramKey}
            onChange={(e) => { setDeepgramKey(e.target.value); setSaved(false); }}
            placeholder={keyPlaceholder(deepgramStatus, 'Opcional')}
          />
          <span className="hint">
            Sirve para que la IA entienda las notas de voz. La consigues en{' '}
            <a href="https://console.deepgram.com" target="_blank" rel="noopener noreferrer">console.deepgram.com</a>.
          </span>
        </label>
      </div>

      <div className="card pad" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <b>Prompt del sistema</b>
        <p className="hint" style={{ margin: 0 }}>
          Define la personalidad y las reglas del vendedor IA: qué vendes, cómo hablas, precios, horarios y qué no debe
          hacer. La información del contacto se agrega automáticamente al final.
        </p>
        <textarea
          className="inp"
          rows={14}
          value={settings.system_prompt ?? ''}
          onChange={(e) => set('system_prompt', e.target.value || null)}
          placeholder="Eres un vendedor experto de..."
          style={{ fontFamily: 'monospace', fontSize: 13, resize: 'vertical' }}
        />
      </div>

      <div className="card pad" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <b>Escalamiento a humano</b>

        <label className="fld">
          <span className="lbl">Mensaje de escalamiento</span>
          <input
            className="inp"
            value={settings.escalation_message ?? ''}
            onChange={(e) => set('escalation_message', e.target.value || null)}
            placeholder="Entendido, te comunico con un asesor ahora..."
            maxLength={500}
          />
          <span className="hint">Mensaje que se envía al cliente cuando la IA lo transfiere a un humano.</span>
        </label>

        <label className="fld">
          <span className="lbl">Máximo de mensajes antes de escalar</span>
          <input
            className="inp"
            type="number"
            min={3}
            max={50}
            value={settings.max_messages_before_escalation}
            onChange={(e) => set('max_messages_before_escalation', Number(e.target.value) || 10)}
            style={{ maxWidth: 120 }}
          />
          <span className="hint">Si después de esta cantidad de mensajes del cliente la IA no resolvió, se transfiere automáticamente.</span>
        </label>
      </div>

      <div>
        <button className="btn p" onClick={save} disabled={saving}>
          {saving ? 'Guardando...' : 'Guardar configuración'}
        </button>
      </div>
    </div>
  );
}
