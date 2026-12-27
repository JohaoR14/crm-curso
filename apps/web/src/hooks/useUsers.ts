import { useCallback, useEffect, useState } from 'react';
import { api } from '../lib/api';
import type { UserListItem } from '../lib/types';

export function useUsers(ready: boolean) {
  const [users, setUsers] = useState<UserListItem[]>([]);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(() => {
    if (!ready) return;
    setLoading(true);
    api
      .get<UserListItem[]>('/api/users')
      .then(setUsers)
      .catch(() => setUsers([]))
      .finally(() => setLoading(false));
  }, [ready]);

  useEffect(refresh, [refresh]);

  return { users, loading, refresh };
}
