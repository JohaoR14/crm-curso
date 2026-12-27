import { useState } from 'react';
import { IconSearch } from '../../components/icons';
import { usePipelineStages } from '../../hooks/useContacts';
import type { ChannelType, ContactFilters, PipelineStage, Tag } from '../../lib/types';

const CHANNEL_LABELS: Record<ChannelType, string> = { whatsapp: 'WhatsApp', instagram: 'Instagram', messenger: 'Messenger' };

export function ContactFilterBar({
  filters,
  onChange,
  tags,
  onSaveSegment,
}: {
  filters: ContactFilters;
  onChange: (filters: ContactFilters) => void;
  tags: Tag[];
  onSaveSegment: (name: string) => void;
}) {
  const [savingName, setSavingName] = useState<string | null>(null);
  const pipelineStages = usePipelineStages(true);
  const hasFilters = !!(filters.tag_id || filters.channel || filters.pipeline_stage || filters.q);
  return (
    <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
      <label className="search" style={{ width: 280, height: 34 }}>
        <IconSearch size={14} />
        <input
          placeholder="Buscar por nombre, teléfono, correo o documento"
          aria-label="Buscar contactos"
          value={filters.q || ''}
          onChange={(e) => onChange({ ...filters, q: e.target.value || undefined })}
        />
      </label>

      <select className="inp" style={{ width: 160 }} aria-label="Filtrar por etiqueta" value={filters.tag_id || ''} onChange={(e) => onChange({ ...filters, tag_id: e.target.value || undefined })}>
        <option value="">Etiqueta</option>
        {tags.map((t) => (
          <option key={t.id} value={t.id}>
            {t.name}
          </option>
        ))}
      </select>

      <select
        className="inp"
        style={{ width: 150 }}
        aria-label="Filtrar por canal"
        value={filters.channel || ''}
        onChange={(e) => onChange({ ...filters, channel: (e.target.value || undefined) as ChannelType | undefined })}
      >
        <option value="">Canal</option>
        {Object.entries(CHANNEL_LABELS).map(([value, label]) => (
          <option key={value} value={value}>
            {label}
          </option>
        ))}
      </select>

      <select
        className="inp"
        style={{ width: 150 }}
        aria-label="Filtrar por etapa"
        value={filters.pipeline_stage || ''}
        onChange={(e) => onChange({ ...filters, pipeline_stage: (e.target.value || undefined) as PipelineStage | undefined })}
      >
        <option value="">Etapa</option>
        {pipelineStages.map((s) => (
          <option key={s.value} value={s.value}>
            {s.label}
          </option>
        ))}
      </select>

      {hasFilters && (
        <button type="button" className="btn g sm" onClick={() => onChange({})}>
          Quitar filtros
        </button>
      )}

      {hasFilters && savingName === null && (
        <button type="button" className="btn g sm" onClick={() => setSavingName('')}>
          Guardar segmento
        </button>
      )}
      {savingName !== null && (
        <>
          <input className="inp sm" style={{ width: 180 }} placeholder="Nombre del segmento" autoFocus value={savingName} onChange={(e) => setSavingName(e.target.value)} />
          <button
            type="button"
            className="btn p sm"
            disabled={!savingName.trim()}
            onClick={() => {
              onSaveSegment(savingName.trim());
              setSavingName(null);
            }}
          >
            Guardar
          </button>
          <button type="button" className="btn g sm" onClick={() => setSavingName(null)}>
            Cancelar
          </button>
        </>
      )}
    </div>
  );
}
