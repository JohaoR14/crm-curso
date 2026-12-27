import { useEffect, useState } from 'react';
import { IconClose } from '../../components/icons';
import { api, ApiError } from '../../lib/api';
import type { DuplicateGroup } from '../../lib/types';
import { useDuplicates } from '../../hooks/useSegments';

export function DuplicatesModal({ ready, onClose, onMerged }: { ready: boolean; onClose: () => void; onMerged: () => void }) {
  const { groups, loading, refresh } = useDuplicates(ready);
  const [error, setError] = useState('');

  useEffect(refresh, [refresh]);

  return (
    <>
      <div className="scrim" onClick={onClose} />
      <aside className="drawer" style={{ width: 460 }} role="dialog" aria-modal="true" aria-label="Contactos duplicados">
        <header className="row" style={{ padding: '14px 16px', borderBottom: '1px solid var(--bd)' }}>
          <h2 className="t2 sp">Posibles duplicados</h2>
          <button type="button" className="btn g ic" aria-label="Cerrar" onClick={onClose}>
            <IconClose size={16} />
          </button>
        </header>
        <div style={{ flex: 1, minHeight: 0, overflow: 'auto', padding: 16, display: 'flex', flexDirection: 'column', gap: 16 }}>
          {loading && <div className="skel" style={{ height: 60 }} />}
          {!loading && groups.length === 0 && <p className="hint">No se encontraron contactos con el mismo teléfono o correo.</p>}
          {error && <div className="banner bad">{error}</div>}
          {groups.map((g, i) => (
            <DuplicateGroupCard
              key={i}
              group={g}
              onMerge={async (keepId) => {
                setError('');
                try {
                  await api.post('/api/crm/contacts/merge', {
                    keep_id: keepId,
                    merge_ids: g.contacts.filter((c) => c.id !== keepId).map((c) => c.id),
                    confirm: true,
                  });
                  refresh();
                  onMerged();
                } catch (err) {
                  setError(err instanceof ApiError ? err.message : 'No se pudo unificar');
                }
              }}
            />
          ))}
        </div>
      </aside>
    </>
  );
}

function DuplicateGroupCard({ group, onMerge }: { group: DuplicateGroup; onMerge: (keepId: string) => void }) {
  const [keepId, setKeepId] = useState(group.contacts[0]?.id);

  return (
    <div className="card pad" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <div className="hint">
        Coinciden por {group.match_on === 'phone_e164' ? 'teléfono' : 'correo'}: <b>{group.match_value}</b>
      </div>
      {group.contacts.map((c) => (
        <label key={c.id} className="row" style={{ gap: 8 }}>
          <input type="radio" name={`keep-${group.match_value}`} checked={keepId === c.id} onChange={() => setKeepId(c.id)} />
          <span className="sp">{c.name}</span>
        </label>
      ))}
      <button
        type="button"
        className="btn p sm"
        onClick={() => {
          if (!confirm('Esto unifica los contactos seleccionados en uno solo y no se puede deshacer. ¿Continuar?')) return;
          onMerge(keepId);
        }}
      >
        Unificar, conservando el marcado
      </button>
    </div>
  );
}
