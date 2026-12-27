import { useCallback, useEffect, useState } from 'react';
import { api, ApiError } from '../lib/api';
import type { ContactFilters, ContactListResponse, PipelineStage, Tag } from '../lib/types';

const PAGE_SIZE = 9;

function buildQuery(filters: ContactFilters, cursor: string | null): string {
  const params = new URLSearchParams();
  if (filters.q) params.set('q', filters.q);
  if (filters.tag_id) params.set('tag_id', filters.tag_id);
  if (filters.channel) params.set('channel', filters.channel);
  if (filters.consent_status) params.set('consent_status', filters.consent_status);
  if (filters.pipeline_stage) params.set('pipeline_stage', filters.pipeline_stage);
  if (cursor) params.set('cursor', cursor);
  params.set('limit', String(PAGE_SIZE));
  return params.toString();
}

export function useContacts(ready: boolean, filters: ContactFilters) {
  const [response, setResponse] = useState<ContactListResponse>({ items: [], total: 0, next_cursor: null });
  const [cursorStack, setCursorStack] = useState<(string | null)[]>([null]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');

  const currentCursor = cursorStack[cursorStack.length - 1];

  const fetchPage = useCallback(
    (cursor: string | null) => {
      if (!ready) return;
      setLoading(true);
      setLoadError('');
      api
        .get<ContactListResponse>(`/api/crm/contacts?${buildQuery(filters, cursor)}`)
        .then(setResponse)
        .catch((err) => setLoadError(err instanceof ApiError ? err.message : 'No se pudo conectar con la API.'))
        .finally(() => setLoading(false));
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [ready, JSON.stringify(filters)],
  );

  // Filters changing resets to page 1.
  useEffect(() => {
    setCursorStack([null]);
    fetchPage(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, JSON.stringify(filters)]);

  const nextPage = () => {
    if (!response.next_cursor) return;
    const cursor = response.next_cursor;
    setCursorStack((stack) => [...stack, cursor]);
    fetchPage(cursor);
  };

  const prevPage = () => {
    if (cursorStack.length <= 1) return;
    const stack = cursorStack.slice(0, -1);
    setCursorStack(stack);
    fetchPage(stack[stack.length - 1]);
  };

  return {
    items: response.items,
    total: response.total,
    hasNext: !!response.next_cursor,
    hasPrev: cursorStack.length > 1,
    page: cursorStack.length,
    loading,
    loadError,
    nextPage,
    prevPage,
    refresh: () => fetchPage(currentCursor),
  };
}

export function useTags(ready: boolean) {
  const [tags, setTags] = useState<Tag[]>([]);
  const refresh = useCallback(() => {
    if (!ready) return;
    api.get<Tag[]>('/api/crm/tags').then(setTags).catch(() => setTags([]));
  }, [ready]);
  useEffect(refresh, [refresh]);
  return { tags, refresh };
}

export function usePipelineStages(ready: boolean) {
  const [stages, setStages] = useState<{ value: PipelineStage; label: string }[]>([]);
  useEffect(() => {
    if (!ready) return;
    api.get<{ value: PipelineStage; label: string }[]>('/api/crm/pipeline-stages').then(setStages).catch(() => setStages([]));
  }, [ready]);
  return stages;
}
