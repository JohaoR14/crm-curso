import { useCallback, useEffect, useRef, useState } from 'react';

type ConfirmOptions = {
  title?: string;
  message: string;
  confirmLabel?: string;
  cancelLabel?: string;
  danger?: boolean;
};

type ConfirmState = ConfirmOptions & { resolve: (ok: boolean) => void };

/** Global state so any component can open the dialog via `confirm()`. */
let _setState: ((s: ConfirmState | null) => void) | null = null;

/**
 * Imperative `confirm(opts)` that returns a Promise<boolean>.
 * Drop-in replacement for `window.confirm` with the app's own styling.
 */
export function confirm(opts: ConfirmOptions | string): Promise<boolean> {
  const options: ConfirmOptions = typeof opts === 'string' ? { message: opts } : opts;
  return new Promise<boolean>((resolve) => {
    _setState?.({ ...options, resolve });
  });
}

/**
 * Render this once at the app root (e.g. in App.tsx).
 * It listens for `confirm()` calls and renders the modal.
 */
export function ConfirmDialog() {
  const [state, setState] = useState<ConfirmState | null>(null);
  const confirmRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    _setState = setState;
    return () => { _setState = null; };
  }, []);

  // Focus the confirm button when the dialog opens
  useEffect(() => {
    if (state) confirmRef.current?.focus();
  }, [state]);

  // Close on Escape
  useEffect(() => {
    if (!state) return;
    const handler = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { state.resolve(false); setState(null); }
    };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [state]);

  const answer = useCallback((ok: boolean) => {
    state?.resolve(ok);
    setState(null);
  }, [state]);

  if (!state) return null;

  const isDanger = state.danger ?? true;

  return (
    <>
      {/* Backdrop */}
      <div
        style={{
          position: 'fixed', inset: 0, background: 'rgba(0,0,0,.55)',
          zIndex: 100, animation: 'fadeIn .15s ease',
        }}
        onClick={() => answer(false)}
      />

      {/* Dialog */}
      <div
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="confirm-title"
        aria-describedby="confirm-msg"
        style={{
          position: 'fixed', left: '50%', top: '50%',
          transform: 'translate(-50%, -50%)',
          width: 400, maxWidth: 'calc(100vw - 32px)',
          background: 'var(--sf)', border: '1px solid var(--bd)',
          borderRadius: 14, boxShadow: 'var(--sh)', zIndex: 101,
          padding: 24, display: 'flex', flexDirection: 'column', gap: 16,
          animation: 'modalIn .15s ease',
        }}
      >
        <h3 id="confirm-title" style={{ margin: 0, fontSize: 16, fontWeight: 600 }}>
          {state.title || 'Confirmar acción'}
        </h3>
        <p id="confirm-msg" style={{ margin: 0, fontSize: 14, color: 'var(--mu)', lineHeight: 1.5 }}>
          {state.message}
        </p>
        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end', marginTop: 4 }}>
          <button
            type="button"
            className="btn g"
            onClick={() => answer(false)}
          >
            {state.cancelLabel || 'Cancelar'}
          </button>
          <button
            ref={confirmRef}
            type="button"
            className="btn p"
            style={isDanger ? { background: 'var(--bad)', borderColor: 'var(--bad)' } : undefined}
            onClick={() => answer(true)}
          >
            {state.confirmLabel || 'Aceptar'}
          </button>
        </div>
      </div>
    </>
  );
}
