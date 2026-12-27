import { useMemo, useState } from 'react';
import { ChannelBadge } from '../../components/ChannelBadge';
import { IconBell, IconSearch } from '../../components/icons';
import { TruncatedChip } from '../../components/TruncatedChip';
import { usePipelineStages } from '../../hooks/useContacts';
import { STAGE_CLS } from '../../lib/pipelineStages';
import type { ChannelFilter, ChannelPublic, ChannelType, Conversation, User, UserRole } from '../../lib/types';
import { formatClock } from '../../lib/time';

type ChannelTab = { value: ChannelFilter; label: string; channel: ChannelType | null };

const FALLBACK_TABS: ChannelTab[] = [
  { value: 'all', label: 'Todos', channel: null },
  { value: 'whatsapp', label: 'WhatsApp', channel: 'whatsapp' },
  { value: 'instagram', label: 'Instagram', channel: 'instagram' },
  { value: 'messenger', label: 'Messenger', channel: 'messenger' },
];

function buildChannelTabs(channels: ChannelPublic[]): ChannelTab[] {
  if (!channels.length) return FALLBACK_TABS;
  const typeCount: Record<string, number> = {};
  for (const ch of channels) typeCount[ch.type] = (typeCount[ch.type] || 0) + 1;
  const hasMultiple = Object.values(typeCount).some(c => c > 1);
  if (!hasMultiple) return FALLBACK_TABS;
  const tabs: ChannelTab[] = [{ value: 'all', label: 'Todos', channel: null }];
  for (const ch of channels) {
    if (ch.status !== 'active') continue;
    tabs.push({ value: ch.id, label: ch.display_name, channel: ch.type });
  }
  return tabs;
}

