import { useCallback, useEffect, useState } from 'react';
import { api, ApiError, clearToken, setToken } from '../lib/api';
import type { User } from '../lib/types';

type AuthResponse = { access_token: string; user: User };

export type SetupPayload = {
  business_name: string;
  full_name: string;
  email: string;
  password: string;
};

export function useAuth() {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);
  const [needsSetup, setNeedsSetup] = useState(false);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      // Primera vez: si todavía no existe ningún administrador, el backend
      // responde needs_setup=true y mostramos la pantalla de creación de cuenta.
      try {
        const status = await api.get<{ needs_setup?: boolean }>('/api/setup/status');
        if (!cancelled && status?.needs_setup) {
          clearToken();
          setNeedsSetup(true);
          setReady(true);
          return;
        }
      } catch {
        // Endpoint no disponible: seguimos con el flujo normal de login.
      }
      try {
        const me = await api.get<User>('/api/auth/me');
        if (!cancelled) setUser(me);
      } catch {
        clearToken();
        if (!cancelled) setUser(null);
      } finally {
        if (!cancelled) setReady(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    try {
      const data = await api.post<AuthResponse>('/api/auth/login', { email, password });
      setToken(data.access_token);
      setUser(data.user);
      return null;
    } catch (err) {
      return err instanceof ApiError ? err.message : 'No se pudo conectar con el servidor.';
    }
  }, []);

  const setup = useCallback(async (payload: SetupPayload) => {
    try {
      const data = await api.post<AuthResponse>('/api/setup', payload);
      setToken(data.access_token);
      setUser(data.user);
      setNeedsSetup(false);
      return null;
    } catch (err) {
      return err instanceof ApiError ? err.message : 'No se pudo conectar con el servidor.';
    }
  }, []);

  const logout = useCallback(() => {
    clearToken();
    setUser(null);
  }, []);

  return { user, ready, needsSetup, login, setup, logout };
}
