import { useSyncExternalStore } from 'react';

function readSegments(): string[] {
  return window.location.hash.replace(/^#\/?/, '').split('/').filter(Boolean).map(decodeURIComponent);
}

let cached = readSegments();
let cachedKey = cached.join('/');

function subscribe(onChange: () => void) {
  window.addEventListener('hashchange', onChange);
  return () => window.removeEventListener('hashchange', onChange);
}

function getSnapshot(): string[] {
  const next = readSegments();
  const key = next.join('/');
  if (key !== cachedKey) {
    cached = next;
    cachedKey = key;
  }
  return cached;
}

export function useRoute(): string[] {
  return useSyncExternalStore(subscribe, getSnapshot);
}

export function navigate(segments: (string | null | undefined)[], opts?: { replace?: boolean }) {
  const hash = '#/' + segments.filter((s): s is string => !!s).map(encodeURIComponent).join('/');
  if (window.location.hash === hash) return;
  if (opts?.replace) {
    window.history.replaceState(null, '', hash);
    window.dispatchEvent(new HashChangeEvent('hashchange'));
  } else {
    window.location.hash = hash;
  }
}
