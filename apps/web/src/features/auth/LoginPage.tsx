import { useState, type FormEvent } from 'react';
import { PasswordInput } from '../../components/PasswordInput';
import { BrandMark } from './BrandMark';

export function LoginPage({ onLogin }: { onLogin: (email: string, password: string) => Promise<string | null> }) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError('');
    const err = await onLogin(email, password);
    if (err) setError(err);
    setSubmitting(false);
  };

  return (
    <div style={{ minHeight: '100dvh', display: 'flex', alignItems: 'center', justifyContent: 'center', background: 'var(--sf2)', padding: 16, boxSizing: 'border-box', margin: 0 }}>
      <form onSubmit={submit} style={{ width: '100%', maxWidth: 400, display: 'flex', flexDirection: 'column', gap: 16, background: 'var(--sf)', border: '1.5px solid var(--bd)', borderRadius: 16, padding: '32px 28px', boxShadow: '0 4px 24px rgba(0,0,0,0.08)', boxSizing: 'border-box' }}>
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 10, marginBottom: 4 }}>
          <BrandMark />
          <div style={{ textAlign: 'center' }}>
            <h1 style={{ fontSize: 20, fontWeight: 700, margin: 0 }}>CRM</h1>
            <p className="hint" style={{ marginTop: 2 }}>Inicia sesión para continuar</p>
          </div>
        </div>

        <label className="fld" style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
          <span className="lbl">Correo</span>
          <input className="inp" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus style={{ border: '1.5px solid var(--bd)', height: 40, borderRadius: 10, width: '100%', boxSizing: 'border-box', padding: '0 12px' }} />
        </label>
        <label className="fld" style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
          <span className="lbl">Contraseña</span>
          <PasswordInput className="inp" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required style={{ border: '1.5px solid var(--bd)', height: 40, borderRadius: 10, width: '100%', boxSizing: 'border-box', padding: '0 12px' }} />
        </label>

        {error && <div className="banner bad">{error}</div>}

        <button type="submit" className="btn p" disabled={submitting || !email || !password} style={{ height: 44, fontSize: 15, fontWeight: 600, borderRadius: 10, background: 'var(--pr)', border: '1.5px solid var(--pr)', color: 'var(--prt)', boxShadow: '0 2px 8px rgba(0,0,0,0.12)', cursor: 'pointer', width: '100%' }}>
          {submitting ? 'Entrando…' : 'Entrar'}
        </button>
      </form>
    </div>
  );
}
