import { useCallback, useEffect, useState } from 'react';

type Theme = 'light' | 'dark';

function getSystemTheme(): Theme {
  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}

function getStoredTheme(): Theme | null {
  try {
    const v = localStorage.getItem('theme');
    if (v === 'light' || v === 'dark') return v;
  } catch { /* ignore */ }
  return null;
}

/** Clases del marco del panel (.app + .dk en modo oscuro) para pantallas que
 * se dibujan solas, como los editores de Automatizaciones y Flows. Sin el
 * marco no reciben los colores del tema. */
export function appFrameClass(): string {
  return (getStoredTheme() ?? getSystemTheme()) === 'dark' ? 'app dk' : 'app';
}

export function useTheme() {
  const [theme, setTheme] = useState<Theme>(() => getStoredTheme() ?? getSystemTheme());

  const apply = useCallback((t: Theme) => {
    const el = document.querySelector('.app');
    if (!el) return;
    if (t === 'dark') el.classList.add('dk');
    else el.classList.remove('dk');
  }, []);

  useEffect(() => {
    apply(theme);
  }, [theme, apply]);

  useEffect(() => {
    if (getStoredTheme()) return;
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    const handler = (e: MediaQueryListEvent) => setTheme(e.matches ? 'dark' : 'light');
    mq.addEventListener('change', handler);
    return () => mq.removeEventListener('change', handler);
  }, []);

  const toggle = useCallback(() => {
    setTheme((prev) => {
      const next = prev === 'dark' ? 'light' : 'dark';
      try { localStorage.setItem('theme', next); } catch { /* ignore */ }
      return next;
    });
  }, []);

  return { theme, toggle } as const;
}
