/** Zona horaria del navegador (la del alumno o su equipo). */
const LOCAL_TZ = Intl.DateTimeFormat().resolvedOptions().timeZone;
const LOCALE = 'es';

function parseUTC(iso: string): Date {
  return iso.endsWith('Z') || iso.includes('+') || iso.includes('-', 10) ? new Date(iso) : new Date(iso + 'Z');
}

export function formatClock(iso: string): string {
  return parseUTC(iso).toLocaleTimeString(LOCALE, { hour: '2-digit', minute: '2-digit', timeZone: LOCAL_TZ });
}

export function formatRelativeDay(iso: string): string {
  return parseUTC(iso).toLocaleDateString(LOCALE, { timeZone: LOCAL_TZ, day: '2-digit', month: 'short' });
}

/** Horas y minutos restantes de la ventana de respuesta de 24h de Meta. */
export function responseWindowRemaining(lastCustomerMessageAt: string | null): string {
  if (!lastCustomerMessageAt) return 'Cerrada';
  const deadline = parseUTC(lastCustomerMessageAt).getTime() + 24 * 3600 * 1000;
  const remainingMs = deadline - Date.now();
  if (remainingMs <= 0) return 'Cerrada';
  const hours = Math.floor(remainingMs / 3600000);
  const minutes = Math.floor((remainingMs % 3600000) / 60000);
  return hours > 0 ? `${hours}h` : `${minutes}min`;
}
