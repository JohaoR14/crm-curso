import { useEffect, useState } from 'react';
import type { Page } from '../../app/App';
import { Sidebar } from '../../components/layout/Sidebar';
import { MobileTopbar } from '../../components/layout/MobileTopbar';
import { IconPlus, IconTrash, IconPlay, IconPause } from '../../components/icons';
import { api } from '../../lib/api';
import type { ConversationFlow, Tenant, User } from '../../lib/types';

export function AutomationListPage({ ready, tenant, user, page, onNavigate, onEditFlow }: {
  ready: boolean;
  tenant: Tenant | null;
  user: User;
  page: Page;
  onNavigate: (page: Page) => void;
  onEditFlow: (id: string) => void;
}) {
  const [flows, setFlows] = useState<ConversationFlow[]>([]);
  const [loading, setLoading] = useState(true);
  const [showCreate, setShowCreate] = useState(false);
  const [newName, setNewName] = useState('');
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  const loadFlows = () => {
    api.get<ConversationFlow[]>('/api/automations').then(setFlows).catch(() => {}).finally(() => setLoading(false));
  };

  useEffect(() => {
    if (!ready) return;
    loadFlows();
  }, [ready]);

  const handleCreate = async () => {
    if (!newName.trim()) return;
    try {
      const flow = await api.post<ConversationFlow>('/api/automations', { name: newName.trim() });
      setShowCreate(false);
      setNewName('');
      onEditFlow(flow.id);
    } catch { /* ignore */ }
  };

  const handleDelete = async (id: string) => {
    if (!confirm('¿Eliminar esta automatización?')) return;
    await api.delete(`/api/automations/${id}`);
    loadFlows();
  };

  const handleToggleStatus = async (flow: ConversationFlow) => {
    const action = flow.status === 'active' ? 'deactivate' : 'activate';
    try {
      await api.post(`/api/automations/${flow.id}/${action}`, {});
      loadFlows();
    } catch { /* ignore */ }
  };

  const statusLabel: Record<string, string> = { draft: 'Borrador', active: 'Activo', paused: 'Pausado' };
  const statusColor: Record<string, string> = { draft: 'var(--mu)', active: 'var(--ok)', paused: 'var(--bad)' };
  const triggerLabel: Record<string, string> = { keyword: 'Palabra clave', new_conversation: 'Conversación nueva', ad_referral: 'Anuncio de Meta', manual: 'Manual', always: 'Siempre' };

  return (
    <div className="app">
      <Sidebar tenant={tenant} sub="all" onSub={() => {}} page={page} onNavigate={onNavigate} user={user} mobileOpen={mobileNavOpen} onMobileClose={() => setMobileNavOpen(false)} />
      <div className="main">
        <MobileTopbar title="Automatizaciones" onMenu={() => setMobileNavOpen((v) => !v)} />
        <div className="content">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 24 }}>
          <h1 style={{ fontSize: 22, fontWeight: 700 }}>Automatizaciones</h1>
          <button className="btn p" onClick={() => setShowCreate(true)} style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <IconPlus size={16} /> Nueva automatización
          </button>
        </div>

        {showCreate && (
          <div style={{
            position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.4)', zIndex: 999,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
          }} onClick={() => setShowCreate(false)}>
            <div style={{ background: 'var(--bg)', borderRadius: 12, padding: 24, width: 400, maxWidth: '90vw' }} onClick={(e) => e.stopPropagation()}>
              <h2 style={{ marginBottom: 16, fontSize: 18 }}>Nueva automatización</h2>
              <label style={{ display: 'block', marginBottom: 8, fontSize: 14 }}>Nombre</label>
              <input value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="Ej: Bienvenida nuevos" style={{ width: '100%', padding: '8px 12px', borderRadius: 8, border: '1px solid var(--border)', marginBottom: 16, background: 'var(--bg2)', color: 'var(--fg)' }} onKeyDown={(e) => e.key === 'Enter' && handleCreate()} autoFocus />
              <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
                <button className="btn" onClick={() => setShowCreate(false)}>Cancelar</button>
                <button className="btn p" onClick={handleCreate} disabled={!newName.trim()}>Crear</button>
              </div>
            </div>
          </div>
        )}

        {loading ? (
          <p style={{ color: 'var(--fg2)' }}>Cargando...</p>
        ) : flows.length === 0 ? (
          <p style={{ color: 'var(--fg2)' }}>No hay automatizaciones. Crea una para empezar.</p>
        ) : (
          <div style={{ display: 'grid', gap: 12 }}>
            {flows.map((f) => (
              <div key={f.id} style={{
                background: 'var(--bg2)', borderRadius: 12, padding: 16, display: 'flex', alignItems: 'center', gap: 16, cursor: 'pointer',
              }} onClick={() => onEditFlow(f.id)}>
                <div style={{ flex: 1 }}>
                  <div style={{ fontWeight: 600, marginBottom: 4 }}>{f.name}</div>
                  <div style={{ fontSize: 13, color: 'var(--fg2)', display: 'flex', gap: 12, flexWrap: 'wrap' }}>
                    <span style={{ color: statusColor[f.status] || 'var(--fg2)' }}>{statusLabel[f.status] || f.status}</span>
                    <span>Trigger: {triggerLabel[f.trigger_type] || f.trigger_type}</span>
                    <span>{f.node_count} nodos</span>
                    <span>{f.execution_count} ejecuciones</span>
                  </div>
                </div>
                <button
                  title={f.status === 'active' ? 'Pausar' : 'Activar'}
                  onClick={(e) => { e.stopPropagation(); handleToggleStatus(f); }}
                  style={{ background: 'none', border: 'none', cursor: 'pointer', color: f.status === 'active' ? 'var(--bad)' : 'var(--ok)' }}
                >
                  {f.status === 'active' ? <IconPause size={18} /> : <IconPlay size={18} />}
                </button>
                <button
                  title="Eliminar"
                  onClick={(e) => { e.stopPropagation(); handleDelete(f.id); }}
                  style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--bad)' }}
                >
                  <IconTrash size={18} />
                </button>
              </div>
            ))}
          </div>
        )}
        </div>
      </div>
    </div>
  );
}
