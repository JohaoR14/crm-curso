import { useState, type FormEvent } from 'react';
import { PasswordInput } from '../../components/PasswordInput';
import { useProfiles } from '../../hooks/useProfiles';
import { useUsers } from '../../hooks/useUsers';
import { api, ApiError } from '../../lib/api';
import type { Profile, User, UserCreateResponse } from '../../lib/types';

const LEVEL_HIERARCHY: Record<string, number> = { owner: 0, admin: 1, agent: 2 };

export function UsersTab({ currentUser }: { currentUser: User }) {
  const { users, loading, refresh } = useUsers(true);
  const { profiles } = useProfiles(true);
  const [showNew, setShowNew] = useState(false);
  const [resetTarget, setResetTarget] = useState<{ id: string; email: string } | null>(null);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  const actorLevel = LEVEL_HIERARCHY[currentUser.role] ?? 99;
  const assignableProfiles = profiles.filter((p) => (LEVEL_HIERARCHY[p.level] ?? 99) > actorLevel);

  const changeProfile = async (userId: string, profileId: string) => {
    try {
      await api.patch(`/api/users/${userId}`, { profile_id: profileId });
      refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'No se pudo cambiar el perfil');
    }
  };

  const toggleActive = async (userId: string, isActive: boolean) => {
    try {
      await api.patch(`/api/users/${userId}`, { is_active: !isActive });
      refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'No se pudo cambiar el estado');
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <p className="sub">Vendedores y administradores que pueden entrar a este panel.</p>
        <button type="button" className="btn p" onClick={() => setShowNew(true)}>
          + Nuevo usuario
        </button>
      </div>

      {error && <div className="banner bad">{error}</div>}
      {success && (
        <div className="banner ok">
          <b>{success}</b>
          <button type="button" className="btn sm" style={{ marginLeft: 8 }} onClick={() => setSuccess('')}>OK</button>
        </div>
      )}

      <div className="tw">
        <table className="tbl">
          <thead>
            <tr>
              <th>Correo</th>
              <th>Perfil</th>
              <th>Estado</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <tr>
                <td colSpan={4}>
                  <div className="skel" style={{ height: 16, width: '60%' }} />
                </td>
              </tr>
            ) : (
              users.map((u) => (
                <tr key={u.id}>
                  <td>{u.email}</td>
                  <td>
                    {u.id === currentUser.id ? (
                      <span>{u.profile_name ?? u.role}</span>
                    ) : (
                      <select
                        className="inp sm"
                        value={u.profile_id ?? ''}
                        onChange={(e) => changeProfile(u.id, e.target.value)}
                      >
                        {u.profile_id && !assignableProfiles.find((p) => p.id === u.profile_id) && (
                          <option value={u.profile_id}>{u.profile_name ?? u.role}</option>
                        )}
                        {assignableProfiles.map((p) => (
                          <option key={p.id} value={p.id}>{p.name}</option>
                        ))}
                      </select>
                    )}
                  </td>
                  <td>
                    <span className={u.is_active ? 'chip ok' : 'chip'}>{u.is_active ? 'Activo' : 'Inactivo'}</span>
                  </td>
                  <td>
                    <div className="ra">
                      <button type="button" className="btn sm g" onClick={() => setResetTarget({ id: u.id, email: u.email })}>
                        Cambiar contraseña
                      </button>
                      <button type="button" className="btn sm g" disabled={u.id === currentUser.id} onClick={() => toggleActive(u.id, u.is_active)}>
                        {u.is_active ? 'Desactivar' : 'Activar'}
                      </button>
                    </div>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {showNew && (
        <NewUserModal
          profiles={assignableProfiles}
          onClose={() => setShowNew(false)}
          onCreated={(res) => {
            setShowNew(false);
            setSuccess(`Usuario ${res.user.email} creado correctamente.`);
            refresh();
          }}
        />
      )}

      {resetTarget && (
        <ResetPasswordModal
          userId={resetTarget.id}
          email={resetTarget.email}
          onClose={() => setResetTarget(null)}
          onDone={() => {
            setResetTarget(null);
            setSuccess(`Contraseña de ${resetTarget.email} actualizada.`);
          }}
        />
      )}
    </div>
  );
}

function NewUserModal({ profiles, onClose, onCreated }: { profiles: Profile[]; onClose: () => void; onCreated: (res: UserCreateResponse) => void }) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [profileId, setProfileId] = useState(profiles.length > 0 ? profiles[profiles.length - 1].id : '');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (password.length < 8) {
      setError('La contraseña debe tener al menos 8 caracteres');
      return;
    }
    setSaving(true);
    setError('');
    try {
      const res = await api.post<UserCreateResponse>('/api/users', { email, profile_id: profileId, password });
      onCreated(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'No se pudo crear el usuario');
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <div className="scrim" onClick={onClose} />
      <div className="modal" role="dialog" aria-modal="true" aria-label="Nuevo usuario">
        <header className="row">
          <h2 className="t2 sp">Nuevo usuario</h2>
        </header>
        <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <label className="fld">
            <span className="lbl">Correo</span>
            <input className="inp" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus />
          </label>
          <label className="fld">
            <span className="lbl">Contraseña</span>
            <PasswordInput className="inp" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={8} />
          </label>
          <label className="fld">
            <span className="lbl">Perfil</span>
            <select className="inp" value={profileId} onChange={(e) => setProfileId(e.target.value)}>
              {profiles.map((p) => (
                <option key={p.id} value={p.id}>{p.name}</option>
              ))}
            </select>
          </label>
          {error && <div className="banner bad">{error}</div>}
          <div className="row" style={{ gap: 8, justifyContent: 'flex-end' }}>
            <button type="button" className="btn" onClick={onClose}>
              Cancelar
            </button>
            <button type="submit" className="btn p" disabled={saving || !email || !password || !profileId}>
              Crear usuario
            </button>
          </div>
        </form>
      </div>
    </>
  );
}

function ResetPasswordModal({ userId, email, onClose, onDone }: { userId: string; email: string; onClose: () => void; onDone: () => void }) {
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (password.length < 8) {
      setError('La contraseña debe tener al menos 8 caracteres');
      return;
    }
    setSaving(true);
    setError('');
    try {
      await api.post(`/api/users/${userId}/reset-password`, { password });
      onDone();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'No se pudo cambiar la contraseña');
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <div className="scrim" onClick={onClose} />
      <div className="modal" role="dialog" aria-modal="true" aria-label="Cambiar contraseña">
        <header className="row">
          <h2 className="t2 sp">Cambiar contraseña</h2>
        </header>
        <p className="sub" style={{ margin: '4px 0 8px' }}>Asigna una nueva contraseña para <b>{email}</b></p>
        <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <label className="fld">
            <span className="lbl">Nueva contraseña</span>
            <PasswordInput className="inp" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={8} autoFocus />
          </label>
          {error && <div className="banner bad">{error}</div>}
          <div className="row" style={{ gap: 8, justifyContent: 'flex-end' }}>
            <button type="button" className="btn" onClick={onClose}>
              Cancelar
            </button>
            <button type="submit" className="btn p" disabled={saving || password.length < 8}>
              Guardar contraseña
            </button>
          </div>
        </form>
      </div>
    </>
  );
}
