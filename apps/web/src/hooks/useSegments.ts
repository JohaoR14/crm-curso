import { useCallback, useEffect, useState } from 'react';
import { api } from '../lib/api';
import type { ContactFilters, DuplicateGroup, SavedSegment } from '../lib/types';

export function useSegments(ready: boolean) {
  const [segments, setSegments] = useState<SavedSegment[]>([]);
  const refresh = useCallback(() => {
    if (!ready) return;
    api.get<SavedSegment[]>('/api/crm/segments').then(setSegments).catch(() => setSegments([]));
  }, [ready]);
  useEffect(refresh, [refresh]);

  const save = useCallback(
    async (name: string, filter: ContactFilters, shared: boolean) => {
      await api.post('/api/crm/segments', { name, filter, shared });
      refresh();
    },
    [refresh],
  );

  const remove = useCallback(
    async (id: string) => {
      await api.delete(`/api/crm/segments/${id}`);
      refresh();
    },
    [refresh],
  );

  return { segments, save, remove };
}

export function useDuplicates(ready: boolean) {
  const [groups, setGroups] = useState<DuplicateGroup[]>([]);
  const [loading, setLoading] = useState(false);
  const refresh = useCallback(() => {
    if (!ready) return;
    setLoading(true);
    api
      .get<DuplicateGroup[]>('/api/crm/contacts/duplicates')
      .then(setGroups)
      .finally(() => setLoading(false));
  }, [ready]);

  return { groups, loading, refresh };
}
