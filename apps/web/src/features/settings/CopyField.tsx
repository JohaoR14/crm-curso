import { useState } from 'react';

export function CopyField({ label, value }: { label: string; value: string }) {
  const [copied, setCopied] = useState(false);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      /* clipboard unavailable (insecure context, permissions) — the value is still selectable */
    }
  };

  return (
    <label className="fld">
      <span className="lbl">{label}</span>
      <div className="row" style={{ gap: 6 }}>
        <input className="inp" value={value} readOnly onFocus={(e) => e.currentTarget.select()} />
        <button type="button" className="btn sm" onClick={copy} style={{ flex: 'none' }}>
          {copied ? 'Copiado' : 'Copiar'}
        </button>
      </div>
    </label>
  );
}
