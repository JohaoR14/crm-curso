import { useState } from 'react';
import { IconClose } from '../../components/icons';
import { api } from '../../lib/api';
import type { Conversation, ConversationPatch, Tag } from '../../lib/types';

export function TagPicker({
  conversation,
  allTags,
  onClose,
  onPatch,
  onTagsChanged,
}: {
  conversation: Conversation;
  allTags: Tag[];
  onClose: () => void;
  onPatch: (changes: ConversationPatch) => void;
  onTagsChanged: () => void;
}) {
  const [newTagName, setNewTagName] = useState('');
  const [creating, setCreating] = useState(false);
  const assignedIds = new Set(conversation.tags.map((t) => t.id));

  const toggleTag = async (tag: Tag) => {
    if (assignedIds.has(tag.id)) {
      await api.delete(`/api/crm/contacts/${conversation.contact_id}/tags/${tag.id}`);
    } else {
      await api.post(`/api/crm/contacts/${conversation.contact_id}/tags/${tag.id}`);
    }
    onTagsChanged();
  };

  const createTag = async () => {
    const name = newTagName.trim();
    if (!name) return;
    setCreating(true);
    try {
      const tag = await api.post<Tag>('/api/crm/tags', { name });
      await api.post(`/api/crm/contacts/${conversation.contact_id}/tags/${tag.id}`);
      setNewTagName('');
      onTagsChanged();
    } finally {
      setCreating(false);
    }
  };

  return (
    <>
      <div className="scrim" style={{ background: 'transparent' }} onClick={onClose} />
      <div className="card" style={{ position: 'absolute', top: 54, right: 16, width: 240, zIndex: 20, boxShadow: 'var(--sh)', padding: 10, display: 'flex', flexDirection: 'column', gap: 4 }}>
        <div className="row" style={{ marginBottom: 2 }}>
          <b className="t2 sp" style={{ fontSize: 13 }}>
            Etiquetas
          </b>
          <button type="button" className="btn g ic" style={{ width: 24, height: 24 }} aria-label="Cerrar" onClick={onClose}>
            <IconClose size={13} />
          </button>
        </div>

        <label className="pbtn" style={{ height: 32 }}>
          <span className="row" style={{ gap: 8 }}>
            <input type="checkbox" checked={conversation.is_sale} onChange={() => onPatch({ is_sale: !conversation.is_sale })} />
            Venta
          </span>
        </label>
        <label className="pbtn" style={{ height: 32 }}>
          <span className="row" style={{ gap: 8 }}>
            <input type="checkbox" checked={conversation.needs_attention} onChange={() => onPatch({ needs_attention: !conversation.needs_attention })} />
            No atendido
          </span>
        </label>

        {allTags.length > 0 && <div className="sep" style={{ margin: '4px 0' }} />}
        {allTags.map((tag) => (
          <label key={tag.id} className="pbtn" style={{ height: 32 }}>
            <span className="row" style={{ gap: 8, minWidth: 0 }}>
              <input type="checkbox" checked={assignedIds.has(tag.id)} onChange={() => toggleTag(tag)} />
              <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={tag.name}>
                {tag.name}
              </span>
            </span>
          </label>
        ))}

        <div className="sep" style={{ margin: '4px 0' }} />
        <div className="row" style={{ gap: 4 }}>
          <input
            className="inp sm"
            placeholder="Nueva etiqueta…"
            value={newTagName}
            onChange={(e) => setNewTagName(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && createTag()}
          />
          <button type="button" className="btn sm" disabled={!newTagName.trim() || creating} onClick={createTag}>
            Crear
          </button>
        </div>
      </div>
    </>
  );
}
