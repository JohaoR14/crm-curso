import { useCallback, useEffect, useState } from 'react';
import { api } from '../lib/api';
import type { Profile } from '../lib/types';

export function useProfiles(ready: boolean) {
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(() => {
    if (!ready) return;
    setLoading(true);
    api
      .get<Profile[]>('/api/profiles')
      .then(setProfiles)
      .catch(() => setProfiles([]))
      .finally(() => setLoading(false));
  }, [ready]);

  useEffect(refresh, [refresh]);

  return { profiles, loading, refresh };
}
