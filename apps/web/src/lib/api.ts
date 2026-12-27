/**
 * Base de la API.
 * - Producción: vacío ('') = mismo dominio que el panel. Caddy manda /api/* y
 *   /uploads/* al backend, así que todas las rutas quedan relativas (/api/...).
 * - Desarrollo local: .env.development define VITE_API_URL=http://localhost:8010.
 */
export const API_URL: string = (import.meta.env.VITE_API_URL ?? '').replace(/\/+$/, '');

export function assetUrl(path: string): string {
  if (/^(https?:|blob:|data:)/.test(path)) return path;
  return `${API_URL}${path}`;
}

const blobCache = new Map<string, string>();

export async function fetchAssetBlob(path: string): Promise<string> {
  const url = assetUrl(path);
  const cached = blobCache.get(url);
  if (cached) return cached;
  const res = await fetch(url, { headers: { 'ngrok-skip-browser-warning': 'true' } });
  if (!res.ok) return url;
  const blob = await res.blob();
  const blobUrl = URL.createObjectURL(blob);
  blobCache.set(url, blobUrl);
  return blobUrl;
}

export class ApiError extends Error {
  detail: unknown;
  constructor(message: string, detail?: unknown) {
    super(message);
    this.detail = detail ?? message;
  }
}

const TOKEN_KEY = 'crm_token';

function readStoredToken(): string {
  try {
    return localStorage.getItem(TOKEN_KEY) || '';
  } catch {
    return '';
  }
}

let token = readStoredToken();

export function setToken(value: string) {
  token = value;
  try {
    localStorage.setItem(TOKEN_KEY, value);
  } catch {
    // Private browsing / storage disabled — the session just won't survive a reload.
  }
}

export function clearToken() {
  token = '';
  try {
    localStorage.removeItem(TOKEN_KEY);
  } catch {
    // ignore
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  // FormData bodies (file uploads) must NOT get a manual Content-Type — the
  // browser sets one itself with the multipart boundary included.
  const isFormData = init?.body instanceof FormData;
  const response = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: {
      ...(isFormData ? {} : { 'Content-Type': 'application/json' }),
      // Skips ngrok's free-tier browser-warning interstitial, which has no
      // CORS headers and otherwise breaks every request on a fresh tunnel.
      'ngrok-skip-browser-warning': 'true',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...init?.headers,
    },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = body?.detail;
    const msg = typeof detail === 'string' ? detail : typeof detail === 'object' && detail?.message ? detail.message : `Error ${response.status}`;
    throw new ApiError(msg, detail);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body?: unknown) => request<T>(path, { method: 'POST', body: body ? JSON.stringify(body) : undefined }),
  patch: <T>(path: string, body: unknown) => request<T>(path, { method: 'PATCH', body: JSON.stringify(body) }),
  put: <T>(path: string, body: unknown) => request<T>(path, { method: 'PUT', body: JSON.stringify(body) }),
  delete: <T>(path: string) => request<T>(path, { method: 'DELETE' }),
  upload: <T>(path: string, formData: FormData) => request<T>(path, { method: 'POST', body: formData }),
  raw: async (path: string): Promise<Blob> => {
    const response = await fetch(`${API_URL}${path}`, {
      headers: { 'ngrok-skip-browser-warning': 'true', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    });
    if (!response.ok) throw new ApiError(`Error ${response.status}`);
    return response.blob();
  },
};

/** A plain <a href> can't carry the Authorization header, so authenticated
 * file downloads (CSV export, etc.) go through fetch + a throwaway blob URL. */
export async function downloadFile(path: string, filename: string): Promise<void> {
  const response = await fetch(`${API_URL}${path}`, {
    headers: { 'ngrok-skip-browser-warning': 'true', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
  });
  if (!response.ok) throw new ApiError(`Error ${response.status}`);
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

/**
 * Reads the SSE stream via fetch instead of the native EventSource API.
 * EventSource can't set custom headers, so it can't send the ngrok bypass
 * header above — every connection attempt hit ngrok's warning interstitial
 * (confirmed: that page has no CORS headers, which is exactly the "No
 * Access-Control-Allow-Origin" error this caused). fetch can send it, so this
 * works the same way the rest of the app's requests already do.
 */
export async function readEvents(onEvent: (data: unknown) => void, signal: AbortSignal): Promise<void> {
  const response = await fetch(`${API_URL}/api/events?token=${encodeURIComponent(token)}`, {
    headers: { 'ngrok-skip-browser-warning': 'true' },
    signal,
  });
  if (!response.ok || !response.body) throw new ApiError(`Error ${response.status}`);
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  while (true) {
    const { done, value } = await reader.read();
    if (done) return;
    buffer += decoder.decode(value, { stream: true });
    const events = buffer.split('\n\n');
    buffer = events.pop() ?? '';
    for (const chunk of events) {
      if (chunk.startsWith('data:')) {
        try { onEvent(JSON.parse(chunk.slice(5).trim())); }
        catch { onEvent(null); }
      }
    }
  }
}