export function ConversationList({
  ready,
  conversations,
  selectedId,
  onSelect,
  channel,
  onChannel,
  userRole,
  tenantChannels = [],
}: {
  ready: boolean;
  conversations: Conversation[];
  selectedId: string | null;
  onSelect: (conversation: Conversation) => void;
  channel: ChannelFilter;
  onChannel: (value: ChannelFilter) => void;
  userRole?: UserRole;
  tenantChannels?: ChannelPublic[];
}) {
  const [query, setQuery] = useState('');
  const [tagFilter, setTagFilter] = useState('');
  const [stageFilter, setStageFilter] = useState('');
  const pipelineStages = usePipelineStages(ready);
  const stageLabel = Object.fromEntries(pipelineStages.map((s) => [s.value, s.label]));
  const channelTabs = useMemo(() => buildChannelTabs(tenantChannels), [tenantChannels]);

  const allTags = useMemo(() => {
    const map = new Map<string, string>();
    for (const c of conversations) for (const t of c.tags) map.set(t.id, t.name);
    return [...map.entries()].sort((a, b) => a[1].localeCompare(b[1]));
  }, [conversations]);

  const visible = conversations.filter((c) => {
    if (query && !c.contact_name.toLowerCase().includes(query.toLowerCase())) return false;
    if (tagFilter && !c.tags.some((t) => t.id === tagFilter)) return false;
    if (stageFilter && c.pipeline_stage !== stageFilter) return false;
    return true;
  });

  return (
    <section aria-label="Lista de conversaciones" style={{ width: 270, flex: 'none', display: 'flex', flexDirection: 'column', borderRight: '1px solid var(--bd)', background: 'var(--sf)' }}>
      <div className="ctabs" role="group" aria-label="Canal" style={channelTabs.length > 4 ? { overflowX: 'auto', flexWrap: 'nowrap' } : undefined}>
        {channelTabs.map((tab) => (
          <button key={tab.value} type="button" className="ctab" aria-pressed={channel === tab.value} aria-label={tab.label} title={tab.label} onClick={() => onChannel(tab.value)}>
            {tab.channel ? (
              channelTabs.length > 4
                ? <span style={{ display: 'flex', alignItems: 'center', gap: 4, whiteSpace: 'nowrap' }}><ChannelBadge channel={tab.channel} size={16} /><span style={{ fontSize: 10 }}>{tab.label}</span></span>
                : <ChannelBadge channel={tab.channel} size={20} />
            ) : <span style={{ fontSize: 11, fontWeight: 600 }}>Todos</span>}
          </button>
        ))}
      </div>

      <div style={{ margin: '4px 12px 8px', display: 'flex', flexDirection: 'column', gap: 6 }}>
        <label className="search" style={{ width: '100%', height: 32 }}>
          <IconSearch size={14} />
          <input type="search" placeholder="Buscar" aria-label="Buscar conversación" value={query} onChange={(e) => setQuery(e.target.value)} />
        </label>
        <div style={{ display: 'flex', gap: 6 }}>
          <select
            className="inp"
            value={tagFilter}
            onChange={(e) => setTagFilter(e.target.value)}
            style={{ flex: 1, height: 30, fontSize: 12, padding: '0 6px', borderRadius: 8, minWidth: 0 }}
            aria-label="Filtrar por etiqueta"
          >
            <option value="">Etiqueta</option>
            {allTags.map(([id, name]) => (
              <option key={id} value={id}>{name}</option>
            ))}
          </select>
          <select
            className="inp"
            value={stageFilter}
            onChange={(e) => setStageFilter(e.target.value)}
            style={{ flex: 1, height: 30, fontSize: 12, padding: '0 6px', borderRadius: 8, minWidth: 0 }}
            aria-label="Filtrar por etapa"
          >
            <option value="">Etapa</option>
            {pipelineStages.map((s) => (
              <option key={s.value} value={s.value}>{s.label}</option>
            ))}
          </select>
        </div>
      </div>

      <div style={{ flex: 1, minHeight: 0, overflow: 'auto', borderTop: '1px solid var(--bd)' }}>
        {visible.map((c) => (
          <button key={c.id} type="button" className="crow" aria-current={selectedId === c.id} onClick={() => onSelect(c)}>
              <span className="av">{c.contact_name.slice(0, 2).toUpperCase()}</span>
              <span style={{ flex: 1, minWidth: 0 }}>
                <span className="row" style={{ gap: 6 }}>
                  <b className="sp" style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {c.contact_name}
                  </b>
                  <span className="hint num">{formatClock(c.updated_at)}</span>
                </span>
                <span className="mu" style={{ display: 'block', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', margin: '2px 0 6px', fontSize: 12.5 }}>
                  {c.preview}
                </span>
                <span className="row" style={{ gap: 6 }}>
                  <ChannelBadge channel={c.channel} size={18} />
                  <span className="sp" />
                  {c.reminder_sent && <IconBell size={14} color="var(--nv)" strokeWidth={1.6} />}
                </span>
                {(c.pipeline_stage !== 'nuevo' || c.is_sale || c.needs_attention || c.tags.length > 0 || (userRole !== 'agent' && c.assigned_user_email)) && (
                  <span className="row" style={{ gap: 4, flexWrap: 'wrap', marginTop: 4 }}>
                    {c.pipeline_stage !== 'nuevo' && (
                      <TruncatedChip label={stageLabel[c.pipeline_stage] ?? c.pipeline_stage} className={STAGE_CLS[c.pipeline_stage] || 'chip'} maxWidth={90} />
                    )}
                    {c.is_sale && <TruncatedChip label="Venta" className="chip ok" maxWidth={70} />}
                    {c.needs_attention && <TruncatedChip label="No atendido" className="chip warn" maxWidth={90} />}
                    {c.tags.map((t) => (
                      <TruncatedChip key={t.id} label={t.name} className="chip" maxWidth={90} />
                    ))}
                    {userRole !== 'agent' && c.assigned_user_email && (
                      <TruncatedChip label={c.assigned_user_email.split('@')[0]} className="chip" maxWidth={100} />
                    )}
                  </span>
                )}
              </span>
          </button>
        ))}
      </div>
    </section>
  );
}
