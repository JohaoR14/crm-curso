import { useState, type FormEvent } from 'react';
import { IconClose } from '../../components/icons';
import { api, ApiError } from '../../lib/api';
import type { ContactCreateRequest } from '../../lib/types';

export function NewContactModal({ onClose, onCreated }: { onClose: () => void; onCreated: () => void }) {
  const [form, setForm] = useState<ContactCreateRequest>({ name: '' });
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  const set = <K extends keyof ContactCreateRequest>(key: K, value: ContactCreateRequest[K]) => setForm((f) => ({ ...f, [key]: value }));

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError('');
    try {
      await api.post('/api/crm/contacts', form);
      onCreated();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'No se pudo crear el contacto');
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <div className="scrim" onClick={onClose} />
      <div className="modal" role="dialog" aria-modal="true" aria-label="Nuevo contacto">
        <header className="row">
          <h2 className="t2 sp">Nuevo contacto</h2>
          <button type="button" className="btn g ic" aria-label="Cerrar" onClick={onClose}>
            <IconClose size={16} />
          </button>
        </header>
        <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <label className="fld">
            <span className="lbl">Nombre</span>
            <input className="inp" value={form.name} onChange={(e) => set('name', e.target.value)} required />
          </label>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
            <label className="fld">
              <span className="lbl">Teléfono</span>
              <input className="inp" placeholder="9XXXXXXXX" value={form.phone || ''} onChange={(e) => set('phone', e.target.value)} />
            </label>
            <label className="fld">
              <span className="lbl">Correo</span>
              <input className="inp" type="email" value={form.email || ''} onChange={(e) => set('email', e.target.value)} />
            </label>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
            <label className="fld">
              <span className="lbl">Documento</span>
              <select className="inp" value={form.document_type || ''} onChange={(e) => set('document_type', e.target.value)}>
                <option value="">Sin especificar</option>
                <option value="DNI">DNI</option>
                <option value="RUC">RUC</option>
                <option value="CE">CE</option>
              </select>
            </label>
            <label className="fld">
              <span className="lbl">Número de documento</span>
              <input className="inp" value={form.document_number || ''} onChange={(e) => set('document_number', e.target.value)} />
            </label>
          </div>
          <label className="fld">
            <span className="lbl">Ciudad</span>
            <input className="inp" value={form.city || ''} onChange={(e) => set('city', e.target.value)} />
          </label>
          {error && <div className="banner bad">{error}</div>}
          <div className="row" style={{ gap: 8, justifyContent: 'flex-end' }}>
            <button type="button" className="btn" onClick={onClose}>
              Cancelar
            </button>
            <button type="submit" className="btn p" disabled={saving}>
              Crear contacto
            </button>
          </div>
        </form>
      </div>
    </>
  );
}
