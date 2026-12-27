import { useCallback, useEffect, useState } from 'react';
import { api, ApiError } from '../lib/api';
import { useSSE } from './useSSE';
import type { ChannelFilter, Conversation, ConversationStatusFilter } from '../lib/types';

export function useConversations(ready: boolean, status: ConversationStatusFilter, channel: ChannelFilter, userId?: string) {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [loadError, setLoadError] = useState('');

  const refresh = useCallback(() => {
    if (!ready) return;
    setLoadError('');
    api
      .get<Conversation[]>(`/api/conversations?status=${status}&channel=${channel}`)
      .then(setConversations)
      .catch((err) => {
        setConversations([]);
        setLoadError(err instanceof ApiError ? err.message : 'No se pudo conectar con la API. Revisa que esté corriendo en apps/api (ver README).');
      });
  }, [ready, status, channel]);

  useEffect(refresh, [refresh]);

  const handleEvent = useCallback((data: unknown) => {
    refresh();
    const evt = data as Record<string, unknown> | null;
    if (evt?.type === 'conversation.assigned' && evt.assigned_user_id === userId) {
      new Audio('/sounds/notification.wav').play().catch(() => {});
    }
  }, [refresh, userId]);

  useSSE(ready, handleEvent);

  return { conversations, loadError, refresh };
}
