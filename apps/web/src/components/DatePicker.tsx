import { useEffect, useRef, useState } from 'react';

const DAYS = ['Lu', 'Ma', 'Mi', 'Ju', 'Vi', 'Sa', 'Do'];
const MONTHS = ['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre'];

function pad(n: number) { return n < 10 ? `0${n}` : `${n}`; }
function fmt(d: Date) { return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; }
function fmtDisplay(s: string) {
  if (!s) return '';
  const [y, m, d] = s.split('-');
  return `${d}/${m}/${y}`;
}

function getDays(year: number, month: number) {
  const first = new Date(year, month, 1);
  const startDay = (first.getDay() + 6) % 7;
  const daysInMonth = new Date(year, month + 1, 0).getDate();
  const prevDays = new Date(year, month, 0).getDate();
  const cells: { day: number; current: boolean; date: string }[] = [];
  for (let i = startDay - 1; i >= 0; i--) {
    const d = prevDays - i;
    const dt = new Date(year, month - 1, d);
    cells.push({ day: d, current: false, date: fmt(dt) });
  }
  for (let i = 1; i <= daysInMonth; i++) {
    cells.push({ day: i, current: true, date: fmt(new Date(year, month, i)) });
  }
  const remaining = 42 - cells.length;
  for (let i = 1; i <= remaining; i++) {
    const dt = new Date(year, month + 1, i);
    cells.push({ day: i, current: false, date: fmt(dt) });
  }
  return cells;
}

export function DatePicker({ value, onChange, label }: { value: string; onChange: (v: string) => void; label: string }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const parsed = value ? new Date(value + 'T00:00:00') : new Date();
  const [viewYear, setViewYear] = useState(parsed.getFullYear());
  const [viewMonth, setViewMonth] = useState(parsed.getMonth());

  useEffect(() => {
    if (!open) return;
    const p = value ? new Date(value + 'T00:00:00') : new Date();
    setViewYear(p.getFullYear());
    setViewMonth(p.getMonth());
  }, [open]);

  useEffect(() => {
    if (!open) return;
    function handler(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener('mousedown', handler);
    return () => document.removeEventListener('mousedown', handler);
  }, [open]);

  const cells = getDays(viewYear, viewMonth);

  const prevMonth = () => {
    if (viewMonth === 0) { setViewMonth(11); setViewYear(viewYear - 1); }
    else setViewMonth(viewMonth - 1);
  };
  const nextMonth = () => {
    if (viewMonth === 11) { setViewMonth(0); setViewYear(viewYear + 1); }
    else setViewMonth(viewMonth + 1);
  };

  return (
    <div ref={ref} style={{ position: 'relative', display: 'inline-flex', alignItems: 'center', gap: 6 }}>
      <span style={{ fontSize: 12, color: 'var(--tx2)', whiteSpace: 'nowrap' }}>{label}</span>
      <button
        type="button"
        className="inp"
        onClick={() => setOpen(!open)}
        style={{
          height: 32, fontSize: 12, padding: '0 10px', borderRadius: 8, width: 120,
          cursor: 'pointer', display: 'flex', alignItems: 'center', gap: 6, textAlign: 'left',
        }}
      >
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"><rect x="3" y="4" width="18" height="18" rx="2" /><path d="M16 2v4M8 2v4M3 10h18" /></svg>
        {fmtDisplay(value)}
      </button>

      {open && (
        <div style={{
          position: 'absolute', top: '100%', right: 0, marginTop: 4, zIndex: 100,
          background: 'var(--sf2)', border: '1px solid var(--bd)', borderRadius: 10,
          padding: 8, width: 224, boxShadow: '0 8px 24px rgba(0,0,0,.4)',
        }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 6 }}>
            <button type="button" onClick={prevMonth} style={{ background: 'none', border: 'none', color: 'var(--tx)', cursor: 'pointer', padding: 2, borderRadius: 4, fontSize: 14, lineHeight: 1, width: 22, height: 22, display: 'flex', alignItems: 'center', justifyContent: 'center' }}
              onMouseEnter={(e) => (e.currentTarget.style.background = 'var(--sf)')}
              onMouseLeave={(e) => (e.currentTarget.style.background = 'none')}
            >
              &lsaquo;
            </button>
            <span style={{ fontSize: 11, fontWeight: 600 }}>{MONTHS[viewMonth]} {viewYear}</span>
            <button type="button" onClick={nextMonth} style={{ background: 'none', border: 'none', color: 'var(--tx)', cursor: 'pointer', padding: 2, borderRadius: 4, fontSize: 14, lineHeight: 1, width: 22, height: 22, display: 'flex', alignItems: 'center', justifyContent: 'center' }}
              onMouseEnter={(e) => (e.currentTarget.style.background = 'var(--sf)')}
              onMouseLeave={(e) => (e.currentTarget.style.background = 'none')}
            >
              &rsaquo;
            </button>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(7, 1fr)', gap: 2, textAlign: 'center' }}>
            {DAYS.map((d) => (
              <div key={d} style={{ fontSize: 10, fontWeight: 600, color: 'var(--tx2)', padding: '2px 0' }}>{d}</div>
            ))}
            {cells.map((cell, i) => {
              const selected = cell.date === value;
              const today = cell.date === fmt(new Date());
              return (
                <button
                  key={i}
                  type="button"
                  onClick={() => { onChange(cell.date); setOpen(false); }}
                  style={{
                    width: 26, height: 26, margin: '0 auto',
                    border: today && !selected ? '1px solid var(--pr)' : '1px solid transparent',
                    borderRadius: 6,
                    background: selected ? 'var(--pr)' : 'transparent',
                    color: selected ? '#fff' : cell.current ? 'var(--tx)' : 'var(--tx2)',
                    opacity: cell.current ? 1 : 0.4,
                    fontSize: 11, fontWeight: selected ? 600 : 400,
                    cursor: 'pointer',
                    display: 'flex', alignItems: 'center', justifyContent: 'center',
                    transition: 'background 0.1s',
                  }}
                  onMouseEnter={(e) => { if (!selected) e.currentTarget.style.background = 'var(--sf)'; }}
                  onMouseLeave={(e) => { if (!selected) e.currentTarget.style.background = 'transparent'; }}
                >
                  {cell.day}
                </button>
              );
            })}
          </div>

          <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 6, borderTop: '1px solid var(--bd)', paddingTop: 6 }}>
            <button type="button" onClick={() => { onChange(''); setOpen(false); }} style={{ background: 'none', border: 'none', color: 'var(--tx2)', fontSize: 11, cursor: 'pointer', padding: '2px 6px', borderRadius: 4 }}
              onMouseEnter={(e) => (e.currentTarget.style.background = 'var(--sf)')}
              onMouseLeave={(e) => (e.currentTarget.style.background = 'none')}
            >Borrar</button>
            <button type="button" onClick={() => { onChange(fmt(new Date())); setOpen(false); }} style={{ background: 'none', border: 'none', color: 'var(--pr)', fontSize: 11, fontWeight: 600, cursor: 'pointer', padding: '2px 6px', borderRadius: 4 }}
              onMouseEnter={(e) => (e.currentTarget.style.background = 'var(--sf)')}
              onMouseLeave={(e) => (e.currentTarget.style.background = 'none')}
            >Hoy</button>
          </div>
        </div>
      )}
    </div>
  );
}
