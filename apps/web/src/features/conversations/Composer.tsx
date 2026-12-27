import { useEffect, useRef, useState } from 'react';
import { IconClose, IconEmoji, IconPlus, IconSend } from '../../components/icons';
import { api, ApiError } from '../../lib/api';
import type { Conversation, Message } from '../../lib/types';
import { responseWindowRemaining } from '../../lib/time';
import { TemplatePicker } from './TemplatePicker';

// Selector simple, sin dependencias: los emojis más usados en ventas por chat.
const EMOJIS = [
  '😀', '😁', '😂', '😊', '😍', '😉', '😎', '🤔', '😅', '🙏', '👍', '👌', '👏', '🙌', '💪', '🤝',
  '❤️', '🔥', '✨', '🎉', '✅', '❌', '⚠️', '📌', '📅', '⏰', '📍', '📞', '📦', '🚚', '💳', '💰',
  '🛒', '🏠', '🚗', '📝', '📄', '📷', '👋', '😢', '😮', '🙂', '😇', '🥳', '⭐', '💯', '👉', '👀',
];

const ACCEPT = 'image/jpeg,image/png,.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.txt';
const MAX_MB = 16;

export function Composer({ conversation, replyTo, onCancelReply, onSend, onExtraSent }: {
  conversation: Conversation;
  replyTo: Message | null;
  onCancelReply: () => void;
  onSend: (content: string, replyTo: Message | null) => void;
  /** Se llama después de enviar un adjunto o una plantilla (para refrescar el chat). */
  onExtraSent?: (message: Message) => void;
}) {
  const [draft, setDraft] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState('');
  const [emojiOpen, setEmojiOpen] = useState(false);
  const [templateOpen, setTemplateOpen] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const windowOpen = responseWindowRemaining(conversation.last_customer_message_at) !== 'Cerrada';
  const isWhatsApp = conversation.channel === 'whatsapp';

  useEffect(() => {
    if (replyTo) inputRef.current?.focus();
  }, [replyTo]);

  useEffect(() => {
    setFile(null);
    setError('');
    setEmojiOpen(false);
  }, [conversation.id]);

  const sendFile = async () => {
    if (!file) return;
    setUploading(true);
    setError('');
    try {
      const form = new FormData();
      form.append('file', file);
      form.append('caption', draft.trim());
      const msg = await api.upload<Message>(`/api/conversations/${conversation.id}/attachments`, form);
      setFile(null);
      setDraft('');
      onExtraSent?.(msg);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'No se pudo enviar el archivo');
    } finally {
      setUploading(false);
    }
  };

  const submit = () => {
    if (file) {
      void sendFile();
      return;
    }
    const content = draft.trim();
    if (!content) return;
    onSend(content, replyTo);
    setDraft('');
    onCancelReply();
  };

  const pickFile = (f: File | undefined) => {
    setError('');
    if (!f) return;
    if (f.size > MAX_MB * 1024 * 1024) {
      setError(`El archivo pesa más de ${MAX_MB} MB`);
      return;
    }
    if (conversation.channel === 'instagram' && !f.type.startsWith('image/')) {
      setError('Instagram solo permite enviar imágenes');
      return;
    }
    setFile(f);
    inputRef.current?.focus();
  };

  const insertEmoji = (emoji: string) => {
    const el = inputRef.current;
    if (!el) {
      setDraft((d) => d + emoji);
      return;
    }
    const start = el.selectionStart ?? draft.length;
    const end = el.selectionEnd ?? draft.length;
    const next = draft.slice(0, start) + emoji + draft.slice(end);
    setDraft(next);
    requestAnimationFrame(() => {
      el.focus();
      el.setSelectionRange(start + emoji.length, start + emoji.length);
    });
  };

  return (
    <footer style={{ background: 'var(--sf)', borderTop: '1px solid var(--bd)', padding: '0 16px 12px', flex: 'none', display: 'flex', flexDirection: 'column', position: 'relative' }}>
      {!windowOpen && (
        <div className="banner warn" style={{ margin: '10px 0 0' }}>
          {isWhatsApp ? (
            <>
              La ventana de 24 h está cerrada: WhatsApp solo deja escribirle con una <b>plantilla aprobada</b>.{' '}
              <button type="button" className="btn sm p" style={{ marginLeft: 6 }} onClick={() => setTemplateOpen(true)}>Enviar plantilla</button>
            </>
          ) : (
            <>La ventana de 24 h está cerrada. Podrás responder cuando el cliente vuelva a escribir.</>
          )}
        </div>
      )}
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
      {file && (
        <div className="row" style={{ gap: 8, padding: '8px 0 0' }}>
          <span className="chip" style={{ maxWidth: '70%', overflow: 'hidden', textOverflow: 'ellipsis' }} title={file.name}>
            📎 {file.name}
          </span>
          <span className="hint">El texto que escribas irá como descripción</span>
          <span className="sp" />
          <button type="button" className="btn g ic sm" aria-label="Quitar archivo" onClick={() => setFile(null)} disabled={uploading}>
            <IconClose size={14} />
          </button>
        </div>
      )}
      {error && <div className="banner bad" style={{ margin: '8px 0 0' }}>{error}</div>}
      <div style={{ paddingTop: replyTo ? 0 : 10 }}>
        <input
          ref={inputRef}
          className="inp"
          placeholder={file ? 'Descripción (opcional)…' : 'Escribe un mensaje…'}
          aria-label="Mensaje"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && submit()}
          disabled={!windowOpen || uploading}
        />
      </div>
      <input
        ref={fileRef}
        type="file"
        accept={conversation.channel === 'instagram' ? 'image/jpeg,image/png' : ACCEPT}
        style={{ display: 'none' }}
        onChange={(e) => { pickFile(e.target.files?.[0]); e.target.value = ''; }}
      />
      <div className="row" style={{ gap: 2 }}>
        <button type="button" className="tool" aria-label="Adjuntar imagen o documento" title="Adjuntar imagen o documento" onClick={() => fileRef.current?.click()} disabled={!windowOpen || uploading}>
          <IconPlus size={16} />
        </button>
        <button type="button" className="tool" aria-label="Emoji" aria-expanded={emojiOpen} onClick={() => setEmojiOpen((o) => !o)} disabled={!windowOpen}>
          <IconEmoji size={16} />
        </button>
        <span className="hint" style={{ marginLeft: 8 }}>
          El Vendedor IA se pausa al enviar un mensaje
        </span>
        <span className="sp" />
        <span className="chip" title="Tiempo restante de la ventana de 24 h">
          {responseWindowRemaining(conversation.last_customer_message_at)}
        </span>
        <button type="button" className="tool" aria-label="Enviar" style={{ color: 'var(--pr)' }} onClick={submit} disabled={!windowOpen || uploading}>
          <IconSend size={18} />
        </button>
      </div>
      {emojiOpen && (
        <>
          <div style={{ position: 'fixed', inset: 0, zIndex: 30 }} onClick={() => setEmojiOpen(false)} />
          <div
            role="dialog"
            aria-label="Elegir emoji"
            style={{
              position: 'absolute', bottom: 'calc(100% - 4px)', left: 16, zIndex: 31,
              background: 'var(--sf)', border: '1px solid var(--bd)', borderRadius: 12, boxShadow: 'var(--sh)',
              padding: 8, display: 'grid', gridTemplateColumns: 'repeat(8, 32px)', gap: 2,
            }}
          >
            {EMOJIS.map((e) => (
              <button
                key={e}
                type="button"
                onClick={() => insertEmoji(e)}
                style={{ width: 32, height: 32, fontSize: 18, background: 'none', border: 'none', borderRadius: 6, cursor: 'pointer' }}
                aria-label={`Insertar ${e}`}
              >
                {e}
              </button>
            ))}
          </div>
        </>
      )}
      {templateOpen && (
        <TemplatePicker conversation={conversation} onClose={() => setTemplateOpen(false)} onSent={(m) => onExtraSent?.(m)} />
      )}
    </footer>
  );
}
