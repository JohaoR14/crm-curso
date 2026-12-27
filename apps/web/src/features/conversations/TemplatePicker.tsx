import { useEffect, useMemo, useState } from 'react';
import { api, ApiError } from '../../lib/api';
import type { Conversation, Message, MessageTemplate } from '../../lib/types';

/** Vista previa del cuerpo con las variables ya llenas. */
export function renderTemplateBody(t: MessageTemplate, values: Record<string, string>): string {
  return (t.body_text || '').replace(/\{\{\s*([A-Za-z0-9_]+)\s*\}\}/g, (m, name: string) => values[`body.${name}`] || m);
}

/** Modal para elegir una plantilla aprobada, llenar sus variables y enviarla. */
export function TemplatePicker({ conversation, onClose, onSent }: {
  conversation: Conversation;
  onClose: () => void;
  onSent: (message: Message) => void;
}) {
  const [templates, setTemplates] = useState<MessageTemplate[] | null>(null);
  const [selectedId, setSelectedId] = useState('');
  const [values, setValues] = useState<Record<string, string>>({});
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    api.get<MessageTemplate[]>('/api/templates?approved_only=true')
      .then(setTemplates)
      .catch((err) => { setTemplates([]); setError(err instanceof ApiError ? err.message : 'No se pudieron cargar las plantillas'); });
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const selected = useMemo(() => templates?.find((t) => t.id === selectedId) ?? null, [templates, selectedId]);
  const missing = selected ? selected.fields.filter((f) => !values[f.key]?.trim()) : [];

  const send = async () => {
    if (!selected || missing.length) return;
    setSending(true);
    setError('');
    try {
      const msg = await api.post<Message>('/api/templates/send', { conversation_id: conversation.id, template_id: selected.id, values });
      onSent(msg);
      onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'No se pudo enviar la plantilla');
    } finally {
      setSending(false);
    }
  };

  return (
    <>
      <div className="scrim" onClick={onClose} />
      <div className="modal" role="dialog" aria-modal="true" aria-label="Enviar plantilla">
        <h3 className="t2" style={{ margin: 0 }}>Enviar plantilla de WhatsApp</h3>
        <p className="hint" style={{ margin: 0 }}>
          Pasaron más de 24 h desde el último mensaje de {conversation.contact_name}. WhatsApp solo permite escribirle con una plantilla aprobada por Meta.
        </p>
        {templates === null ? (
          <p className="sub">Cargando plantillas…</p>
        ) : templates.length === 0 ? (
          <div className="banner inf">No hay plantillas aprobadas. Ve a <b>Plantillas</b> y pulsa «Sincronizar desde Meta».</div>
        ) : (
          <label className="fld">
            <span className="lbl">Plantilla</span>
            <select className="inp" value={selectedId} onChange={(e) => { setSelectedId(e.target.value); setValues({}); }}>
              <option value="">— Elegir —</option>
              {templates.map((t) => (
                <option key={t.id} value={t.id}>{t.name} ({t.language})</option>
              ))}
            </select>
          </label>
        )}
        {selected && (
          <>
            {selected.fields.map((f) => (
              <label key={f.key} className="fld">
                <span className="lbl">{f.label}</span>
                <input
                  className="inp"
                  value={values[f.key] ?? ''}
                  placeholder={f.example || ''}
                  onChange={(e) => setValues((v) => ({ ...v, [f.key]: e.target.value }))}
                />
              </label>
            ))}
            <div>
              <span className="lbl">Vista previa</span>
              <div style={{ whiteSpace: 'pre-wrap', fontSize: 13, background: 'var(--sf2)', borderRadius: 8, padding: 10 }}>
                {renderTemplateBody(selected, values) || '(sin texto)'}
              </div>
            </div>
          </>
        )}
        {error && <div className="banner bad">{error}</div>}
        <div className="row" style={{ gap: 8, justifyContent: 'flex-end' }}>
          <button type="button" className="btn g" onClick={onClose}>Cancelar</button>
          <button type="button" className="btn p" disabled={!selected || missing.length > 0 || sending} onClick={send}>
            {sending ? 'Enviando…' : 'Enviar plantilla'}
          </button>
        </div>
      </div>
    </>
  );
}
