/**
 * Conversión de horas entre UTC (lo que guarda la API) y la zona horaria del negocio
 * (lo que ve y escribe el usuario en la agenda), sin depender de la zona del navegador.
 */

export const DEFAULT_BUSINESS_TZ = 'America/Lima';

/** La API devuelve UTC; si la fecha viene sin zona (SQLite), se asume UTC. */
export function parseUTC(iso: string): Date {
  return /[zZ]$|[+-]\d{2}:?\d{2}$/.test(iso) ? new Date(iso) : new Date(iso + 'Z');
}

type Parts = { year: number; month: number; day: number; hour: number; minute: number };

const formatters = new Map<string, Intl.DateTimeFormat>();
function formatter(tz: string): Intl.DateTimeFormat {
  let f = formatters.get(tz);
  if (!f) {
    f = new Intl.DateTimeFormat('en-US', {
      timeZone: tz, hourCycle: 'h23',
      year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
    });
    formatters.set(tz, f);
  }
  return f;
}

/** Año, mes, día, hora y minuto de un instante en la zona `tz`. */
export function partsInTz(date: Date, tz: string): Parts {
  const p: Record<string, number> = {};
  for (const part of formatter(tz).formatToParts(date)) {
    if (part.type !== 'literal') p[part.type] = Number(part.value);
  }
  return { year: p.year, month: p.month, day: p.day, hour: p.hour === 24 ? 0 : p.hour, minute: p.minute };
}

const pad = (n: number) => String(n).padStart(2, '0');

/** "YYYY-MM-DD" con los componentes locales de un Date usado como "día de calendario". */
export function ymd(d: Date): string {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/** Día ("YYYY-MM-DD") en que cae un instante en la zona del negocio. */
export function dayKeyInTz(iso: string, tz: string): string {
  const p = partsInTz(parseUTC(iso), tz);
  return `${p.year}-${pad(p.month)}-${pad(p.day)}`;
}

/** Minutos desde la medianoche (zona del negocio). */
export function minutesInTz(iso: string, tz: string): number {
  const p = partsInTz(parseUTC(iso), tz);
  return p.hour * 60 + p.minute;
}

/** "HH:mm" en la zona del negocio. */
export function formatTimeInTz(iso: string, tz: string): string {
  const p = partsInTz(parseUTC(iso), tz);
  return `${pad(p.hour)}:${pad(p.minute)}`;
}

/** UTC ISO → valor para <input type="datetime-local"> en la zona del negocio. */
export function isoToLocalInput(iso: string, tz: string): string {
  const p = partsInTz(parseUTC(iso), tz);
  return `${p.year}-${pad(p.month)}-${pad(p.day)}T${pad(p.hour)}:${pad(p.minute)}`;
}

/** Valor de <input type="datetime-local"> (hora del negocio) → UTC ISO. */
export function localInputToISO(value: string, tz: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(value);
  if (!m) return new Date(value).toISOString();
  const [, y, mo, d, h, mi] = m.map(Number);
  const wall = Date.UTC(y, mo - 1, d, h, mi);
  const offsetAt = (ts: number) => {
    const p = partsInTz(new Date(ts), tz);
    return Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute) - ts;
  };
  let ts = wall - offsetAt(wall);
  ts = wall - offsetAt(ts); // segunda pasada por cambios de horario (España)
  return new Date(ts).toISOString();
}

/** "Hoy" en la zona del negocio, como Date de calendario (mediodía local para evitar saltos). */
export function todayInTz(tz: string): Date {
  const p = partsInTz(new Date(), tz);
  return new Date(p.year, p.month - 1, p.day, 12, 0, 0);
}
