import { useCallback, useEffect, useState } from 'react';
import { api, ApiError } from '../lib/api';
import type { ChannelConfig, ChannelConfigRequest, WebhookInfo } from '../lib/types';

export function useChannelSettings(ready: boolean) {
  const [channels, setChannels] = useState<ChannelConfig[]>([]);
  const [webhook, setWebhook] = useState<WebhookInfo | null>(null);
  const [loadError, setLoadError] = useState('');

  const refresh = useCallback(() => {
    if (!ready) return;
    setLoadError('');
    Promise.all([api.get<ChannelConfig[]>('/api/settings/channels'), api.get<WebhookInfo>('/api/settings/webhook')])
      .then(([channelsResult, webhookResult]) => {
        setChannels(channelsResult);
        setWebhook(webhookResult);
      })
      .catch((err) => {
        setChannels([]);
        setWebhook(null);
        setLoadError(err instanceof ApiError ? err.message : 'No se pudo conectar con la API. Revisa que esté corriendo en apps/api (ver README).');
      });
  }, [ready]);

  useEffect(refresh, [refresh]);

  const save = useCallback(async (channelId: string, data: ChannelConfigRequest) => {
    const updated = await api.put<ChannelConfig>(`/api/settings/channels/${channelId}`, data);
    setChannels((current) => current.map((c) => (c.id === updated.id ? updated : c)));
    return updated;
  }, []);

  return { channels, webhook, loadError, save };
}
