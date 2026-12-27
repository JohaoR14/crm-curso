import { useState } from 'react';
import { IconEye, IconEyeOff } from './icons';

export function PasswordInput(props: React.InputHTMLAttributes<HTMLInputElement>) {
  const [visible, setVisible] = useState(false);
  return (
    <div style={{ position: 'relative', display: 'flex', alignItems: 'center' }}>
      <input {...props} type={visible ? 'text' : 'password'} style={{ ...props.style, paddingRight: 36 }} />
      <button
        type="button"
        tabIndex={-1}
        aria-label={visible ? 'Ocultar contraseña' : 'Mostrar contraseña'}
        onClick={() => setVisible((v) => !v)}
        style={{ position: 'absolute', right: 8, background: 'none', border: 'none', padding: 4, cursor: 'pointer', color: 'var(--mu)', display: 'flex', alignItems: 'center' }}
      >
        {visible ? <IconEyeOff size={16} /> : <IconEye size={16} />}
      </button>
    </div>
  );
}
