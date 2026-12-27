import { useCallback, useEffect, useRef, useState } from 'react';
import { api, ApiError } from '../lib/api';
import { useSSE } from './useSSE';
import type { Conversation, ConversationPatch, Message } from '../lib/types';

export function useConversation(ready: boolean, conversation: Conversation | null, onPatched: (updated: Conversation) => void) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [error, setError] = useState('');
  const countRef = useRef(0);

  const refresh = useCallback(() => {
    if (!ready || !conversation) return;
    api.get<Message[]>(`/api/conversations/${conversation.id}/messages`).then((msgs) => {
      countRef.current = msgs.length;
      setMessages(msgs);
    }).catch(() => setMessages([]));
  }, [ready, conversation]);

  useEffect(refresh, [refresh]);
  useSSE(ready, refresh);

  // Safety net: el realtime principal es SSE alimentado por Redis pub/sub
  // (incluye eventos del worker Dramatiq). Este polling lento reconcilia por si
  // la conexión SSE cae en silencio detrás de Cloudflare/proxy.
  useEffect(() => {
    if (!ready || !conversation) return;
    const id = setInterval(() => {
      api.get<Message[]>(`/api/conversations/${conversation.id}/messages`).then((msgs) => {
        if (msgs.length !== countRef.current) {
          countRef.current = msgs.length;
          setMessages(msgs);
        }
      }).catch(() => {});
    }, 15000);
    return () => clearInterval(id);
  }, [ready, conversation]);

  const send = useCallback(
    async (content: string, replyTo?: Message | null) => {
      if (!conversation) return;
      setError('');
      const tempId = `pending-${crypto.randomUUID()}`;
      setMessages((current) => [
        ...current,
        { id: tempId, direction: 'outbound', content, status: 'queued', sender_label: null, is_ai: false, reply_to_id: replyTo?.id ?? null, reply_to_preview: replyTo?.content?.slice(0, 120) ?? null, created_at: new Date().toISOString() },
      ]);
      try {
        const body: Record<string, unknown> = { content };
        if (replyTo) body.reply_to_id = replyTo.id;
        const sent = await api.post<Message>(`/api/conversations/${conversation.id}/messages`, body);
        setMessages((current) => current.map((m) => (m.id === tempId ? sent : m)));
        onPatched({ ...conversation, ai_active: false });
      } catch (err) {
        setMessages((current) => current.map((m) => (m.id === tempId ? { ...m, status: 'failed' } : m)));
        setError(err instanceof ApiError ? err.message : 'No se pudo enviar el mensaje');
      }
    },
    [conversation, onPatched],
  );

  const patch = useCallback(
    async (changes: ConversationPatch) => {
      if (!conversation) return;
      const updated = await api.patch<Conversation>(`/api/conversations/${conversation.id}`, changes);
      onPatched(updated);
    },
    [conversation, onPatched],
  );

  return { messages, send, patch, error, refresh };
}
