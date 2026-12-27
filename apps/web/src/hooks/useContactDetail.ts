import { useCallback, useEffect, useState } from 'react';
import { api, ApiError } from '../lib/api';
import type { AttributeDefinition, Consent, ContactAttribute, ContactDetail, ContactNote, ContactUpdateRequest, TimelineEvent, TimelineFilter } from '../lib/types';

export function useContactDetail(ready: boolean, contactId: string | null) {
  const [contact, setContact] = useState<ContactDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');

  const refresh = useCallback(() => {
    if (!ready || !contactId) return;
    setLoading(true);
    setLoadError('');
    api
      .get<ContactDetail>(`/api/crm/contacts/${contactId}`)
      .then(setContact)
      .catch((err) => setLoadError(err instanceof ApiError ? err.message : 'No se pudo cargar el contacto'))
      .finally(() => setLoading(false));
  }, [ready, contactId]);

  useEffect(refresh, [refresh]);

  const update = useCallback(
    async (changes: ContactUpdateRequest) => {
      if (!contactId) return;
      const updated = await api.patch<ContactDetail>(`/api/crm/contacts/${contactId}`, changes);
      setContact(updated);
    },
    [contactId],
  );

  return { contact, loading, loadError, refresh, update };
}

export function useContactNotes(ready: boolean, contactId: string | null) {
  const [notes, setNotes] = useState<ContactNote[]>([]);
  const refresh = useCallback(() => {
    if (!ready || !contactId) return;
    api.get<ContactNote[]>(`/api/crm/contacts/${contactId}/notes`).then(setNotes).catch(() => setNotes([]));
  }, [ready, contactId]);
  useEffect(refresh, [refresh]);

  const add = useCallback(
    async (body: string) => {
      if (!contactId) return;
      await api.post(`/api/crm/contacts/${contactId}/notes`, { body });
      refresh();
    },
    [contactId, refresh],
  );

  return { notes, add };
}

export function useConsents(ready: boolean, contactId: string | null) {
  const [consents, setConsents] = useState<Consent[]>([]);
  const refresh = useCallback(() => {
    if (!ready || !contactId) return;
    api.get<Consent[]>(`/api/crm/contacts/${contactId}/consents`).then(setConsents).catch(() => setConsents([]));
  }, [ready, contactId]);
  useEffect(refresh, [refresh]);

  const add = useCallback(
    async (status: 'granted' | 'revoked' | 'pending', evidence: string) => {
      if (!contactId) return;
      await api.post(`/api/crm/contacts/${contactId}/consents`, { status, evidence, purpose: 'marketing_messages' });
      refresh();
    },
    [contactId, refresh],
  );

  return { consents, add };
}

export function useAttributes(ready: boolean, contactId: string | null) {
  const [definitions, setDefinitions] = useState<AttributeDefinition[]>([]);
  const [values, setValues] = useState<ContactAttribute[]>([]);

  const refresh = useCallback(() => {
    if (!ready) return;
    api.get<AttributeDefinition[]>('/api/crm/attributes').then(setDefinitions).catch(() => setDefinitions([]));
    if (contactId) api.get<ContactAttribute[]>(`/api/crm/contacts/${contactId}/attributes`).then(setValues).catch(() => setValues([]));
  }, [ready, contactId]);
  useEffect(refresh, [refresh]);

  const setValue = useCallback(
    async (definitionId: string, value: string) => {
      if (!contactId) return;
      await api.put(`/api/crm/contacts/${contactId}/attributes/${definitionId}`, { value });
      refresh();
    },
    [contactId, refresh],
  );

  const createDefinition = useCallback(
    async (name: string) => {
      await api.post('/api/crm/attributes', { name, type: 'text' });
      refresh();
    },
    [refresh],
  );

  return { definitions, values, setValue, createDefinition };
}

export function useTimeline(ready: boolean, contactId: string | null, filter: TimelineFilter) {
  const [items, setItems] = useState<TimelineEvent[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!ready || !contactId) return;
    setLoading(true);
    api
      .get<{ items: TimelineEvent[]; next_cursor: string | null }>(`/api/crm/contacts/${contactId}/timeline?filter=${filter}`)
      .then((res) => {
        setItems(res.items);
        setCursor(res.next_cursor);
      })
      .finally(() => setLoading(false));
  }, [ready, contactId, filter]);

  const loadMore = useCallback(() => {
    if (!contactId || !cursor) return;
    api.get<{ items: TimelineEvent[]; next_cursor: string | null }>(`/api/crm/contacts/${contactId}/timeline?filter=${filter}&cursor=${encodeURIComponent(cursor)}`).then((res) => {
      setItems((current) => [...current, ...res.items]);
      setCursor(res.next_cursor);
    });
  }, [contactId, filter, cursor]);

  return { items, hasMore: !!cursor, loading, loadMore };
}
