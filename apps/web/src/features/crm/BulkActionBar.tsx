import { useState } from 'react';
import { api, ApiError } from '../../lib/api';
import type { Tag } from '../../lib/types';

export function BulkActionBar({ selectedIds, tags, onDone, onClear }: { selectedIds: string[]; tags: Tag[]; onDone: () => void; onClear: () => void }) {
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const run = async (action: 'add_tag', tagId: string) => {
    setBusy(true);
    setError('');
    try {
      await api.post('/api/crm/contacts/bulk', { ids: selectedIds, action, tag_id: tagId });
      onDone();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'No se pudo completar la acción');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="row card pad" style={{ gap: 10, background: 'var(--sel)', borderColor: 'var(--pr)' }}>
      <b>{selectedIds.length} seleccionados</b>
      <select className="inp sm" style={{ width: 180 }} disabled={busy} defaultValue="" onChange={(e) => e.target.value && run('add_tag', e.target.value)} aria-label="Agregar etiqueta a la selección">
        <option value="" disabled>
          Agregar etiqueta…
        </option>
        {tags.map((t) => (
          <option key={t.id} value={t.id}>
            {t.name}
          </option>
        ))}
      </select>
      <div className="sp" />
      {error && <span className="hint" style={{ color: 'var(--bad)' }}>{error}</span>}
      <button type="button" className="btn g sm" onClick={onClear}>
        Limpiar selección
      </button>
    </div>
  );
}
