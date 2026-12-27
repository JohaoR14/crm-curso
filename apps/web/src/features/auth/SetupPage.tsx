import { useState, type FormEvent } from 'react';
import { PasswordInput } from '../../components/PasswordInput';
import type { SetupPayload } from '../../hooks/useAuth';
import { BrandMark } from './BrandMark';

const inputStyle = { border: '1.5px solid var(--bd)', height: 40, borderRadius: 10, width: '100%', boxSizing: 'border-box' as const, padding: '0 12px' };
const fieldStyle = { display: 'flex', flexDirection: 'column' as const, gap: 4 };

/** Pantalla que aparece una sola vez, cuando el CRM recién se instala y
 * todavía no hay ningún usuario. Crea el negocio y la cuenta de administrador. */
export function SetupPage({ onSetup }: { onSetup: (payload: SetupPayload) => Promise<string | null> }) {
  const [businessName, setBusinessName] = useState('');
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError('');
    if (password.length < 8) {
      setError('La contraseña debe tener al menos 8 caracteres.');
      return;
    }
    if (password !== confirm) {
      setError('Las contraseñas no coinciden. Escríbela igual en los dos campos.');
      return;
    }
    setSubmitting(true);
    const err = await onSetup({
      business_name: businessName.trim(),
      full_name: fullName.trim(),
      email: email.trim(),
      password,
    });
    if (err) setError(err);
    setSubmitting(false);
  };

  const filled = businessName.trim() && fullName.trim() && email.trim() && password && confirm;

  return (
    <div style={{ minHeight: '100dvh', display: 'flex', alignItems: 'center', justifyContent: 'center', background: 'var(--sf2)', padding: 16, boxSizing: 'border-box', margin: 0 }}>
      <form onSubmit={submit} style={{ width: '100%', maxWidth: 440, display: 'flex', flexDirection: 'column', gap: 14, background: 'var(--sf)', border: '1.5px solid var(--bd)', borderRadius: 16, padding: '32px 28px', boxShadow: '0 4px 24px rgba(0,0,0,0.08)', boxSizing: 'border-box' }}>
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 10, marginBottom: 4 }}>
          <BrandMark />
          <div style={{ textAlign: 'center' }}>
            <h1 style={{ fontSize: 20, fontWeight: 700, margin: 0 }}>Crea tu cuenta de administrador</h1>
            <p className="hint" style={{ marginTop: 6 }}>
              Es la primera vez que entras a tu CRM. Completa estos datos una sola vez; con este correo y contraseña vas a entrar siempre.
            </p>
          </div>
        </div>

        <label className="fld" style={fieldStyle}>
          <span className="lbl">Nombre de tu negocio</span>
          <input className="inp" value={businessName} onChange={(e) => setBusinessName(e.target.value)} placeholder="Ej.: Tienda Luna" required autoFocus style={inputStyle} />
        </label>
        <label className="fld" style={fieldStyle}>
          <span className="lbl">Tu nombre</span>
          <input className="inp" autoComplete="name" value={fullName} onChange={(e) => setFullName(e.target.value)} placeholder="Ej.: Ana Pérez" required style={inputStyle} />
        </label>
        <label className="fld" style={fieldStyle}>
          <span className="lbl">Tu correo</span>
          <input className="inp" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="tu@correo.com" required style={inputStyle} />
        </label>
        <label className="fld" style={fieldStyle}>
          <span className="lbl">Contraseña (mínimo 8 caracteres)</span>
          <PasswordInput className="inp" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} required style={inputStyle} />
        </label>
        <label className="fld" style={fieldStyle}>
          <span className="lbl">Repite la contraseña</span>
          <PasswordInput className="inp" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} required style={inputStyle} />
        </label>

        {error && <div className="banner bad">{error}</div>}

        <button type="submit" className="btn p" disabled={submitting || !filled} style={{ height: 44, fontSize: 15, fontWeight: 600, borderRadius: 10, background: 'var(--pr)', border: '1.5px solid var(--pr)', color: 'var(--prt)', boxShadow: '0 2px 8px rgba(0,0,0,0.12)', cursor: 'pointer', width: '100%' }}>
          {submitting ? 'Creando tu cuenta…' : 'Crear cuenta y entrar'}
        </button>
      </form>
    </div>
  );
}
