import { useEffect, useRef, useState } from 'react';
import { IconClose, IconEmoji, IconMic, IconPlus, IconSend } from '../../components/icons';
import type { Conversation, Message } from '../../lib/types';
import { responseWindowRemaining } from '../../lib/time';

export function Composer({ conversation, replyTo, onCancelReply, onSend }: { conversation: Conversation; replyTo: Message | null; onCancelReply: () => void; onSend: (content: string, replyTo: Message | null) => void }) {
  const [draft, setDraft] = useState('');
  const inputRef = useRef<HTMLInputElement>(null);
  const windowOpen = responseWindowRemaining(conversation.last_customer_message_at) !== 'Cerrada';

  useEffect(() => {
    if (replyTo) inputRef.current?.focus();
  }, [replyTo]);

  const submit = () => {
    const content = draft.trim();
    if (!content) return;
    onSend(content, replyTo);
    setDraft('');
    onCancelReply();
  };

  return (
    <footer style={{ background: 'var(--sf)', borderTop: '1px solid var(--bd)', padding: '0 16px 12px', flex: 'none', display: 'flex', flexDirection: 'column' }}>
      {replyTo && (
        <div className="row" style={{ gap: 8, padding: '8px 0 4px', borderBottom: '1px solid var(--bd)', marginBottom: 6 }}>
          <div
            style={{
              flex: 1,
              minWidth: 0,
              background: 'var(--sel)',
              borderLeft: '3px solid var(--pr)',
              borderRadius: 4,
              padding: '6px 10px',
              fontSize: 12,
              lineHeight: 1.3,
              overflow: 'hidden',
              maxHeight: 40,
            }}
          >
            <div style={{ fontWeight: 600, fontSize: 11, color: 'var(--pr)', marginBottom: 2 }}>
              {replyTo.direction === 'inbound' ? 'Cliente' : replyTo.is_ai ? 'Vendedor IA' : replyTo.sender_label || 'Tú'}
            </div>
            <div style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{replyTo.content}</div>
          </div>
          <button type="button" className="btn g ic sm" aria-label="Cancelar respuesta" onClick={onCancelReply}>
            <IconClose size={14} />
          </button>
        </div>
      )}
      <div style={{ paddingTop: replyTo ? 0 : 10 }}>
        <input
          ref={inputRef}
          className="inp"
          placeholder="Escribe un mensaje…"
          aria-label="Mensaje"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && submit()}
          disabled={!windowOpen}
        />
      </div>
      <div className="row" style={{ gap: 2 }}>
        <button type="button" className="tool" aria-label="Adjuntar">
          <IconPlus size={16} />
        </button>
        <button type="button" className="tool" aria-label="Emoji">
          <IconEmoji size={16} />
        </button>
        <span className="hint" style={{ marginLeft: 8 }}>
          El Vendedor IA se pausa al enviar un mensaje
        </span>
        <span className="sp" />
        <span className="chip" title="Tiempo restante de la ventana de 24 h">
          {responseWindowRemaining(conversation.last_customer_message_at)}
        </span>
        <button type="button" className="tool" aria-label="Micrófono">
          <IconMic size={16} />
        </button>
        <button type="button" className="tool" aria-label="Enviar" style={{ color: 'var(--pr)' }} onClick={submit} disabled={!windowOpen}>
          <IconSend size={18} />
        </button>
      </div>
    </footer>
  );
}
