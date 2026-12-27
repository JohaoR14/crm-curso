import { useEffect, useRef } from 'react';
import { readEvents } from '../lib/api';

const RECONNECT_DELAY_MS = 2000;

/** Keeps the SSE stream open and calls onEvent per message, reconnecting after drops. */
export function useSSE(ready: boolean, onEvent: (data: unknown) => void) {
  // The connection itself only needs to open once per `ready` — but the
  // callback closes over props like the selected conversation, which change
  // far more often. Without this ref, the long-lived loop below would keep
  // calling whatever `onEvent` existed when it first connected (e.g. still
  // refreshing a conversation you've since navigated away from) instead of
  // the current one.
  const onEventRef = useRef(onEvent);
  onEventRef.current = onEvent;

  useEffect(() => {
    if (!ready) return;
    const controller = new AbortController();
    let stopped = false;

    async function loop() {
      while (!stopped) {
        try {
          console.info('[sse] conectando');
          await readEvents((data) => onEventRef.current(data), controller.signal);
          console.info('[sse] conexión cerrada por el servidor, reconectando');
        } catch (err) {
          if (controller.signal.aborted) return;
          console.error('[sse] error de conexión, reintentando', err);
        }
        if (stopped) return;
        await new Promise((resolve) => setTimeout(resolve, RECONNECT_DELAY_MS));
      }
    }

    loop();
    return () => {
      stopped = true;
      controller.abort();
    };
  }, [ready]);
}
