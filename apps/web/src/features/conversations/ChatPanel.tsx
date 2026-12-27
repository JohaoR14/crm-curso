import { useEffect, useRef, useState } from 'react';
import { IconChevronLeft, IconConversations } from '../../components/icons';
import { TruncatedChip } from '../../components/TruncatedChip';
import { useConversation } from '../../hooks/useConversation';
import { usePipelineStages, useTags } from '../../hooks/useContacts';
import { api } from '../../lib/api';
import { can } from '../../lib/permissions';
import { STAGE_CLS } from '../../lib/pipelineStages';
import { Composer } from './Composer';
import { MessageBubble } from './MessageBubble';
import { TagPicker } from './TagPicker';
import type { Conversation, PipelineStage, Tenant, User, UserListItem } from '../../lib/types';

export function ChatPanel({
  conversation,
  ready,
  onPatched,
  user,
  tenant,
  onBack,
}: {
  conversation: Conversation | null;
  ready: boolean;
  onPatched: (updated: Conversation) => void;
  user: User;
  tenant?: Tenant | null;
  /** En móvil el chat ocupa la pantalla completa; este callback vuelve
   * a mostrar la lista de conversaciones. En desktop queda sin uso (el
   * botón solo se muestra en <768px vía CSS). */
  onBack?: () => void;
}) {
  const [tagPickerOpen, setTagPickerOpen] = useState(false);
  const [agents, setAgents] = useState<UserListItem[]>([]);
  const [replyTo, setReplyTo] = useState<import('../../lib/types').Message | null>(null);
  const { messages, send, patch, refresh: refreshMessages } = useConversation(ready, conversation, onPatched);
  const canAssign = can(user, 'conversations', 'edit');

  useEffect(() => {
    if (!canAssign || !ready) return;
    api.get<UserListItem[]>('/api/users').then((users) => setAgents(users.filter((u) => u.is_active))).catch(() => {});
  }, [canAssign, ready]);
  const pipelineStages = usePipelineStages(ready);
  const { tags: allTags, refresh: refreshTags } = useTags(ready);
  const scrollRef = useRef<HTMLDivElement>(null);

  const changeStage = async (stage: PipelineStage) => {
    if (!conversation) return;
    await api.patch(`/api/crm/contacts/${conversation.contact_id}`, { pipeline_stage: stage });
    onPatched({ ...conversation, pipeline_stage: stage });
  };

  useEffect(() => {
    setReplyTo(null);
  }, [conversation?.id]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight });
  }, [messages]);

  if (!conversation) {
    return (
      <section className="chatPanel" aria-label="Chat" style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', background: 'var(--chat)' }}>
        <div className="empty" style={{ margin: 'auto' }}>
          <IconConversations size={40} />
          <h2 className="t2">Selecciona una conversación</h2>
          <p className="sub">Elige un chat de la lista para comenzar.</p>
        </div>
      </section>
    );
  }

  return (
    <section className="chatPanel" aria-label="Chat" style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', background: 'var(--chat)', position: 'relative' }}>
      <header className="row chatHeader" style={{ background: 'var(--sf)', borderBottom: '1px solid var(--bd)', padding: '10px 16px', gap: 10, flex: 'none' }}>
        {onBack && (
          <button
            type="button"
            className="btn g ic sm chatBackBtn"
            aria-label="Volver a la lista"
            onClick={onBack}
          >
            <IconChevronLeft size={16} />
          </button>
        )}
        <span className="av">{conversation.contact_name.slice(0, 2).toUpperCase()}</span>
        <div style={{ minWidth: 0 }}>
          <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
            <b style={{ fontSize: 14 }}>{conversation.contact_name}</b>
            <select
              className={STAGE_CLS[conversation.pipeline_stage] || 'chip'}
              style={{ border: 'none', fontWeight: 500, cursor: 'pointer', appearance: 'none', paddingRight: 10 }}
              aria-label="Etapa del embudo de ventas"
              value={conversation.pipeline_stage}
              onChange={(e) => changeStage(e.target.value as PipelineStage)}
            >
              {pipelineStages.map((s) => (
                <option key={s.value} value={s.value}>
                  {s.label}
                </option>
              ))}
            </select>
            {conversation.is_sale && <TruncatedChip label="Venta" className="chip ok" />}
            {conversation.needs_attention && <TruncatedChip label="No atendido" className="chip warn" />}
            {conversation.tags.map((t) => (
              <TruncatedChip key={t.id} label={t.name} className="chip" />
            ))}
          </div>
          <div className="hint">
            {conversation.channel_label} · {conversation.contact_phone}
          </div>
        </div>
        <div className="sp" />
        <div className="chatHeaderActions">
          <button type="button" className="btn sm" onClick={() => setTagPickerOpen((v) => !v)}>
            + Añadir etiqueta
          </button>
          <span className="sep" style={{ width: 1, height: 24 }} />
          <button
            type="button"
            className={conversation.status === 'closed' ? 'btn sm p' : 'btn sm'}
            onClick={() => patch({ status: conversation.status === 'closed' ? 'open' : 'closed' })}
          >
            {conversation.status === 'closed' ? 'Reabrir' : 'Cerrar'}
          </button>
          <span className="sep" style={{ width: 1, height: 24 }} />
          <label className="row" style={{ gap: 8, fontWeight: 500, fontSize: 13, whiteSpace: 'nowrap' }}>
            <button
              type="button"
              className="sw"
              role="switch"
              aria-checked={conversation.ai_active}
              aria-label="Vendedor IA activo"
              onClick={() => patch({ ai_active: !conversation.ai_active })}
            />
            Vendedor IA activo
          </label>
          {canAssign && (
            <>
              <span className="sep" style={{ width: 1, height: 24 }} />
              <select
                className="btn sm"
                style={{ fontSize: 12, maxWidth: 160, cursor: 'pointer' }}
                aria-label="Asignar vendedor"
                value={conversation.assigned_user_id ?? ''}
                onChange={(e) => patch({ assigned_user_id: e.target.value || null })}
              >
                <option value="">Sin asignar</option>
                {agents.map((a) => (
                  <option key={a.id} value={a.id}>{a.email.split('@')[0]}</option>
                ))}
              </select>
            </>
          )}
        </div>
      </header>

      {tagPickerOpen && (
        <TagPicker
          conversation={conversation}
          allTags={allTags}
          onClose={() => setTagPickerOpen(false)}
          onPatch={patch}
          onTagsChanged={() => {
            patch({});
            refreshTags();
          }}
        />
      )}

      <div ref={scrollRef} className="no-custom-scroll" style={{ flex: 1, minHeight: 0, overflow: 'auto', padding: '16px 24px', display: 'flex', flexDirection: 'column', gap: 12 }}>
        {messages.map((m) => (
          <MessageBubble key={m.id} message={m} onReply={setReplyTo} />
        ))}
      </div>

      {conversation.status !== 'closed' ? (
        <Composer conversation={conversation} replyTo={replyTo} onCancelReply={() => setReplyTo(null)} onSend={send} onExtraSent={() => { refreshMessages(); onPatched({ ...conversation, ai_active: false }); }} />
      ) : (
        <div style={{ padding: '14px 24px', textAlign: 'center', color: 'var(--mu)', fontSize: 13, borderTop: '1px solid var(--bd)', background: 'var(--sf)' }}>
          Conversación cerrada · Presiona <b>Reabrir</b> para continuar.
        </div>
      )}

    </section>
  );
}
