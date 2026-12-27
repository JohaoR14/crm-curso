import { ChannelBadge } from '../../components/ChannelBadge';
import { IconConversations } from '../../components/icons';
import { usePipelineStages } from '../../hooks/useContacts';
import { STAGE_CLS } from '../../lib/pipelineStages';
import { formatRelativeDay } from '../../lib/time';
import type { ContactListItem, PipelineStage } from '../../lib/types';



export function ContactsTable({
  items,
  loading,
  selected,
  onToggleSelect,
  onToggleSelectAll,
  onOpenChat,
  onOpenDetail,
  onChangeStage,
}: {
  items: ContactListItem[];
  loading: boolean;
  selected: Set<string>;
  onToggleSelect: (id: string) => void;
  onToggleSelectAll: () => void;
  onOpenChat: (contact: ContactListItem) => void;
  onOpenDetail: (contact: ContactListItem) => void;
  onChangeStage: (contact: ContactListItem, stage: PipelineStage) => void;
}) {
  const allSelected = items.length > 0 && items.every((c) => selected.has(c.id));
  const pipelineStages = usePipelineStages(true);

  if (loading) {
    return (
      <div className="tw">
        <table className="tbl">
          <tbody>
            {Array.from({ length: 6 }).map((_, i) => (
              <tr key={i}>
                <td className="cb" />
                <td colSpan={5}>
                  <div className="skel" style={{ height: 16, width: '60%' }} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }

  if (items.length === 0) {
    return (
      <div className="empty card">
        <IconConversations size={32} />
        <h2 className="t2">Aún no tienes contactos</h2>
        <p className="sub">Aparecerán cuando alguien te escriba por WhatsApp, Instagram o Messenger, o cuando los crees con «Nuevo contacto».</p>
      </div>
    );
  }

  return (
    <div className="tw cardsMobile">
      <table className="tbl">
        <thead>
          <tr>
            <th className="cb">
              <input type="checkbox" aria-label="Seleccionar todos" checked={allSelected} onChange={onToggleSelectAll} />
            </th>
            <th>Contacto</th>
            <th>Etapa</th>
            <th>Asignado a</th>
            <th>Última actividad</th>
            <th>Etiquetas</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {items.map((c) => {
            return (
              <tr
                key={c.id}
                onClick={(e) => {
                  if ((e.target as HTMLElement).closest('button, a, input, select, label')) return;
                  onOpenDetail(c);
                }}
              >
                <td className="cb">
                  <input type="checkbox" aria-label={`Seleccionar ${c.name}`} checked={selected.has(c.id)} onChange={() => onToggleSelect(c.id)} />
                </td>
                <td className="cardMain">
                  <div className="row" style={{ gap: 10 }}>
                    <span className="av">{c.name.slice(0, 2).toUpperCase()}</span>
                    <div style={{ minWidth: 0 }}>
                      <div style={{ fontWeight: 500 }}>{c.name}</div>
                      <div className="hint row" style={{ gap: 4 }}>
                        {c.channels.map((ch) => (
                          <ChannelBadge key={ch} channel={ch} size={14} />
                        ))}
                        {c.phone_e164 || '—'}
                      </div>
                    </div>
                  </div>
                </td>
                <td data-label="Etapa">
                  <select
                    className={STAGE_CLS[c.pipeline_stage] || 'chip'}
                    style={{ border: 'none', fontWeight: 500, cursor: 'pointer', appearance: 'none', paddingRight: 10 }}
                    aria-label={`Etapa de ${c.name}`}
                    value={c.pipeline_stage}
                    onChange={(e) => onChangeStage(c, e.target.value as PipelineStage)}
                  >
                    {pipelineStages.map((s) => (
                      <option key={s.value} value={s.value}>
                        {s.label}
                      </option>
                    ))}
                  </select>
                </td>
                <td className="hint" data-label="Asignado a">{c.assigned_user_name || '—'}</td>
                <td className="hint" data-label="Última actividad">{c.updated_at ? formatRelativeDay(c.updated_at) : '—'}</td>
                <td data-label="Etiquetas">
                  <div className="row" style={{ gap: 4, flexWrap: 'wrap' }}>
                    {c.tags.map((t) => (
                      <span key={t.id} className="chip" style={t.color ? { color: t.color, borderColor: t.color } : undefined}>
                        {t.name}
                      </span>
                    ))}
                  </div>
                </td>
                <td data-label="">
                  <div className="ra">
                    <button type="button" className="btn sm g" onClick={() => onOpenChat(c)}>
                      Abrir chat
                    </button>
                    <button type="button" className="btn sm g" onClick={() => onOpenDetail(c)}>
                      Ficha
                    </button>
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
