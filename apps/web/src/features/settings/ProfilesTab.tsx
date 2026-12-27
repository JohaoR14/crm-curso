import { useState, type FormEvent } from 'react';
import { useProfiles } from '../../hooks/useProfiles';
import { api, ApiError } from '../../lib/api';
import type { Profile, ProfileLevel, ProfilePermissions, User } from '../../lib/types';

const LEVEL_LABEL: Record<ProfileLevel, string> = { owner: 'Propietario', admin: 'Administrador', agent: 'Vendedor' };

const MODULE_LABELS: { key: keyof ProfilePermissions; label: string }[] = [
  { key: 'conversations', label: 'Conversaciones' },
  { key: 'crm', label: 'CRM' },
  { key: 'scheduling', label: 'Agenda' },
  { key: 'automations', label: 'Automatizaciones' },
  { key: 'settings', label: 'Configuración' },
];

const ACTION_LABELS = [
  { key: 'view' as const, label: 'Ver' },
  { key: 'create' as const, label: 'Crear' },
  { key: 'edit' as const, label: 'Editar' },
  { key: 'delete' as const, label: 'Eliminar' },
];

function permissionSummary(p: ProfilePermissions): string {
  const mods = MODULE_LABELS.filter((m) => p[m.key]?.view).map((m) => m.label);
  if (mods.length === MODULE_LABELS.length) return 'Acceso completo';
  if (mods.length === 0) return 'Sin acceso';
  return mods.join(', ');
}

function emptyPermissions(): ProfilePermissions {
  const mod = { view: false, create: false, edit: false, delete: false };
  return { conversations: { ...mod }, crm: { ...mod }, settings: { ...mod }, scheduling: { ...mod }, automations: { ...mod } };
}

export function ProfilesTab({ currentUser }: { currentUser: User }) {
  const { profiles, loading, refresh } = useProfiles(true);
  const [showModal, setShowModal] = useState(false);
  const [editing, setEditing] = useState<Profile | null>(null);
  const [error, setError] = useState('');

  const deleteProfile = async (p: Profile) => {
    if (!confirm(`¿Eliminar el perfil "${p.name}"?`)) return;
    try {
      await api.delete(`/api/profiles/${p.id}`);
      refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'No se pudo eliminar');
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <p className="sub">Perfiles de usuario con permisos por módulo.</p>
        <button type="button" className="btn p" onClick={() => { setEditing(null); setShowModal(true); }}>
          + Nuevo perfil
        </button>
      </div>

      {error && <div className="banner bad">{error}</div>}

      <div className="tw">
        <table className="tbl">
          <thead>
            <tr>
              <th>Nombre</th>
              <th>Nivel</th>
              <th>Usuarios</th>
              <th>Permisos</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <tr><td colSpan={5}><div className="skel" style={{ height: 16, width: '60%' }} /></td></tr>
            ) : (
              profiles.map((p) => (
                <tr key={p.id}>
                  <td><b>{p.name}</b>{p.is_default && <span className="chip" style={{ marginLeft: 6, fontSize: 10 }}>Default</span>}</td>
                  <td>{LEVEL_LABEL[p.level]}</td>
                  <td>{p.user_count}</td>
                  <td style={{ fontSize: 12, maxWidth: 220 }}>{permissionSummary(p.permissions)}</td>
                  <td>
                    <div className="ra">
                      <button type="button" className="btn sm g" onClick={() => { setEditing(p); setShowModal(true); }}>Editar</button>
                      {!p.is_default && (
                        <button type="button" className="btn sm g" onClick={() => deleteProfile(p)}>Eliminar</button>
                      )}
                    </div>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {showModal && (
        <ProfileModal
          profile={editing}
          currentUser={currentUser}
          onClose={() => setShowModal(false)}
          onSaved={() => { setShowModal(false); refresh(); }}
        />
      )}
    </div>
  );
}

function ProfileModal({
  profile,
  currentUser,
  onClose,
  onSaved,
}: {
  profile: Profile | null;
  currentUser: User;
  onClose: () => void;
  onSaved: () => void;
}) {
  const isEdit = !!profile;
  const [name, setName] = useState(profile?.name ?? '');
  const [level, setLevel] = useState<ProfileLevel>(profile?.level ?? 'agent');
  const [permissions, setPermissions] = useState<ProfilePermissions>(profile?.permissions ?? emptyPermissions());
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  const togglePerm = (mod: keyof ProfilePermissions, action: 'view' | 'create' | 'edit' | 'delete') => {
    setPermissions((prev) => ({
      ...prev,
      [mod]: { ...(prev[mod] ?? { view: false, create: false, edit: false, delete: false }), [action]: !prev[mod]?.[action] },
    }));
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError('');
    try {
      if (isEdit) {
        await api.patch(`/api/profiles/${profile!.id}`, { name, permissions });
      } else {
        await api.post('/api/profiles', { name, level, permissions });
      }
      onSaved();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'No se pudo guardar');
    } finally {
      setSaving(false);
    }
  };

  const availableLevels: ProfileLevel[] = currentUser.role === 'owner' ? ['admin', 'agent'] : ['agent'];

  return (
    <>
      <div className="scrim" onClick={onClose} />
      <div className="modal" role="dialog" aria-modal="true" aria-label={isEdit ? 'Editar perfil' : 'Nuevo perfil'} style={{ maxWidth: 520 }}>
        <header className="row">
          <h2 className="t2 sp">{isEdit ? 'Editar perfil' : 'Nuevo perfil'}</h2>
        </header>
        <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <label className="fld">
            <span className="lbl">Nombre</span>
            <input className="inp" value={name} onChange={(e) => setName(e.target.value)} required autoFocus />
          </label>

          {!isEdit && (
            <label className="fld">
              <span className="lbl">Nivel</span>
              <select className="inp" value={level} onChange={(e) => setLevel(e.target.value as ProfileLevel)}>
                {availableLevels.map((l) => (
                  <option key={l} value={l}>{LEVEL_LABEL[l]}</option>
                ))}
              </select>
            </label>
          )}

          <div style={{ fontSize: 13, fontWeight: 600, marginTop: 4 }}>Permisos por módulo</div>
          <div style={{ display: 'grid', gridTemplateColumns: 'auto repeat(4, 1fr)', gap: '4px 8px', fontSize: 12, alignItems: 'center' }}>
            <div />
            {ACTION_LABELS.map((a) => <div key={a.key} style={{ textAlign: 'center', fontWeight: 600 }}>{a.label}</div>)}
            {MODULE_LABELS.map((m) => (
              <>
                <div key={m.key} style={{ fontWeight: 500 }}>{m.label}</div>
                {ACTION_LABELS.map((a) => (
                  <div key={`${m.key}-${a.key}`} style={{ textAlign: 'center' }}>
                    <input
                      type="checkbox"
                      checked={Boolean(permissions[m.key]?.[a.key])}
                      onChange={() => togglePerm(m.key, a.key)}
                    />
                  </div>
                ))}
              </>
            ))}
          </div>

          {error && <div className="banner bad">{error}</div>}
          <div className="row" style={{ gap: 8, justifyContent: 'flex-end' }}>
            <button type="button" className="btn" onClick={onClose}>Cancelar</button>
            <button type="submit" className="btn p" disabled={saving || !name}>{isEdit ? 'Guardar' : 'Crear perfil'}</button>
          </div>
        </form>
      </div>
    </>
  );
}
